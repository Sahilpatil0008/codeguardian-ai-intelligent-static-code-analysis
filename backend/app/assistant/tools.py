"""
CodeGuardian AI - Assistant tools (Phase 6).

Every tool is a thin wrapper around logic that already exists elsewhere in
the app (Phase 3's repository engine, Phase 4's verified repair engine, the
restricted runner) - nothing here re-implements analysis, repair or
execution. A tool either:
  - reads from the CURRENT analysis context (report/code/filename) passed in
    on every turn, or
  - calls the same real function routes.py calls for the equivalent HTTP
    endpoint (generate_and_verify, scan_repository, runner.run_code, ...).

Every tool returns a plain dict. On anything it cannot honestly answer (no
analysis loaded, finding not found, file not in context) it returns
{"error": "..."} - callers must surface that verbatim rather than guessing,
per the "never invent an answer" rule. Nothing here ever mutates code; the
one real "apply" action in the whole app is the editor's own Apply Fix
button - apply_fix() only hands back a verified patch + the action payload
that triggers it.
"""
from __future__ import annotations

from .. import storage
from ..analysis.pipeline import analyze_code
from ..analysis.verify_fix import generate_and_verify
from ..core.quality import compute_quality
from ..core.risk import overall_risk
from ..core.languages import detect_language
from ..api import github_scan as gs
from ..api.runner import compilers_available, run_code as run_code_dispatch
from ..core.middleware import run_code_enabled

MAX_LISTED_FINDINGS = 20
MAX_OUTPUT_CHARS = 2000


def _slim_finding(f: dict) -> dict:
    return {
        "rule_id": f["rule_id"], "line": f["line"], "end_line": f.get("end_line", f["line"]),
        "severity": f["severity"], "type": f["type"], "title": f["title"],
        "cwe": f.get("cwe"), "confidence": f.get("confidence"),
    }


def _find_finding(report: dict, args: dict) -> dict | None:
    """Resolves one finding from the current report by (rule_id, line), by
    cwe, or - with no reference at all - the highest-priority one (findings
    are already priority-sorted by analyze_code). Never guesses across
    files; only ever looks at what is actually loaded."""
    findings = report.get("findings") or []
    rule_id, line, cwe = args.get("rule_id"), args.get("line"), args.get("cwe")
    if rule_id or line is not None:
        for f in findings:
            if (rule_id is None or f["rule_id"] == rule_id) and (line is None or abs(f["line"] - line) <= 2):
                return f
        return None
    if cwe:
        for f in findings:
            if (f.get("cwe") or "").lower() == str(cwe).lower():
                return f
        return None
    return findings[0] if findings else None


def _no_report() -> dict:
    return {"error": "No analysis is currently loaded. Analyze code (or scan a repository) first."}


# ------------------------------------------------------------- tools

def list_findings(args: dict, ctx: dict) -> dict:
    report = ctx.get("report")
    if not report:
        return _no_report()
    out = report.get("findings") or []
    if args.get("severity"):
        out = [f for f in out if f["severity"] == args["severity"]]
    if args.get("type"):
        out = [f for f in out if f["type"] == args["type"]]
    if args.get("rule_id"):
        out = [f for f in out if f["rule_id"] == args["rule_id"]]
    if args.get("cwe"):
        out = [f for f in out if (f.get("cwe") or "").lower() == str(args["cwe"]).lower()]
    return {
        "filename": report.get("filename"),
        "total_matching": len(out),
        "findings": [_slim_finding(f) for f in out[:MAX_LISTED_FINDINGS]],
        "truncated": len(out) > MAX_LISTED_FINDINGS,
    }


def explain_finding(args: dict, ctx: dict) -> dict:
    report = ctx.get("report")
    if not report:
        return _no_report()
    f = _find_finding(report, args)
    if f is None:
        return {"error": "No finding matches that reference in the current analysis."}
    return {
        "filename": report.get("filename"), "rule_id": f["rule_id"], "line": f["line"],
        "title": f["title"], "severity": f["severity"], "cwe": f.get("cwe"),
        "confidence": f.get("confidence"), "explanation": f.get("explanation"),
        "fix_summary": f.get("fix_summary"), "snippet": f.get("snippet"),
    }


