"""
CodeGuardian AI - storage layer (SQLite via stdlib).

Tables:
  scans        - editor analyses history (no source code stored by default;
                 only hashes + scores, per privacy requirement)
  repositories - repo scan results incl. file contents (capped) for the
                 repository explorer / file viewer, with secret redaction

Retention: CG_HISTORY_KEEP (default 200) - oldest rows pruned per insert.
DB path: CG_DB_PATH (default backend/data/codeguardian.db, gitignored).
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
from pathlib import Path

from .core.redact import redact_secrets

_DB_LOCK = threading.Lock()
_BACKEND_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = _BACKEND_ROOT / "data" / "codeguardian.db"


def _db_path() -> Path:
    """Always an absolute path, anchored to the backend package location -
    never to the process's current working directory. DEFAULT_DB is already
    absolute (derived from __file__). A CG_DB_PATH override is honored, but
    a *relative* override is resolved against _BACKEND_ROOT, not cwd, so
    starting uvicorn from a different directory can never silently point
    at a different (or empty) database file."""
    raw = os.environ.get("CG_DB_PATH")
    if not raw:
        return DEFAULT_DB
    p = Path(raw)
    return p if p.is_absolute() else (_BACKEND_ROOT / p)


def _keep() -> int:
    try:
        return int(os.environ.get("CG_HISTORY_KEEP", "200"))
    except ValueError:
        return 200


def _conn() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def _column_names(c: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in c.execute(f"PRAGMA table_info({table})").fetchall()}


def init() -> None:
    with _DB_LOCK, _conn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS scans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts REAL NOT NULL,
            kind TEXT NOT NULL,             -- 'editor' | 'repository'
            name TEXT NOT NULL,
            language TEXT,
            file_hash TEXT,
            security_score INTEGER,
            quality_score INTEGER,
            bug_probability REAL,
            risk_level TEXT,
            grade TEXT,
            overall INTEGER,
            counts_json TEXT
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS repositories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts REAL NOT NULL,
            repo TEXT NOT NULL,
            url TEXT,
            summary_json TEXT NOT NULL,
            files_json TEXT,                -- redacted contents for viewer (capped)
            commit_sha TEXT
        )""")
        # Safe migration for DBs created before commit_sha existed - ALTER
        # TABLE ADD COLUMN is a no-op cost on SQLite and never touches
        # existing rows, so prior history keeps working unmodified.
        if "commit_sha" not in _column_names(c, "repositories"):
            c.execute("ALTER TABLE repositories ADD COLUMN commit_sha TEXT")
        c.execute("""CREATE TABLE IF NOT EXISTS file_cache (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts REAL NOT NULL,
            repo TEXT NOT NULL,
            commit_sha TEXT NOT NULL,
            file_hash TEXT NOT NULL,
            report_json TEXT NOT NULL
        )""")
        c.execute("""CREATE UNIQUE INDEX IF NOT EXISTS idx_file_cache_key
            ON file_cache (repo, commit_sha, file_hash)""")


# ------------------------------------------------------------- editor scans

def record_scan(report: dict, quality_score: int, overall: int, store_hash_of: str | None = None) -> int:
    init()
    digest = hashlib.sha256((store_hash_of or report["filename"]).encode()).hexdigest()[:16]
    with _DB_LOCK, _conn() as c:
        cur = c.execute(
            "INSERT INTO scans (ts, kind, name, language, file_hash, security_score, quality_score,"
            " bug_probability, risk_level, grade, overall, counts_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (time.time(), "editor", report["filename"], report.get("language"), digest,
             report["summary"]["security_score"], quality_score,
             report["summary"]["bug_probability"], report["summary"]["risk_level"],
             report["summary"]["grade"], overall,
             json.dumps(report["summary"]["counts"])),
        )
        _prune(c)
        return cur.lastrowid


def record_fix(rule_id: str, decision: str, before: dict, after: dict) -> None:
    """Track fix generations for history (fixes generated/verified/rejected)."""
    init()
    with _DB_LOCK, _conn() as c:
        c.execute(
            "INSERT INTO scans (ts, kind, name, language, file_hash, security_score, quality_score,"
            " bug_probability, risk_level, grade, overall, counts_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (time.time(), "fix", f"fix:{rule_id}", decision, None,
             after.get("security", 0), after.get("quality", 0),
             after.get("bug_probability", 0), decision, None, after.get("overall", 0),
             json.dumps({"before": before, "after": after})),
        )
        _prune(c)


def _prune(c: sqlite3.Connection) -> None:
    c.execute(f"DELETE FROM scans WHERE id <= (SELECT MAX(id) FROM scans) - {_keep()}")
    c.execute(f"DELETE FROM repositories WHERE id <= (SELECT MAX(id) FROM repositories) - 50")
    c.execute(f"DELETE FROM file_cache WHERE id <= (SELECT MAX(id) FROM file_cache) - 20000")


