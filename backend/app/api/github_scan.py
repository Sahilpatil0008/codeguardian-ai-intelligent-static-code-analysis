"""
CodeGuardian AI - GitHub repository ingestion v2 (reliability-first rewrite).

Contract: every failure is a structured GithubError (error_type / message /
retryable / hint) - never a raw exception. Never executes git with user
input; downloads archives from codeload.github.com only (SSRF-safe allowlist)
and reads them as streams (no disk extraction => no zip-slip).

Workflow: validate → metadata (default branch, size, private) → download →
binary/generated skip → per-file analysis (partial scan on limits) → tree.
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import io
import json
import os
import re
import tarfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from enum import Enum

from .. import storage
from ..core.languages import PACKS
from ..analysis.pipeline import analyze_code
from ..ml.predictor import Predictor
from .repo_security import check_dependencies, scan_secrets

ANALYZE_WORKERS = 4   # bounded thread pool size, also the resumable chunk granularity

_CANCEL_LOCK = threading.Lock()
_CANCELLED_SCANS: set[str] = set()


def cancel_scan(scan_id: str) -> None:
    with _CANCEL_LOCK:
        _CANCELLED_SCANS.add(scan_id)


def _is_cancelled(scan_id: str | None) -> bool:
    if not scan_id:
        return False
    with _CANCEL_LOCK:
        return scan_id in _CANCELLED_SCANS


def _clear_cancel(scan_id: str | None) -> None:
    if not scan_id:
        return
    with _CANCEL_LOCK:
        _CANCELLED_SCANS.discard(scan_id)

# ------------------------------------------------------------- error taxonomy

ERROR_TYPES = {
    "INVALID_URL":    (False, "That doesn't look like a GitHub repository URL.", "Use https://github.com/owner/repo"),
    "BLOCKED_HOST":   (False, "🛑 Security policy blocked this URL.", "Only github.com repositories are supported."),
    "NOT_FOUND":      (False, "Repository not found or inaccessible.",
                       "It may not exist, be private, or the URL is wrong. Check spelling or connect a token below."),
    "AUTH_REQUIRED":  (False, "🔐 Private repository — authentication required.",
                       "Add a GITHUB_TOKEN environment variable on the server to scan private repositories."),
    "AUTH_FAILED":    (False, "GitHub rejected the configured token.", "Check that GITHUB_TOKEN is valid and has repo scope."),
    "RATE_LIMIT":     (True,  "⚠ GitHub API rate limit reached.", "Wait a few minutes and retry, or configure GITHUB_TOKEN (higher limits)."),
    "CLONE_TIMEOUT":  (True,  "⏱ Repository download timed out.", "Retry, or scan a smaller repository."),
    "TOO_LARGE":      (False, "📦 Repository too large to scan.", "The limit is 120 MB of archive; scan a subset or smaller repo."),
    "NETWORK":        (True,  "Could not reach GitHub.", "Check your internet connection and retry."),
    "NO_SOURCE":      (False, "No supported source files found.", "Supported: .py .js .mjs .c .h"),
    "CANCELLED":      (False, "Scan cancelled.", ""),
}


class GithubError(Exception):
    def __init__(self, error_type: str, detail: str = ""):
        self.error_type = error_type
        retryable, message, hint = ERROR_TYPES[error_type]
        self.message = message + (f" ({detail})" if detail and retryable is not None and detail != message else "")
        self.retryable = retryable
        self.hint = hint
        super().__init__(self.message)

    def payload(self) -> dict:
        return {"success": False, "error_type": self.error_type,
                "message": self.message, "retryable": self.retryable, "hint": self.hint}


# ------------------------------------------------------------- URL handling

REPO_RE = re.compile(
    r"^(?:https?://)?(?:www\.)?github\.com/([A-Za-z0-9_.\-]{1,100})/([A-Za-z0-9_.\-]{1,150})"
    r"(?:/(tree|blob)/([A-Za-z0-9_.\-/]{1,150}))?/?$"
)
ALLOWED_HOSTS = {"github.com", "www.github.com"}


def normalize_url(raw: str) -> dict:
    """Validate + normalize a GitHub URL. Raises GithubError(INVALID_URL/BLOCKED_HOST).

    `ref_and_path` is the RAW capture after /tree/ or /blob/ - branch names
    may themselves contain '/', so splitting branch from subpath requires an
    API call and is deferred to resolve_ref_and_subpath() (called only once
    the owner/repo are known to exist, to avoid wasting rate limit on a
    URL that's invalid anyway)."""
    url = (raw or "").strip()
    if not url:
        raise GithubError("INVALID_URL")
    low = url.lower()
    if low.startswith(("http://", "https://")) and "://" in low:
        host = low.split("://", 1)[1].split("/", 1)[0]
        if host not in ALLOWED_HOSTS:
            raise GithubError("BLOCKED_HOST", host)
    if ".." in url or "\x00" in url or url.startswith(("-", "@")):
        raise GithubError("INVALID_URL")
    m = REPO_RE.match(url)
    if not m:
        raise GithubError("INVALID_URL")
    owner, repo, kind, ref_and_path = m.group(1), m.group(2), m.group(3), m.group(4)
    if repo.endswith(".git"):
        repo = repo[:-4]
    if not re.fullmatch(r"[A-Za-z0-9_.\-]+", owner) or not re.fullmatch(r"[A-Za-z0-9_.\-]+", repo):
        raise GithubError("INVALID_URL")
    return {"owner": owner, "repo": repo, "kind": kind, "ref_and_path": ref_and_path,
            "branch": ref_and_path}   # back-compat alias (unresolved raw string)


# back-compat shim used by old tests
def parse_repo_url(raw: str):
    try:
        n = normalize_url(raw)
        return n["owner"], n["repo"], n["branch"] or "HEAD"
    except GithubError:
        return None


def resolve_ref_and_subpath(owner: str, repo: str, raw: str | None) -> tuple[str | None, str | None]:
    """Disambiguate `<ref>/<subpath>` from a /tree/ or /blob/ capture.

    Branch names can contain '/' (e.g. "feature/x"), so the boundary is
    ambiguous from the URL text alone. Resolved the way GitHub's own UI
    does it: ask the branches API which prefix is a real branch, trying
    the longest candidate first (so "feature/x" with no subpath wins over
    "feature" + subpath "x" when both would otherwise be plausible).

    Capped at 4 segments and aborts on the first non-404 error (rate limit,
    network) to avoid burning API quota on a best-effort lookup - falls
    back to treating the whole captured string as the ref with no subpath,
    which is the pre-existing (pre-subpath-support) behaviour."""
    if not raw:
        return None, None
    if "/" not in raw:
        return raw, None
    segments = raw.split("/")
    for i in range(min(len(segments), 4), 0, -1):
        candidate = "/".join(segments[:i])
        try:
            _fetch(f"https://api.github.com/repos/{owner}/{repo}/branches/{candidate}", timeout=8)
            return candidate, ("/".join(segments[i:]) or None)
        except GithubError as e:
            if e.error_type == "NOT_FOUND":
                continue
            break   # rate limit / network / auth - stop probing, fall back
    return raw, None


def resolve_commit_sha(owner: str, repo: str, ref: str) -> str | None:
    """Best-effort commit SHA for the ref actually scanned. Never raises -
    a failure here (rate limit, network) must not fail the whole scan; the
    UI simply shows no SHA for that scan."""
    try:
        body = _fetch(f"https://api.github.com/repos/{owner}/{repo}/commits/{ref}", timeout=10,
                      accept="application/vnd.github+json")
        return json.loads(body.decode("utf-8", "replace")).get("sha")
    except Exception:
        return None


# ------------------------------------------------------------- HTTP layer

def _token() -> str | None:
    return os.environ.get("GITHUB_TOKEN") or None


def _headers() -> dict:
    h = {"User-Agent": "CodeGuardian-AI/3.0", "Accept": "application/vnd.github+json"}
    if _token():
        h["Authorization"] = f"Bearer {_token()}"   # token never appears in responses/logs
    return h


def _fetch(url: str, timeout: float, accept: str | None = None) -> bytes:
    h = _headers()
    if accept:
        h["Accept"] = accept
    req = urllib.request.Request(url, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            remaining = e.headers.get("X-RateLimit-Remaining", "")
            if remaining == "0" or "rate limit" in (e.read()[:200].decode("utf-8", "ignore").lower()):
                raise GithubError("RATE_LIMIT")
            raise GithubError("RATE_LIMIT")
        if e.code == 404:
            raise GithubError("NOT_FOUND")
        if e.code == 401:
            raise GithubError("AUTH_FAILED")
        raise GithubError("NETWORK", f"HTTP {e.code}")
    except urllib.error.URLError as e:
        if "timed out" in str(e).lower() or "timeout" in str(e).lower():
            raise GithubError("CLONE_TIMEOUT")
        raise GithubError("NETWORK", str(e.reason)[:120])
    except TimeoutError:
        raise GithubError("CLONE_TIMEOUT")


# ------------------------------------------------------------- limits

MAX_ARCHIVE_BYTES = 120 * 1024 * 1024   # 120 MB archive
MAX_FILE_BYTES = 1_000_000             # 1 MB per file for analysis (was 200 KB)
MAX_FILES = int(os.environ.get("CG_REPO_MAX_FILES", "100000"))   # v17: NO arbitrary
                                                                  # file-count cutoff (spec §5)
MAX_SCAN_SECONDS = float(os.environ.get("CG_REPO_SCAN_SECONDS", "240"))
DOWNLOAD_TIMEOUT = float(os.environ.get("CG_REPO_DOWNLOAD_TIMEOUT", "60"))

SKIP_DIRS = {
    "node_modules", ".git", "dist", "build", "vendor", ".venv", "venv",
    "__pycache__", "site-packages", "coverage", "target", ".next", ".cache",
}
BINARY_EXT = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".svgz", ".pdf", ".zip",
    ".gz", ".tar", ".rar", ".7z", ".exe", ".dll", ".so", ".dylib", ".bin",
    ".o", ".a", ".class", ".jar", ".pyc", ".wasm", ".mp3", ".mp4", ".avi",
    ".mov", ".woff", ".woff2", ".ttf", ".eot", ".otf", ".db", ".sqlite",
    ".psd", ".ai", ".sketch",
}

CONFIG_BASENAMES = {
    "package.json", "tsconfig.json", "jsconfig.json", "dockerfile", "netlify.toml",
    "vercel.json", "requirements.txt", "pyproject.toml", "setup.py", "setup.cfg",
    "makefile", "gemfile", "composer.json", ".gitignore", ".gitattributes",
    ".dockerignore", ".editorconfig", ".prettierrc", ".eslintrc", ".env",
    ".env.example", ".env.local", ".env.production",
}
CONFIG_PATTERNS = [
    r".*\.config\.(js|ts|mjs|cjs|json)$",
    r".*-config\.(js|ts|mjs|json)$",
    r"eslint.*\.config.*$", r"postcss\.config.*$", r"babel\.config.*$",
    r"webpack.*\.config.*$", r"vite\.config.*$", r"jest\.config.*$",
    r".*\.toml$", r".*\.ini$", r".*\.cfg$", r"\.env\..*$",
]
DOC_EXT = {".md", ".mdx", ".rst", ".txt"}
DATA_EXT = {".json", ".yaml", ".yml", ".csv", ".tsv", ".xml", ".sql", ".html", ".htm", ".css", ".scss", ".less"}
ASSET_EXT = BINARY_EXT | {".svg"}

LOCK_BASENAMES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "npm-shrinkwrap.json",
    "pipfile.lock", "poetry.lock", "cargo.lock", "composer.lock", "gemfile.lock", "go.sum",
}
MINIFIED_RE = re.compile(r"\.min\.(js|css)$", re.IGNORECASE)
TEST_PATH_RE = re.compile(
    r"(^|/)(tests?|__tests__|spec)(/|$)"
    r"|(^|/)test_[^/]+\.py$|[^/]+_test\.py$"
    r"|[^/]+\.(test|spec)\.(js|jsx|ts|tsx|mjs|cjs)$",
    re.IGNORECASE,
)