def get_function_risk(args: dict, ctx: dict) -> dict:
    report = ctx.get("report")
    if not report:
        return _no_report()
    hotspots = report.get("hotspots") or []
    if not hotspots:
        return {"message": "No function definitions found in the current analysis.", "hotspots": []}
    limit = int(args.get("limit") or 5)
    return {"filename": report.get("filename"), "hotspots": hotspots[:limit], "total": len(hotspots)}


def get_scores(args: dict, ctx: dict) -> dict:
    report = ctx.get("report")
    if not report:
        return _no_report()
    if report["summary"].get("security_score") is None:
        return {"error": f"{report.get('filename')} does not currently parse - there is no score to report yet."}
    quality = compute_quality(report["metrics"], report["summary"])
    risk = overall_risk(quality, report["summary"])
    return {
        "filename": report.get("filename"),
        "security_score": report["summary"]["security_score"],
        "quality_score": quality["score"],
        "bug_probability": report["summary"]["bug_probability"],
        "overall_score": risk["overall_score"], "verdict": risk["verdict"], "formula": risk["formula"],
        "dimensions": quality["dimensions"], "counts": report["summary"]["counts"],
    }


def generate_fix(args: dict, ctx: dict) -> dict:
    report, code, filename = ctx.get("report"), ctx.get("code"), ctx.get("filename")
    if not report or not code:
        return _no_report()
    f = _find_finding(report, args)
    if f is None:
        return {"error": "No finding matches that reference in the current analysis."}
    result = generate_and_verify(code, filename, f)
    return {
        "rule_id": f["rule_id"], "line": f["line"], "title": f["title"],
        "status": result.status, "reasons": result.reasons, "description": result.description,
        "before": result.before, "after": result.after, "changed_lines": result.changed_lines,
        "fixed_code": result.fixed_code if result.status in ("VERIFIED", "VERIFIED_WITH_WARNINGS") else None,
        "patch_hunk": result.patch_hunk.to_dict() if result.patch_hunk else None,
    }


def apply_fix(args: dict, ctx: dict) -> dict:
    """The patch is re-derived and re-verified (deterministic given the same
    code+target - nothing is cached by an id), then handed back as an
    ACTION: this never silently rewrites code server-side, it returns the
    same {type: "open-fix", payload} the UI's existing Apply Fix flow
    already understands."""
    payload = generate_fix(args, ctx)
    if "error" in payload:
        return payload
    applied = payload["status"] in ("VERIFIED", "VERIFIED_WITH_WARNINGS")
    out = {**payload, "applied": applied}
    if applied:
        out["action"] = {"type": "open-fix", "payload": {"rule_id": payload["rule_id"], "line": payload["line"]}}
    return out


def analyze_file(args: dict, ctx: dict) -> dict:
    path = args.get("path")
    report, filename = ctx.get("report"), ctx.get("filename")
    if path is None or path == filename:
        if not report:
            return _no_report()
        return {"filename": filename, "summary": report["summary"],
                "findings": [_slim_finding(f) for f in (report.get("findings") or [])[:MAX_LISTED_FINDINGS]]}
    repo_id = ctx.get("repo_stored_id")
    if not repo_id:
        return {"error": f"'{path}' is not the currently open file, and no repository scan is loaded to look it up in."}
    data = storage.get_repository(repo_id)
    if data is None:
        return {"error": "The referenced repository scan is no longer available."}
    content = data["files"].get(path)
    if content is None:
        return {"error": f"'{path}' has no stored content in this repository scan (binary, too large, or never fetched)."}
    report2 = analyze_code(content, path)
    return {"filename": path, "summary": report2["summary"],
            "findings": [_slim_finding(f) for f in report2["findings"][:MAX_LISTED_FINDINGS]]}