def history(limit: int = 50) -> list[dict]:
    init()
    with _DB_LOCK, _conn() as c:
        rows = c.execute(
            "SELECT id, ts, kind, name, language, security_score, quality_score, bug_probability,"
            " risk_level, grade, overall, counts_json FROM scans ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        item["counts"] = json.loads(item.pop("counts_json") or "{}")
        out.append(item)
    return out


# ------------------------------------------------------------- repositories

MAX_CONTENT_PER_FILE = 1_000_000   # matches scanner MAX_FILE_BYTES
MAX_STORED_FILES = 160


def record_repository(scan: dict, file_contents: dict[str, str]) -> int:
    """Store repo scan result; file contents redacted + capped for viewer."""
    init()
    stored: dict[str, str] = {}
    truncated_files: list[str] = []
    for path, content in list(file_contents.items())[:MAX_STORED_FILES]:
        clipped = content[:MAX_CONTENT_PER_FILE]
        if len(clipped) < len(content):
            truncated_files.append(path)
        red, _ = redact_secrets(clipped)
        stored[path] = red
    scan["_viewer_truncated"] = truncated_files[:20]
    scan_no_files = {**scan, "files": scan["files"], "_contents": None}
    with _DB_LOCK, _conn() as c:
        cur = c.execute(
            "INSERT INTO repositories (ts, repo, url, summary_json, files_json, commit_sha) VALUES (?,?,?,?,?,?)",
            (time.time(), scan["repository"], scan.get("url"),
             json.dumps(scan_no_files), json.dumps(stored), scan.get("commit_sha")),
        )
        _prune(c)
        return cur.lastrowid


# ------------------------------------------------------------- per-file cache

def get_cached_file_report(repo: str, commit_sha: str, file_hash: str) -> dict | None:
    """Look up a cached per-file analysis report keyed by (repo, commit_sha,
    file_hash). Cache is skipped entirely when commit_sha is unknown - an
    unstable key would otherwise silently reuse results across commits."""
    if not commit_sha:
        return None
    init()
    with _DB_LOCK, _conn() as c:
        row = c.execute(
            "SELECT report_json FROM file_cache WHERE repo=? AND commit_sha=? AND file_hash=?",
            (repo, commit_sha, file_hash),
        ).fetchone()
    return json.loads(row["report_json"]) if row else None


def put_cached_file_report(repo: str, commit_sha: str, file_hash: str, report: dict) -> None:
    if not commit_sha:
        return
    init()
    with _DB_LOCK, _conn() as c:
        c.execute(
            "INSERT OR REPLACE INTO file_cache (ts, repo, commit_sha, file_hash, report_json)"
            " VALUES (?,?,?,?,?)",
            (time.time(), repo, commit_sha, file_hash, json.dumps(report)),
        )
        _prune(c)


def repository_history(url: str, limit: int = 20) -> list[dict]:
    """Past scans of this exact repo URL, newest first - lightweight rows
    (not the full stored files) so a 'pick a scan to compare against' list
    doesn't have to fetch every historical scan's full payload."""
    init()
    with _DB_LOCK, _conn() as c:
        rows = c.execute(
            "SELECT id, ts, repo, summary_json, commit_sha FROM repositories WHERE url=? ORDER BY id DESC LIMIT ?",
            (url, limit),
        ).fetchall()
    out = []
    for r in rows:
        summary = json.loads(r["summary_json"])
        out.append({
            "id": r["id"], "ts": r["ts"], "repo": r["repo"],
            "ref": summary.get("ref"),
            "commit_sha": r["commit_sha"],
            "risk_level": summary.get("risk_level"),
            "security_score": summary.get("avg_security_score"),
            "files_scanned": summary.get("files_scanned"),
            "findings_total": summary.get("findings", {}).get("total"),
        })
    return out


def get_repository(repo_id: int) -> dict | None:
    init()
    with _DB_LOCK, _conn() as c:
        row = c.execute("SELECT id, ts, repo, url, summary_json, files_json, commit_sha FROM repositories WHERE id=?",
                        (repo_id,)).fetchone()
    if row is None:
        return None
    return {
        "id": row["id"], "ts": row["ts"], "repo": row["repo"], "url": row["url"],
        "commit_sha": row["commit_sha"],
        "scan": json.loads(row["summary_json"]),
        "files": json.loads(row["files_json"] or "{}"),
    }


def update_repository_summary(repo_id: int, scan: dict) -> bool:
    """Overwrites a stored scan's summary_json in place (e.g. after retrying
    ERROR files) - never touches files_json/commit_sha, since retry re-uses
    the content already stored for that commit. Returns False if the row no
    longer exists (repo_id never created, or pruned since)."""
    init()
    scan_no_files = {**scan, "files": scan["files"], "_contents": None}
    with _DB_LOCK, _conn() as c:
        cur = c.execute("UPDATE repositories SET summary_json=? WHERE id=?",
                        (json.dumps(scan_no_files), repo_id))
        return cur.rowcount > 0


def update_repository_files(repo_id: int, file_updates: dict[str, str]) -> bool:
    """Merges NEW content for specific paths into a stored scan's
    files_json - unlike a retry (which only re-analyzes content that never
    changed), repo-wide Auto-Fix All genuinely patches file content, and its
    own disclaimer ("only this stored scan's content changes") is a real
    promise: without this, a second Fix All run (or the file viewer, or
    anything else reading stored content) would silently see the ORIGINAL,
    pre-fix text forever, since only the summary/counts were ever updated.
    Same redaction + size cap as the original `record_repository` write, so
    a patched file is never stored less safely than a freshly-scanned one.
    Returns False if the row no longer exists."""
    init()
    with _DB_LOCK, _conn() as c:
        row = c.execute("SELECT files_json FROM repositories WHERE id=?", (repo_id,)).fetchone()
        if row is None:
            return False
        files = json.loads(row["files_json"] or "{}")
        for path, content in file_updates.items():
            clipped = content[:MAX_CONTENT_PER_FILE]
            red, _ = redact_secrets(clipped)
            files[path] = red
        cur = c.execute("UPDATE repositories SET files_json=? WHERE id=?",
                        (json.dumps(files), repo_id))
        return cur.rowcount > 0
