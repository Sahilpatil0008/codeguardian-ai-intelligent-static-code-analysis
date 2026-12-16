"""
Repository-wide secrets scan + OSV.dev dependency vulnerability check.

Both are deliberately separate, clearly-labelled passes distinct from the
per-file rule-based findings in analyze_code() (which only look at SOURCE
files reachable by a language pack): the secrets scan covers every viewable
text file (README, .env, config, data) and the dependency check is a
manifest-level lookup against a free, public vulnerability database, not a
static-analysis rule. Both degrade gracefully (secrets scan never touches
the network; the OSV check falls back to an offline-labelled empty result
on any network failure) so neither can fail a repository scan.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

from ..core.redact import GENERIC_TOKEN, SECRET_ASSIGN

MAX_SECRETS_PER_FILE = 10
MAX_SECRETS_TOTAL = 200

# SECRET_ASSIGN (core.redact) only matches QUOTED values ("secret = 'x'") -
# right for redacting code, but .env files use unquoted KEY=VALUE, which it
# would silently miss. Separate pattern so core.redact's code-path behaviour
# is untouched.
ENV_ASSIGN = re.compile(
    r"""(?i)\b([\w-]*(password|passwd|secret|api_?key|auth_?token|access_?key|private_?key|credentials)[\w-]*)"""
    r"""(\s*[:=]\s*)([^\s#"']{4,})"""
)


def scan_secrets(viewable: dict[str, str]) -> dict:
    """Secret-shaped literals across ALL text files in the repo (not just
    source) - README, .env, YAML config, etc. Only redacted snippets are
    returned; the raw secret value never leaves this function."""
    findings = []
    for path, content in viewable.items():
        if len(findings) >= MAX_SECRETS_TOTAL:
            break
        per_file = 0
        for i, line in enumerate(content.split("\n"), start=1):
            if per_file >= MAX_SECRETS_PER_FILE:
                break
            if not (SECRET_ASSIGN.search(line) or GENERIC_TOKEN.search(line) or ENV_ASSIGN.search(line)):
                continue
            redacted = SECRET_ASSIGN.sub(lambda m: f"{m.group(1)}{m.group(3)}\"***REDACTED***\"", line)
            redacted = ENV_ASSIGN.sub(lambda m: f"{m.group(1)}{m.group(3)}***REDACTED***", redacted)
            redacted = GENERIC_TOKEN.sub("***REDACTED***", redacted)
            findings.append({"file": path, "line": i, "snippet": redacted.strip()[:200]})
            per_file += 1
    return {"count": len(findings), "findings": findings}


# ------------------------------------------------------------- OSV.dev

OSV_URL = "https://api.osv.dev/v1/querybatch"
OSV_TIMEOUT = 10.0

_REQ_LINE_RE = re.compile(r"^([A-Za-z0-9_.\-]+)\s*(==|>=|<=|~=|!=)?\s*([A-Za-z0-9_.\-]*)")


def _parse_requirements_txt(text: str) -> list[tuple[str, str | None]]:
    deps = []
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line or line.startswith(("-", "git+", "http")):
            continue
        m = _REQ_LINE_RE.match(line)
        if not m:
            continue
        name, op, version = m.group(1), m.group(2), m.group(3)
        deps.append((name, version if (op == "==" and version) else None))
    return deps


def _parse_package_json(text: str) -> list[tuple[str, str | None]]:
    deps = []
    try:
        d = json.loads(text)
    except Exception:
        return deps
    for section in ("dependencies", "devDependencies"):
        for name, spec in (d.get(section) or {}).items():
            version = re.sub(r"^[\^~>=<]+", "", str(spec)).strip() or None
            deps.append((name, version))
    return deps


def check_dependencies(viewable: dict[str, str]) -> dict:
    """OSV.dev batch vulnerability lookup for requirements.txt / package.json
    dependencies with a pinned version. Clearly labelled 'source' so the UI
    never presents this as equivalent to the static-analysis findings."""
    queries: list[dict] = []
    index: list[tuple[str, str, str]] = []
    for path, content in viewable.items():
        base = path.rsplit("/", 1)[-1].lower()
        if base == "requirements.txt":
            for name, version in _parse_requirements_txt(content):
                if version:
                    queries.append({"package": {"name": name, "ecosystem": "PyPI"}, "version": version})
                    index.append((path, name, version))
        elif base == "package.json":
            for name, version in _parse_package_json(content):
                if version and re.fullmatch(r"[0-9][0-9A-Za-z.\-+]*", version):
                    queries.append({"package": {"name": name, "ecosystem": "npm"}, "version": version})
                    index.append((path, name, version))

    if not queries:
        return {"source": "osv.dev", "checked": 0, "vulnerable": [],
                "note": "No requirements.txt/package.json dependency with a pinned version found."}

    try:
        req = urllib.request.Request(
            OSV_URL, data=json.dumps({"queries": queries}).encode(),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(req, timeout=OSV_TIMEOUT) as r:
            body = json.loads(r.read().decode("utf-8", "replace"))
    except Exception:
        return {"source": "offline", "checked": len(queries), "vulnerable": [],
                "note": "OSV.dev unreachable - dependency vulnerability check skipped (offline fallback)."}

    vulnerable = []
    for (path, name, version), result in zip(index, body.get("results", [])):
        vulns = result.get("vulns") or []
        if vulns:
            vulnerable.append({
                "file": path, "name": name, "version": version,
                "vulns": [{"id": v.get("id"), "summary": (v.get("summary") or "")[:200]} for v in vulns[:5]],
            })
    return {"source": "osv.dev", "checked": len(queries), "vulnerable": vulnerable}