def analyze_repository(args: dict, ctx: dict) -> dict:
    url = args.get("url") or ctx.get("repo_url")
    if not url:
        return {"error": "No repository URL was given, and none is currently loaded."}
    max_files = min(int(args.get("max_files") or 40), 100)
    try:
        scan = gs.scan_repository(url, max_files=max_files)
    except gs.GithubError as e:
        return {"error": e.message}
    return {
        "repository": scan["repository"], "risk_level": scan["risk_level"],
        "avg_security_score": scan["avg_security_score"], "files_scanned": scan["files_scanned"],
        "files_discovered": scan["files_discovered"], "findings": scan["findings"],
        "stored_id": scan.get("stored_id"),
    }


_SORT_KEYS = {"critical", "high", "medium", "low", "total", "security_score"}


def list_repository_files(args: dict, ctx: dict) -> dict:
    """Per-file status across the WHOLE currently loaded repository scan -
    answers "which files have the most critical issues" honestly, from the
    same `scan["files"]` list the Repository dashboard itself renders, not
    a re-derived or estimated one."""
    repo_id = ctx.get("repo_stored_id")
    if not repo_id:
        return {"error": "No repository scan is currently loaded. Scan a repository first."}
    data = storage.get_repository(repo_id)
    if data is None:
        return {"error": "The currently loaded repository scan is no longer available."}
    files = list(data["scan"].get("files") or [])
    sort_by = args.get("sort_by") or "critical"
    if sort_by not in _SORT_KEYS:
        sort_by = "critical"
    if sort_by == "security_score":
        files.sort(key=lambda f: f.get("security_score") if f.get("security_score") is not None else 100)
    else:
        files.sort(key=lambda f: -(f.get("counts") or {}).get(sort_by, 0))
    limit = min(int(args.get("limit") or 10), 50)
    return {
        "repository": data["repo"], "total_files": len(files), "sorted_by": sort_by,
        "files": [
            {"file": f["file"], "language": f.get("language"), "risk_level": f.get("risk_level"),
             "security_score": f.get("security_score"), "counts": f.get("counts")}
            for f in files[:limit]
        ],
    }


def repository_fix_all(args: dict, ctx: dict) -> dict:
    """Repo-wide verified Auto-Fix All, optionally scoped to ONE rule (e.g.
    "fix all the SQL injection issues" -> rule_id="CG-S104") - calls the
    EXACT same engine the Repository dashboard's own "Fix All (repo-wide)"
    button uses (api.routes._repository_fix_all_core), never a separate or
    reimplemented fix path. Common rule_id examples for the model to map a
    natural-language request onto: CG-S101 eval/exec, CG-S102 pickle
    deserialization, CG-S104 SQL string concatenation, CG-S106 weak hash,
    CG-S108 hardcoded secret, CG-B201 bare/swallowed except."""
    repo_id = ctx.get("repo_stored_id")
    if not repo_id:
        return {"error": "No repository scan is currently loaded. Scan a repository first."}
    rule_filter = {args["rule_id"]} if args.get("rule_id") else None
    from ..api.routes import _repository_fix_all_core
    from fastapi import HTTPException
    try:
        result = _repository_fix_all_core(repo_id, max_fixes_per_file=25, rule_filter=rule_filter)
    except HTTPException as e:
        return {"error": e.detail}
    changed = [r for r in result["per_file"] if r["fixed"]]
    return {
        "files_considered": result["files_considered"], "files_changed": result["files_changed"],
        "total_fixed": result["total_fixed"],
        "total_findings_before": result["total_findings_before"],
        "total_findings_after": result["total_findings_after"],
        "per_file_changed": [{"file": r["file"], "fixed": r["fixed"],
                              "before_findings": r["before_findings"], "after_findings": r["after_findings"]}
                             for r in changed],
        "rule_filter": args.get("rule_id"),
    }