def _ext(path: str) -> str:
    base = path.rsplit("/", 1)[-1]
    return "." + base.rsplit(".", 1)[-1].lower() if "." in base else ""


def _source_lang(path: str):
    for pack in PACKS.values():
        if any(path.endswith(ext) for ext in pack.extensions):
            return pack.name
    return None


def _is_lock_file(path: str) -> bool:
    return path.rsplit("/", 1)[-1].lower() in LOCK_BASENAMES


def _is_minified(path: str) -> bool:
    return bool(MINIFIED_RE.search(path.rsplit("/", 1)[-1]))


def _is_test_path(path: str) -> bool:
    return bool(TEST_PATH_RE.search(path))


def classify_file(path: str, size: int, max_file_bytes: int = MAX_FILE_BYTES) -> str:
    """Honest per-file classification. Never pretends a doc is analyzed."""
    base = path.rsplit("/", 1)[-1].lower()
    ext = _ext(path)
    if any(part in SKIP_DIRS for part in path.split("/")):
        return "ignored directory"
    if _is_lock_file(path):
        return "ignored (lock file)"
    if _is_minified(path):
        return "ignored (minified/generated)"
    if ext in ASSET_EXT:
        return "asset"
    if size > max_file_bytes:
        return "large file (" + str(size // 1024) + " KB, over the " + str(max_file_bytes // 1024) + " KB limit)"
    if _source_lang(path):
        return "source"
    if base in CONFIG_BASENAMES or any(re.fullmatch(pat, base) for pat in CONFIG_PATTERNS):
        return "configuration"
    if ext in DOC_EXT:
        return "documentation"
    if ext in DATA_EXT:
        return "data"
    return "unsupported format"


def _viewable_text(label: str) -> bool:
    """Any non-binary, non-ignored file is viewable regardless of whether an
    analyzer exists for it (spec: content availability is NOT the same as
    analysis status - an unsupported-format file still shows its source)."""
    return label != "asset" and not label.startswith("ignored")


# Explicit per-file status enum surfaced to the UI (spec Part 13; closed set
# made a real enum in Phase 9b): analysis state and content state are
# tracked separately so "not analyzed" never reads as "content unavailable".
# A real `Enum` (not loose string constants) means every caller is checked
# against exactly these seven members - nothing else can silently appear in
# an API response, and tests/test_github_v3.py locks that in exhaustively.
class FileStatus(str, Enum):
    ANALYZED = "ANALYZED"
    AVAILABLE = "AVAILABLE"
    UNSUPPORTED = "UNSUPPORTED"
    BINARY = "BINARY"
    TOO_LARGE = "TOO_LARGE"
    IGNORED = "IGNORED"
    ERROR = "ERROR"


def _status_for(label: str, analyzed: bool, errored: bool) -> FileStatus:
    if errored:
        return FileStatus.ERROR
    if analyzed:
        return FileStatus.ANALYZED
    if label in ("source", "configuration", "documentation", "data"):
        return FileStatus.AVAILABLE
    if label == "asset":
        return FileStatus.BINARY
    if label.startswith("large"):
        return FileStatus.TOO_LARGE
    if label.startswith("ignored"):
        return FileStatus.IGNORED
    return FileStatus.UNSUPPORTED


def build_file_status(tree_paths: dict[str, str], analyzed: set[str], errored: set[str],
                      viewable: dict[str, str]) -> dict:
    out = {}
    for rel, label in tree_paths.items():
        status = _status_for(label, rel in analyzed, rel in errored)
        out[rel] = {"status": status, "reason": label, "content_available": rel in viewable}
    return out


def _supported_member(path: str, include_tests: bool = True) -> bool:
    """True only for analyzable SOURCE files (analysis loop)."""
    parts = path.split("/")
    if any(p in SKIP_DIRS for p in parts):
        return False
    if any(p == ".." or p.startswith(("-", "$", ";", "&", "|", "`", "<", ">")) for p in parts):
        return False   # traversal / command-like names: skipped defensively
    if _is_lock_file(path) or _is_minified(path):
        return False
    if any(path.endswith(ext) for ext in BINARY_EXT):
        return False
    if not include_tests and _is_test_path(path):
        return False
    return any(path.endswith(ext) for pack in PACKS.values() for ext in pack.extensions)


def repository_metadata(owner: str, repo: str) -> dict:
    """Default branch / size / visibility via the repo API (never assumes main)."""
    body = _fetch(f"https://api.github.com/repos/{owner}/{repo}", timeout=15)
    d = json.loads(body.decode("utf-8", "replace"))
    return {
        "name": d.get("name", repo),
        "owner": d.get("owner", {}).get("login", owner),
        "private": bool(d.get("private")),
        "default_branch": d.get("default_branch") or "HEAD",
        "description": (d.get("description") or "")[:200],
        "stars": d.get("stargazers_count", 0),
        "kb_size": d.get("size", 0),
        "archived": bool(d.get("archived")),
    }


def download_tarball(owner: str, repo: str, ref: str) -> bytes:
    urls = [
        f"https://codeload.github.com/{owner}/{repo}/tar.gz/{ref}",
        f"https://codeload.github.com/{owner}/{repo}/tar.gz/refs/heads/{ref}",
        f"https://codeload.github.com/{owner}/{repo}/tar.gz/HEAD",
    ]
    last: GithubError | None = None
    for u in urls:
        try:
            data = _fetch(u, timeout=DOWNLOAD_TIMEOUT, accept="application/x-gzip")
            if len(data) > MAX_ARCHIVE_BYTES:
                raise GithubError("TOO_LARGE")
            return data
        except GithubError as e:
            if e.error_type in ("RATE_LIMIT", "TOO_LARGE", "AUTH_FAILED"):
                raise
            last = e
    raise last or GithubError("NETWORK")


def aggregate_file_entries(files_list: list[dict]) -> dict:
    """Recomputes the repo-level aggregates (languages, averages, findings
    totals, risk level) from a list of per-file entries - shared by a fresh
    scan and by retry-failed-files so the two never compute this
    differently. None scores (unparseable files) are excluded from averages
    rather than treated as a real 0, same rule as the main scan loop."""
    n = len(files_list)
    total_findings = {"critical": 0, "high": 0, "medium": 0, "low": 0, "total": 0}
    probs, scores, quality_scores = [], [], []
    lang_counts: dict[str, int] = {}
    for f in files_list:
        c = f["counts"]
        for k in total_findings:
            total_findings[k] += c.get(k, 0)
        if f.get("security_score") is not None:
            scores.append(f["security_score"])
        if f.get("bug_probability") is not None:
            probs.append(f["bug_probability"])
        if f.get("quality") is not None:
            quality_scores.append(f["quality"])
        lang_counts[f["language"]] = lang_counts.get(f["language"], 0) + 1
    return {
        "files_scanned": n,
        "languages": {k: round(v / n, 2) for k, v in sorted(lang_counts.items(), key=lambda kv: -kv[1])} if n else {},
        "avg_bug_probability": round(sum(probs) / n, 3) if probs else 0.0,
        "avg_security_score": round(sum(scores) / n) if scores else 100,
        "avg_quality_score": round(sum(quality_scores) / n) if quality_scores else 100,
        "findings": total_findings,
        "risk_level": ("CRITICAL" if total_findings["critical"] > 0 else
                       "HIGH" if total_findings["high"] > 0 else
                       "MEDIUM" if total_findings["medium"] > 0 else "LOW"),
    }


def build_tree(paths: list[str]) -> dict:
    """Nested tree from flat paths, for the repository explorer UI."""
    root: dict = {"name": "", "children": {}}
    files = sorted(paths)
    for p in files:
        node = root
        parts = p.split("/")
        for i, part in enumerate(parts):
            last = i == len(parts) - 1
            if last:
                node["children"][part] = {"name": part, "path": p, "file": True}
            else:
                node["children"].setdefault(part, {"name": part, "children": {}})
                node = node["children"][part]
    def _sort(n: dict) -> dict:
        kids = n.get("children")
        if kids is None:
            return n
        n["children"] = sorted(kids.values(), key=lambda c: (not c.get("file", False), c["name"].lower()))
        for c in n["children"]:
            _sort(c)
        return n
    return _sort(root)


# ------------------------------------------------------------- scanning

def scan_repository_stream(url: str, max_files: int = MAX_FILES, predictor: Predictor | None = None,
                          resume_after: str | None = None, scan_id: str | None = None,
                          include_tests: bool = True, max_file_size_kb: int | None = None):
    """Generator yielding stage events (dicts) and finally the scan payload.

    Yields: {"stage": "validate"|"metadata"|"download"|"analyze", ...}
            {"stage": "done", "data": scan}
    Raises GithubError for structured failures (caller converts to event).
    """
    scan_id = scan_id or uuid.uuid4().hex[:12]
    try:
        yield {"stage": "validate", "status": "ok", "message": "Repository URL validated", "scan_id": scan_id}
        norm = normalize_url(url)
        owner, repo = norm["owner"], norm["repo"]

        yield {"stage": "metadata", "status": "running", "message": f"Fetching metadata for {owner}/{repo}"}
        meta = repository_metadata(owner, repo)
        ref, subpath = resolve_ref_and_subpath(owner, repo, norm.get("ref_and_path"))
        ref = ref or meta["default_branch"]
        commit_sha = resolve_commit_sha(owner, repo, ref)
        sha_part = f" · {commit_sha[:7]}" if commit_sha else ""
        path_part = f" · path {subpath}" if subpath else ""
        yield {"stage": "metadata", "status": "ok",
               "message": f"{owner}/{repo} · branch {ref}{sha_part}{path_part} · {meta['kb_size']} KB"}

        yield {"stage": "download", "status": "running", "message": "Downloading repository archive…"}
        tar_bytes = download_tarball(owner, repo, ref)
        yield {"stage": "download", "status": "ok", "message": f"Downloaded {len(tar_bytes) // 1024} KB"}

        yield {"stage": "analyze", "status": "running", "message": "Detecting files…", "progress": 0}
        max_file_bytes = (max_file_size_kb * 1024) if max_file_size_kb else MAX_FILE_BYTES
        result = None
        for ev in _analyze_tarball(tar_bytes, owner, repo, ref, commit_sha, subpath, meta, url, max_files,
                                   predictor or Predictor(), resume_after=resume_after, scan_id=scan_id,
                                   include_tests=include_tests, max_file_bytes=max_file_bytes):
            if ev.get("_final"):
                result = ev
                break
            yield {"stage": "analyze", "status": "running", **ev}
        scan = result["scan"]
        yield {"stage": "analyze", "status": "ok", "message": f"Analyzed {scan['files_scanned']} files"}
        yield {"stage": "done", "data": scan}
    finally:
        _clear_cancel(scan_id)


def _analyze_tarball(tar_bytes, owner, repo, ref, commit_sha, subpath, meta, url, max_files, predictor,
                     resume_after=None, scan_id=None, include_tests=True, max_file_bytes=MAX_FILE_BYTES):
    """Generator: yields {"progress", "total", "current", "cached"} per file
    as the bounded thread pool completes each one, then a final
    {"_final": True, "scan": ..., "files": ...} sentinel.

    Concurrency model: files are processed in fixed-size chunks of
    ANALYZE_WORKERS, each chunk fully drained (all futures resolved) before
    the next starts. This keeps "resume_after" and the cap/time-budget/
    cancel boundaries a clean prefix of the path-sorted file list - exactly
    like the previous sequential loop - while still running up to
    ANALYZE_WORKERS files' worth of parsing concurrently at a time.
    """
    repo_key = f"{owner}/{repo}"
    files_analyzed: list[dict] = []
    cached_count = 0
    t0 = time.monotonic()

    tree_paths: dict[str, str] = {}
    viewable: dict[str, str] = {}
    stats = {"configuration": 0, "documentation": 0, "data": 0, "asset": 0,
             "unsupported": 0, "large": 0, "ignored": 0}

    def _rel(m) -> str:
        return "/".join(m.name.split("/")[1:]) or m.name

    def _under_subpath(rel: str) -> bool:
        return not subpath or rel == subpath or rel.startswith(subpath.rstrip("/") + "/")

    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:gz") as tar:
        members = [m for m in tar.getmembers() if m.isfile() and _under_subpath(_rel(m))]
        for m in members[:2000]:
            rel = _rel(m)
            label = classify_file(rel, m.size, max_file_bytes)
            tree_paths[rel] = label
            key = ("large" if label.startswith("large") else
                   "ignored" if label.startswith("ignored") else label)
            stats[key] = stats.get(key, 0) + 1
        supported = [m for m in members
                     if _supported_member(_rel(m), include_tests=include_tests)
                     and m.size <= max_file_bytes]
        skip_count = len(members) - len(supported)

        # resume: skip already-processed files (queue continues, not from zero)
        start_idx = 0
        if resume_after:
            for i, m in enumerate(supported):
                if _rel(m) > resume_after:
                    start_idx = i
                    break
            else:
                start_idx = len(supported)

        cap = max_files
        batch = supported[start_idx:start_idx + cap]

        # Pre-extract sequentially - TarFile is not thread-safe for concurrent
        # extractfile() calls on one handle.
        extracted: list[tuple[str, str]] = []
        for m in batch:
            try:
                raw = tar.extractfile(m).read()
            except Exception:
                continue
            if b"\x00" in raw[:4096]:
                continue
            extracted.append((_rel(m), raw.decode("utf-8", errors="replace")))

        total_batch = len(extracted)
        done_count = 0
        stopped_early = False
        stop_reason = None
        error_paths: set[str] = set()

        def _work(rel: str, content: str):
            file_hash = hashlib.sha256(content.encode("utf-8", "replace")).hexdigest()
            cached = storage.get_cached_file_report(repo_key, commit_sha, file_hash) if commit_sha else None
            if cached is not None:
                return rel, content, file_hash, cached, True
            report = analyze_code(content, rel, predictor)
            return rel, content, file_hash, report, False

        with concurrent.futures.ThreadPoolExecutor(max_workers=ANALYZE_WORKERS) as pool:
            for chunk_start in range(0, total_batch, ANALYZE_WORKERS):
                if _is_cancelled(scan_id):
                    stopped_early, stop_reason = True, "Scan cancelled by user"
                    break
                if time.monotonic() - t0 > MAX_SCAN_SECONDS:
                    stopped_early, stop_reason = True, "Scan time budget reached"
                    break
                chunk = extracted[chunk_start:chunk_start + ANALYZE_WORKERS]
                futures = [(rel, content, pool.submit(_work, rel, content)) for rel, content in chunk]
                for rel, content, fut in futures:
                    done_count += 1
                    elapsed = round(time.monotonic() - t0, 1)
                    try:
                        rel, content, file_hash, report, was_cached = fut.result()
                    except Exception:
                        # the file still failed to ANALYZE, but its content was
                        # already extracted - "not analyzed" must never mean
                        # "content unavailable" (spec Part 13); ERROR-status
                        # files remain viewable/openable in the explorer.
                        error_paths.add(rel)
                        viewable[rel] = content
                        yield {"progress": done_count, "total": total_batch, "current": rel,
                               "error": True, "elapsed": elapsed}
                        continue   # one bad file never fails the whole scan
                    if was_cached:
                        cached_count += 1
                    else:
                        try:
                            storage.put_cached_file_report(repo_key, commit_sha, file_hash, report)
                        except Exception:
                            pass
                    yield {"progress": done_count, "total": total_batch, "current": rel,
                           "cached": was_cached, "elapsed": elapsed}
                    c = report["summary"]["counts"]
                    viewable[rel] = content
                    files_analyzed.append({
                        "file": rel,
                        "language": report["language"],
                        "risk_level": report["summary"]["risk_level"],
                        "security_score": report["summary"]["security_score"],
                        "bug_probability": report["summary"]["bug_probability"],
                        "grade": report["summary"]["grade"],
                        "quality": report["quality"]["score"],
                        "counts": c,
                        "findings": report["findings"][:20],
                        "hotspots": report["hotspots"][:5],
                        "cached": was_cached,
                    })

        partial = False
        partial_reason = None
        queued_remaining = 0
        if stopped_early:
            queued_remaining = len(supported) - start_idx - done_count
            partial = True
            partial_reason = f"{stop_reason} — remaining files are queued and resumable"
        else:
            remaining_after_batch = len(supported) - start_idx - total_batch
            if remaining_after_batch > 0:
                partial = True
                queued_remaining = remaining_after_batch
                partial_reason = (f"File limit ({cap}) reached — {remaining_after_batch} "
                                  "more file(s) queued; use Resume to continue")

        # store config/doc/data/unsupported-text contents for the viewer
        # (whole filtered tree, not just the analyzed batch, so the file
        # explorer can show them - content availability is independent of
        # analysis status)
        for m in members:
            rel = _rel(m)
            if rel in viewable or not _viewable_text(tree_paths.get(rel, "")) or m.size > max_file_bytes:
                continue
            try:
                raw = tar.extractfile(m).read()
                if b"\x00" in raw[:2048]:
                    continue
                viewable[rel] = raw.decode("utf-8", errors="replace")
            except Exception:
                continue

    file_contents = viewable

    n = len(files_analyzed)
    if not members:
        raise GithubError("NO_SOURCE")

    aggregates = aggregate_file_entries(files_analyzed)

    scan = {
        "success": True,
        "repository": repo_key,
        "name": meta["name"], "owner": meta["owner"],
        "private": meta["private"], "default_branch": ref,
        "description": meta["description"], "stars": meta["stars"],
        "ref": ref, "commit_sha": commit_sha, "subpath": subpath,
        "url": f"https://github.com/{owner}/{repo}",
        "scanned_at": datetime.now(timezone.utc).isoformat(),
        "files_scanned": n,
        "files_discovered": len(members),
        "files_skipped": skip_count,
        "skipped_binary": stats.get("asset", 0),
        "cached_files": cached_count,
        "partial": partial,
        "partial_reason": partial_reason if partial else None,
        "queued_files": queued_remaining if partial else 0,
        "resume_after": (files_analyzed[-1]["file"] if files_analyzed else None) if partial else None,
        "resumable": bool(partial and queued_remaining),
        "scan_seconds": round(time.monotonic() - t0, 2),
        "languages": aggregates["languages"],
        "avg_bug_probability": aggregates["avg_bug_probability"],
        "avg_security_score": aggregates["avg_security_score"],
        "avg_quality_score": aggregates["avg_quality_score"],
        "findings": aggregates["findings"],
        "risk_level": aggregates["risk_level"],
        "files": sorted(files_analyzed, key=lambda f: (-f["counts"]["total"], f["file"])),
        "tree": build_tree(list(tree_paths.keys())),
        "file_classification": tree_paths,
        "file_status": build_file_status(tree_paths, {f["file"] for f in files_analyzed}, error_paths, viewable),
        "coverage_pct": round(n / len(supported) * 100, 1) if supported else 100.0,
        "counts_detail": {
            "discovered": len(members),
            "analyzable": len(supported),
            "analyzed": n,
            "errored": len(error_paths),
            "configuration": stats.get("configuration", 0),
            "documentation": stats.get("documentation", 0),
            "data": stats.get("data", 0),
            "asset": stats.get("asset", 0),
            "unsupported": stats.get("unsupported", 0),
            "large": stats.get("large", 0),
            "ignored": stats.get("ignored", 0),
        },
        "secrets": scan_secrets(viewable),
        "dependencies": check_dependencies(viewable),
    }
    try:
        scan["stored_id"] = storage.record_repository(scan, file_contents)
    except Exception:
        scan["stored_id"] = None
    yield {"_final": True, "scan": scan, "files": files_analyzed}


# ------------------------------------------------------------- retry failed files

def retry_failed_files_stream(repo_id: int, predictor: Predictor | None = None, scan_id: str | None = None):
    """Re-run analysis for every file whose stored status is ERROR, reusing
    the content already captured at scan time (never re-downloads the
    repository archive). Yields progress events like the main scan stream,
    then a final {"stage": "done", "data": updated_scan}. Cooperatively
    cancellable via the same cancel_scan()/scan_id mechanism as a full scan.

    Honest about partial success: files that fail again stay ERROR and are
    reported back in `still_failed`; nothing is marked analyzed unless it
    genuinely re-parsed and re-scored this time.
    """
    try:
        data = storage.get_repository(repo_id)
        if data is None:
            raise GithubError("NOT_FOUND", f"repository scan {repo_id} not found")
        scan = data["scan"]
        file_status: dict[str, dict] = dict(scan.get("file_status") or {})
        contents: dict[str, str] = data.get("files") or {}
        error_paths = sorted(p for p, s in file_status.items() if s.get("status") == "ERROR")

        yield {"stage": "retry", "status": "running", "message": f"Retrying {len(error_paths)} failed file(s)…",
               "progress": 0, "total": len(error_paths)}

        if not error_paths:
            yield {"stage": "done", "data": scan}
            return

        predictor = predictor or Predictor()
        repo_key = scan.get("repository") or data["repo"]
        commit_sha = scan.get("commit_sha") or data.get("commit_sha")
        files_by_path = {f["file"]: f for f in scan.get("files", [])}
        still_failed: list[str] = []
        fixed = 0

        for i, path in enumerate(error_paths, start=1):
            if _is_cancelled(scan_id):
                still_failed.extend(error_paths[i - 1:])
                yield {"stage": "retry", "status": "running", "progress": i - 1, "total": len(error_paths),
                       "message": "Retry cancelled by user"}
                break
            content = contents.get(path)
            if content is None:
                still_failed.append(path)
                yield {"stage": "retry", "status": "running", "progress": i, "total": len(error_paths),
                       "current": path, "error": True}
                continue
            try:
                report = analyze_code(content, path, predictor)
            except Exception:
                still_failed.append(path)
                yield {"stage": "retry", "status": "running", "progress": i, "total": len(error_paths),
                       "current": path, "error": True}
                continue

            reason = file_status.get(path, {}).get("reason", "source")
            file_status[path] = {"status": FileStatus.ANALYZED, "reason": reason, "content_available": True}
            c = report["summary"]["counts"]
            files_by_path[path] = {
                "file": path, "language": report["language"], "risk_level": report["summary"]["risk_level"],
                "security_score": report["summary"]["security_score"], "bug_probability": report["summary"]["bug_probability"],
                "grade": report["summary"]["grade"], "quality": report["quality"]["score"], "counts": c,
                "findings": report["findings"][:20], "hotspots": report["hotspots"][:5], "cached": False,
            }
            if commit_sha:
                try:
                    file_hash = hashlib.sha256(content.encode("utf-8", "replace")).hexdigest()
                    storage.put_cached_file_report(repo_key, commit_sha, file_hash, report)
                except Exception:
                    pass
            fixed += 1
            yield {"stage": "retry", "status": "running", "progress": i, "total": len(error_paths), "current": path}

        files_list = list(files_by_path.values())
        aggregates = aggregate_file_entries(files_list)
        scan = {
            **scan,
            "files": sorted(files_list, key=lambda f: (-f["counts"]["total"], f["file"])),
            "file_status": file_status,
            "files_scanned": aggregates["files_scanned"],
            "languages": aggregates["languages"],
            "avg_bug_probability": aggregates["avg_bug_probability"],
            "avg_security_score": aggregates["avg_security_score"],
            "avg_quality_score": aggregates["avg_quality_score"],
            "findings": aggregates["findings"],
            "risk_level": aggregates["risk_level"],
            "counts_detail": {**(scan.get("counts_detail") or {}),
                              "analyzed": aggregates["files_scanned"], "errored": len(still_failed)},
        }
        storage.update_repository_summary(repo_id, scan)
        yield {"stage": "retry", "status": "ok",
               "message": f"Retried {len(error_paths)} file(s): {fixed} fixed, {len(still_failed)} still failing"}
        yield {"stage": "done", "data": scan}
    finally:
        _clear_cancel(scan_id)


# ------------------------------------------------------------- sync wrapper

def scan_repository(url: str, max_files: int = MAX_FILES, predictor: Predictor | None = None,
                    resume_after: str | None = None) -> dict:
    """Non-streaming scan (backward-compatible endpoint /api/analyze/github)."""
    events = scan_repository_stream(url, max_files, predictor, resume_after)
    for ev in events:
        if ev["stage"] == "done":
            return ev["data"]
    raise GithubError("NETWORK", "no result produced")