def run_code(args: dict, ctx: dict) -> dict:
    if not run_code_enabled():
        return {"error": "Code execution is disabled in this deployment (CG_ENABLE_RUN_CODE=false)."}
    code = ctx.get("code")
    if not code:
        return {"error": "No code is currently loaded to run."}
    language = detect_language(ctx.get("filename") or "snippet.py", code).name
    if language not in ("python", "c", "cpp"):
        return {"error": f"Run Code does not support {language} yet."}
    if language in ("c", "cpp") and not compilers_available().get(language):
        compiler = "gcc" if language == "c" else "g++"
        return {"error": f"{compiler} is not installed on this server - {language.upper()} execution "
                         f"is unavailable here."}
    stdin = args.get("stdin")
    timeout = min(float(args.get("timeout") or 5), 15)
    result = run_code_dispatch(code, language, timeout, stdin)
    return {
        "status": result["status"], "ok": result["ok"],
        "stdout": (result["stdout"] or "")[:MAX_OUTPUT_CHARS],
        "stderr": (result["stderr"] or "")[:MAX_OUTPUT_CHARS],
        "error_type": result.get("error_type"), "error_line": result.get("error_line"),
        "exit_code": result.get("exit_code"), "blocked": result.get("blocked", False),
        "reasons": result.get("reasons", []),
    }


def open_in_editor(args: dict, ctx: dict) -> dict:
    line = args.get("line")
    if line is None:
        return {"error": "A line number is required to open the editor there."}
    return {"action": {"type": "open-fix", "payload": {"rule_id": args.get("rule_id"), "line": line}}}


TOOL_FUNCS = {
    "list_findings": list_findings,
    "explain_finding": explain_finding,
    "get_function_risk": get_function_risk,
    "get_scores": get_scores,
    "generate_fix": generate_fix,
    "apply_fix": apply_fix,
    "analyze_file": analyze_file,
    "analyze_repository": analyze_repository,
    "list_repository_files": list_repository_files,
    "repository_fix_all": repository_fix_all,
    "run_code": run_code,
    "open_in_editor": open_in_editor,
}

TOOL_SCHEMAS = [
    {"type": "function", "function": {
        "name": "list_findings",
        "description": "List findings in the currently loaded analysis, optionally filtered.",
        "parameters": {"type": "object", "properties": {
            "severity": {"type": "string", "enum": ["critical", "high", "medium", "low"]},
            "type": {"type": "string", "enum": ["security", "bug", "quality", "correctness"]},
            "rule_id": {"type": "string"}, "cwe": {"type": "string"},
        }}}},
    {"type": "function", "function": {
        "name": "explain_finding",
        "description": "Explain one specific finding from the current analysis (by rule_id+line, or cwe, or the highest-priority one if no reference is given).",
        "parameters": {"type": "object", "properties": {
            "rule_id": {"type": "string"}, "line": {"type": "integer"}, "cwe": {"type": "string"},
        }}}},
    {"type": "function", "function": {
        "name": "get_function_risk",
        "description": "List the riskiest functions (ML defect probability + security findings per function) in the current analysis.",
        "parameters": {"type": "object", "properties": {"limit": {"type": "integer"}}}}},
    {"type": "function", "function": {
        "name": "get_scores",
        "description": "Get the current file's security score, quality score, bug probability and overall risk verdict, with the formula.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "generate_fix",
        "description": "Generate and verify a deterministic patch for one finding (by rule_id+line, cwe, or the highest-priority one). Returns VERIFIED / VERIFIED_WITH_WARNINGS / NEEDS_REVIEW / REJECTED - never silently applies anything.",
        "parameters": {"type": "object", "properties": {
            "rule_id": {"type": "string"}, "line": {"type": "integer"}, "cwe": {"type": "string"},
        }}}},
    {"type": "function", "function": {
        "name": "apply_fix",
        "description": "Generate, verify, and - only if VERIFIED - return the action that applies the fix in the editor. Never applies an unverified patch.",
        "parameters": {"type": "object", "properties": {
            "rule_id": {"type": "string"}, "line": {"type": "integer"}, "cwe": {"type": "string"},
        }}}},
    {"type": "function", "function": {
        "name": "analyze_file",
        "description": "Analyze a specific file - the currently open one if no path is given, or a file from the currently loaded repository scan by path.",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}}}}},
    {"type": "function", "function": {
        "name": "analyze_repository",
        "description": "Scan a public GitHub repository (or the one currently loaded if no url is given) and summarize its risk.",
        "parameters": {"type": "object", "properties": {
            "url": {"type": "string"}, "max_files": {"type": "integer"},
        }}}},
    {"type": "function", "function": {
        "name": "list_repository_files",
        "description": "List files in the currently loaded repository scan with their per-file risk/security score and finding counts, sorted worst-first. Use this to answer 'which files have the most critical issues' or similar per-file ranking questions.",
        "parameters": {"type": "object", "properties": {
            "sort_by": {"type": "string", "enum": ["critical", "high", "medium", "low", "total", "security_score"],
                        "description": "What to rank files by (default: critical count)."},
            "limit": {"type": "integer"},
        }}}},
    {"type": "function", "function": {
        "name": "repository_fix_all",
        "description": "Apply every verified, deterministic fix across the currently loaded repository, exactly like the dashboard's 'Fix All (repo-wide)' button. Pass rule_id to scope it to ONE rule only (e.g. 'fix all the SQL injection issues' -> rule_id='CG-S104'); omit it to fix everything fixable across every file.",
        "parameters": {"type": "object", "properties": {
            "rule_id": {"type": "string", "description": "Restrict the fix to this one rule id, e.g. CG-S104 for SQL injection, CG-S101 for eval/exec, CG-B201 for bare except."},
        }}}},
    {"type": "function", "function": {
        "name": "run_code",
        "description": "Run the currently loaded code in the restricted runner and return stdout/stderr/exit status.",
        "parameters": {"type": "object", "properties": {
            "stdin": {"type": "string"}, "timeout": {"type": "number"},
        }}}},
    {"type": "function", "function": {
        "name": "open_in_editor",
        "description": "Jump the editor to a specific line (optionally a specific finding's rule_id) for the user to look at.",
        "parameters": {"type": "object", "properties": {
            "line": {"type": "integer"}, "rule_id": {"type": "string"},
        }, "required": ["line"]}}},
]


# Phase 14: which tools make sense in each of the assistant's two scoped
# contexts (agent.py's SYSTEM_PROMPT_ANALYZE / SYSTEM_PROMPT_REPOSITORY).
# "analyze_file" is in both - it already handles either the single open
# file (no path) or a path into the currently loaded repository scan.
_ANALYZE_SCOPE_TOOLS = {
    "list_findings", "explain_finding", "get_function_risk", "get_scores",
    "generate_fix", "apply_fix", "run_code", "open_in_editor", "analyze_file",
}
_REPOSITORY_SCOPE_TOOLS = {"analyze_repository", "analyze_file", "list_repository_files", "repository_fix_all"}

TOOL_SCHEMAS_BY_SCOPE = {
    "analyze": [s for s in TOOL_SCHEMAS if s["function"]["name"] in _ANALYZE_SCOPE_TOOLS],
    "repository": [s for s in TOOL_SCHEMAS if s["function"]["name"] in _REPOSITORY_SCOPE_TOOLS],
}


def execute_tool(name: str, args: dict, ctx: dict) -> dict:
    """Never raises - a malformed tool call (from a real LLM, or anywhere
    else) must never crash the request, only return a clear error the
    agent can relay or recover from."""
    fn = TOOL_FUNCS.get(name)
    if fn is None:
        return {"error": f"Unknown tool '{name}'."}
    try:
        return fn(args or {}, ctx)
    except Exception as e:
        return {"error": f"Tool '{name}' failed: {e}"}
