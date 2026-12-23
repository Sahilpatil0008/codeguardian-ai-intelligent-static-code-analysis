"""
CodeGuardian AI - HTTP API.

Analysis (v1, backward compatible):
  GET  /api/health            - service + model status
  POST /api/analyze           - analyze one file/snippet (auto language detect)
  POST /api/analyze/file      - analyze an uploaded file (multipart)
  POST /api/analyze/github    - scan a public GitHub repository
  GET  /api/languages         - supported language packs
  GET  /api/samples           - demo code samples for the dashboard
  GET  /api/model/info        - training metrics + feature importance + comparison

Platform (v2):
  POST /api/fix/generate      - deterministic minimal patch + verification (before/after)
  POST /api/fix/verify        - re-run verification for a finding
  GET  /api/fix/coverage      - which rule IDs have a real automatic fix (Fix Center)
  POST /api/chat              - CodeGuardian Assistant (intent router + action agents)
  POST /api/code/run          - isolated execution of Python snippets
  POST /api/autocomplete      - L1 local completion engine
  GET  /api/history           - scan history (SQLite)
  GET  /api/repository/{id}   - stored repository scan (explorer data)
  GET  /api/repository/{id}/file?path=... - redacted file content for the viewer
  POST /api/export/sarif      - SARIF 2.1.0 export of a report
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .. import storage
from ..analysis.pipeline import analyze_code
from ..analysis.large_file import analyze_large_file_chunked
from ..analysis.verify_fix import generate_and_verify, report_language
from ..analysis.patch_model import DeterministicProposer, extract_local_context, find_overlapping
from ..core.languages import PACKS
from ..core import monitoring
from ..core.middleware import run_code_enabled
from ..ml.predictor import Predictor
from ..samples import SAMPLES
from .chat import respond as chat_respond
from .complete import complete as autocomplete
from .github_scan import (GithubError, aggregate_file_entries, cancel_scan, normalize_url,
                          retry_failed_files_stream, scan_repository, scan_repository_stream)
from .runner import compilers_available, parse_traceback, run_code as run_code_dispatch

router = APIRouter(prefix="/api")

_predictor = Predictor()


MAX_ANALYZE_LINES = 25_000   # beyond this: partial analysis (explicitly reported)


def _cut_at_module_boundary(code: str, max_lines: int) -> str:
    """Truncate a large file at a TOP-LEVEL statement boundary so the analyzed
    slice never splits a function/class mid-body (spec Part 3)."""
    lines = code.split("\n")
    if len(lines) <= max_lines:
        return code
    cut = max_lines
    # walk back to a module-level line (no indentation, not inside a bracket body)
    while cut > max_lines * 0.6:
        l = lines[cut - 1]
        if l.strip() == "" or (not l[0].isspace() and not l.strip().startswith(("#", ")", "]", "}", "else", "elif", "except", "finally"))):
            return "\n".join(lines[:cut])
        cut -= 1
    return "\n".join(lines[:max_lines])

class AnalyzeRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=10_000_000)   # ~100k+ lines of source
    filename: str = Field(default="snippet.py")
    language: str | None = Field(default=None)


class GithubRequest(BaseModel):
    url: str
    max_files: int = Field(default=100_000, ge=1, le=1_000_000)   # v17: no cutoff
    resume_after: str | None = Field(default=None)                  # queue resume token
    include_tests: bool = Field(default=True)
    max_file_size_kb: int | None = Field(default=None, ge=1, le=10_000)


class CancelRequest(BaseModel):
    scan_id: str


class RetryFailedRequest(BaseModel):
    scan_id: str | None = Field(default=None)   # enables cancelling a running retry


class UrlRequest(BaseModel):
    url: str


class FixRequest(BaseModel):
    code: str = Field(..., max_length=10_000_000)   # large-file repair (spec P1)
    filename: str = Field(default="snippet.py")
    rule_id: str
    line: int
    language: str | None = Field(default=None)


class FixAllRequest(BaseModel):
    code: str = Field(..., max_length=10_000_000)
    filename: str = Field(default="snippet.py")
    language: str | None = Field(default=None)
    max_fixes: int = Field(default=10, ge=1, le=25)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2_000)
    context: dict | None = Field(default=None)


class RunRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=500_000)
    timeout: float = Field(default=5.0, le=15.0)
    stdin: str | None = Field(default=None, max_length=64_000)
    language: str = Field(default="python")


class AutocompleteRequest(BaseModel):
    code: str = Field(..., max_length=200_000)
    cursor: int | None = Field(default=None)


class SarifRequest(BaseModel):
    report: dict


@router.get("/health")
def health():
    return {
        "status": "ok",
        "service": "codeguardian-ai",
        "version": "2.0",
        "model_loaded": _predictor.available,
    }


@router.get("/health/ready")
def health_ready():
    """Readiness probe: actually attempts to load (or confirm already-loaded)
    every registered model, rather than just reporting the load that
    happened at process startup - catches a model file that went missing
    or got corrupted on disk after boot, not just before it. Never a hard
    500: a language whose model fails to load is reported as such, with
    the heuristic fallback it'll actually serve, since a readiness probe
    failing the whole process over an optional model is worse than serving
    degraded-but-honest predictions."""
    from ..ml.predictor import Predictor
    probe = Predictor()
    checks = {
        "python": {"loaded": probe.available, "version": probe.python_version,
                  "fallback": None if probe.available else "heuristic"},
        "c": {"loaded": probe.c_available, "version": probe.c_version,
             "fallback": None if probe.c_available else "heuristic"},
        "javascript": {"loaded": probe.js_available, "version": probe.js_version,
                       "fallback": None if probe.js_available else "heuristic"},
    }
    return {
        "status": "ready",
        "models": checks,
        "monitoring": monitoring.summarize(),
        "run_code_enabled": run_code_enabled(),
    }


@router.post("/analyze")
def analyze(req: AnalyzeRequest):
    try:
        full_code = req.code
        total_lines = full_code.count("\n") + 1
        if total_lines > MAX_ANALYZE_LINES:
            # v17: COMPLETE chunked analysis — no line is skipped (spec §6-8)
            report = analyze_large_file_chunked(full_code, req.filename, _predictor, req.language)
        else:
            report = analyze_code(full_code, req.filename, _predictor, req.language)
        # cap the payload: counts stay exact, list keeps the top-priority slice
        MAX_FINDINGS = 400
        if len(report["findings"]) > MAX_FINDINGS:
            report["findings_truncated"] = True
            report["findings_total"] = len(report["findings"])
            report["findings"] = report["findings"][:MAX_FINDINGS]
        if len(report["hotspots"]) > 100:
            report["hotspots"] = report["hotspots"][:100]
        report["source_hash"] = __import__("hashlib").sha256(req.code.encode()).hexdigest()[:16]
        try:  # history is best-effort; never block analysis
            storage.record_scan(report, report["quality"]["score"],
                                report["risk"]["overall_score"], store_hash_of=req.code)
        except Exception:
            pass
        return report
    except Exception as e:  # pragma: no cover
        raise HTTPException(status_code=500, detail=f"analysis failed: {e}")


@router.post("/analyze/file")
async def analyze_file(file: UploadFile):
    try:
        raw = await file.read()
        code = raw.decode("utf-8", errors="replace")
        if len(code) > 200_000:
            raise HTTPException(status_code=413, detail="file too large (200 KB limit)")
        report = analyze_code(code, file.filename or "upload.py", _predictor)
        storage.record_scan(report, report["quality"]["score"],
                            report["risk"]["overall_score"], store_hash_of=code)
        return report
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"analysis failed: {e}")


def _github_error_response(e: GithubError):
    from fastapi.responses import JSONResponse
    status = {"INVALID_URL": 400, "BLOCKED_HOST": 400, "NOT_FOUND": 404, "AUTH_REQUIRED": 401,
              "AUTH_FAILED": 401, "RATE_LIMIT": 429, "CLONE_TIMEOUT": 504,
              "TOO_LARGE": 413, "NETWORK": 502, "NO_SOURCE": 422, "CANCELLED": 400}.get(e.error_type, 502)
    return JSONResponse(status_code=status, content=e.payload())


@router.post("/analyze/github")
def analyze_github(req: GithubRequest):
    try:
        return scan_repository(req.url, req.max_files, _predictor, req.resume_after)
    except GithubError as e:
        return _github_error_response(e)


@router.post("/repository/validate")
def repository_validate(req: UrlRequest):
    try:
        norm = normalize_url(req.url)
        return {"success": True, **norm,
                "url": f"https://github.com/{norm['owner']}/{norm['repo']}"}
    except GithubError as e:
        return _github_error_response(e)


def _sse_stream(make_events):
    """Bridges a SYNC generator of event dicts (from github_scan.py) into an
    async Server-Sent-Events response without blocking the event loop.
    Shared by /repository/scan and /repository/{id}/retry-failed so both
    get identical progress-streaming/error-framing behaviour for free."""
    import asyncio
    import threading
    from fastapi.responses import StreamingResponse

    async def event_stream():
        queue: list = []

        def collect(evt):
            queue.append(evt)

        def run_sync():
            try:
                for ev in make_events():
                    collect(ev)
            except GithubError as e:
                collect({"stage": "error", **e.payload()})

        done = threading.Event()

        def worker():
            run_sync()
            done.set()

        threading.Thread(target=worker, daemon=True).start()
        emitted = 0
        while not (done.is_set() and emitted >= len(queue)):
            while emitted < len(queue):
                evt = queue[emitted]
                emitted += 1
                yield f"data: {json.dumps(evt)}\n\n"
                if evt["stage"] in ("done", "error"):
                    return
            await asyncio.sleep(0.05)

    return StreamingResponse(event_stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/repository/scan")
async def repository_scan(req: GithubRequest):
    """Server-Sent-Events scan with real progress stages (stage, file i/N,
    elapsed, cache hits) as the bounded thread pool completes each file."""
    return _sse_stream(lambda: scan_repository_stream(
        req.url, req.max_files, _predictor, req.resume_after,
        include_tests=req.include_tests, max_file_size_kb=req.max_file_size_kb))


@router.post("/repository/cancel")
def repository_cancel(req: CancelRequest):
    """Best-effort cooperative cancel for an in-progress /repository/scan -
    the running scan's analyze loop checks this between file-chunks and
    stops as a resumable partial scan (same path as a time-budget or
    file-cap stop)."""
    cancel_scan(req.scan_id)
    return {"success": True}


@router.post("/repository/{repo_id}/retry-failed")
async def repository_retry_failed(repo_id: int, req: RetryFailedRequest):
    """Server-Sent-Events retry of every ERROR-status file in a stored
    repository scan, reusing already-captured content (no re-download).
    Updates the stored scan in place so a page reload keeps the retry
    result."""
    return _sse_stream(lambda: retry_failed_files_stream(repo_id, _predictor, scan_id=req.scan_id))


# ------------------------------------------------------------- fix workflow

def _repair_scope(code: str, filename: str, language: str | None):
    """Large-file repair (spec P1 §1): repairs are generated from LOCAL context
    and verified against the same boundary-safe analysis slice that produced
    the findings - never the whole 100k-line file per click. The PATCH itself
    is still applied to the complete source (line numbers are slice-consistent
    because the slice is a prefix of the file)."""
    if code.count("\n") + 1 <= MAX_ANALYZE_LINES:
        return code, None
    sliced = _cut_at_module_boundary(code, MAX_ANALYZE_LINES)
    meta = {"scope": "analyzed-slice",
            "slice_lines": sliced.count("\n") + 1,
            "total_lines": code.count("\n") + 1,
            "note": "verification ran on the analyzed slice; the patch applies to the full source"}
    return sliced, meta


def _find_target(report, rule_id: str, line: int):
    for f in report["findings"]:
        if f["rule_id"] == rule_id and abs(f["line"] - line) <= 2:
            return f
    return None


@router.post("/fix/generate")
def fix_generate(req: FixRequest):
    scope_code, scope_meta = _repair_scope(req.code, req.filename, req.language)
    report = analyze_code(scope_code, req.filename, _predictor, req.language)
    target = _find_target(report, req.rule_id, req.line)
    if target is None:
        raise HTTPException(status_code=404, detail="finding not found at that location")
    # patch generation uses the finding + LOCAL lines; verification on the slice;
    # the returned fixed_code is the FULL source with the patch applied
    result = generate_and_verify(req.code, req.filename, target, req.language,
                                 scope_code=scope_code, scope_report=report)
    if scope_meta:
        result.structured["verification_scope"] = scope_meta
    try:  # fix history (best-effort)
        storage.record_fix(req.rule_id, result.decision, result.before, result.after)
    except Exception:
        pass
    return {
        "success": True,                      # stable contract envelope
        "decision": result.decision,          # compat: VERIFIED/REJECTED
        "status": result.status,              # v6: 4-state
        "confidence": result.confidence,
        "reasons": result.reasons,
        "warnings": result.warnings,
        "before": result.before,
        "after": result.after,
        "changed_lines": result.changed_lines,
        "description": result.description or None,
        "patch_edits": [],   # deprecated internal multi-edit format - see "patch_hunk" below
        "patch_hunk": result.patch_hunk.to_dict() if result.patch_hunk else None,
        "fixed_code": result.fixed_code,
        "verification": result.structured,    # spec §8 structured JSON
    }


@router.post("/fix/verify")
def fix_verify(req: FixRequest):
    scope_code, scope_meta = _repair_scope(req.code, req.filename, req.language)
    report = analyze_code(scope_code, req.filename, _predictor, req.language)
    target = _find_target(report, req.rule_id, req.line)
    if target is None:
        raise HTTPException(status_code=404, detail="finding not found")
    result = generate_and_verify(req.code, req.filename, target, req.language,
                                 scope_code=scope_code, scope_report=report)
    if scope_meta:
        result.structured["verification_scope"] = scope_meta
    return {"decision": result.decision, "reasons": result.reasons,
            "before": result.before, "after": result.after}


def _fix_all_for_code(code: str, filename: str, language: str | None, max_fixes: int,
                      time_budget: float = 150.0, rule_filter: set[str] | None = None) -> dict:
    """Auto-fix every finding that passes verification, for ONE file's code.

    rule_filter (Phase 14): when given, only findings whose rule_id is in
    this set are even considered candidates - everything else is left
    untouched, as if it were never a finding at all. Lets the Repository
    Assistant honor a request like "fix all the SQL injection issues" (rule
    CG-S104) without touching anything else in the same file/repo. None
    (the default) preserves the exact original "fix everything fixable"
    behavior the UI's own Fix All button already relies on.

    This is the exact Phase 4 per-file engine, factored out so the
    repo-wide Auto-Fix All (Phase 10 item 4) calls the SAME logic once per
    file instead of reimplementing it - no new fix logic, just a new
    orchestration layer around this.

    Iterates findings in priority order; each VERIFIED / VERIFIED_WITH_WARNINGS
    patch is applied cumulatively to the working copy; NEEDS_REVIEW / REJECTED
    are skipped and reported with reasons. Never force-applies anything.

    Re-analyzes the working copy FRESH before every single fix attempt
    (never reuses line numbers or a scope_code snapshot from an earlier
    iteration) - a patch can insert/remove lines, which shifts every finding
    below it; a stale `todo` list computed once upfront would hand later
    fixes the WRONG line number in the already-patched code, and a stale
    scope_code baseline would verify a later patch against content that no
    longer matches `current` at all. Files are re-parsed every iteration
    instead, which is correct by construction and cheap at UI sample sizes.
    """
    import logging
    import time as _time
    log = logging.getLogger("codeguardian")
    current = code
    t_start = _time.monotonic()
    TIME_BUDGET = time_budget
    first_scope_code, first_scope_meta = _repair_scope(code, filename, language)
    report = analyze_code(first_scope_code, filename, _predictor, language)

    # Upfront, informational overlap detection (spec: "group, generate
    # independent patches, detect overlaps ... list the rest for manual
    # review"). This does NOT change which findings the loop below attempts
    # or in what order - that loop already re-analyzes fresh before every
    # single fix, which is the stronger, already-tested correctness
    # guarantee. This pass only tells the caller WHICH findings' patches
    # would, by original line range, collide with another finding's patch -
    # real information the fresh-every-time loop doesn't surface on its own.
    proposer = DeterministicProposer()
    candidate_hunks = {}
    for f in report["findings"]:
        if f["type"] not in ("security", "correctness", "bug"):
            continue
        if rule_filter is not None and f["rule_id"] not in rule_filter:
            continue
        try:
            ctx = extract_local_context(first_scope_code, f["line"], language or report_language(filename))
            hunk = proposer.propose(first_scope_code, filename, language or report_language(filename), f, ctx)
        except Exception:
            hunk = None
        if hunk is not None:
            candidate_hunks[(f["rule_id"], f["line"])] = hunk
    _independent, _conflicting = find_overlapping(list(candidate_hunks.values()))
    conflicting_finding_ids = {h.findingId for h in _conflicting}
    overlap_groups = [
        {"findingId": h.findingId, "lines": [h.startLine, h.endLine]} for h in _conflicting
    ]

    results = []
    fixed = skipped = 0
    # Two independent dedup keys, from a FRESH re-analysis each iteration -
    # always accurate since recomputed from `current`, never a stale earlier
    # snapshot. Neither key alone is sufficient:
    #   - by LINE: a sibling fix landing on the SAME line (e.g. CG-B205
    #     adding a timeout= argument to the same requests.get() call CG-S110
    #     flags) changes that line's text but not its line number - keying
    #     on line catches this and correctly skips re-attempting an already-
    #     skipped, still-unresolved finding there.
    #   - by DISTANCE FROM END OF FILE: a fix ANYWHERE ABOVE a still-
    #     unfixable finding shifts every line below it by a constant delta,
    #     so line-only keying treated the shifted finding as brand new and
    #     re-attempted (and re-skipped) it every single iteration -
    #     observed live on a real 34-finding file: each of its 8 genuinely
    #     fixable bare-except findings sat below several NEEDS_REVIEW
    #     findings that kept "reappearing" at new line numbers after every
    #     real fix, so only ~2 of the 8 real fixes landed per Fix-All click
    #     before the budget was consumed re-deciding things already known
    #     to be unfixable - it took 3 manual re-runs to reach all 8.
    #     (total_lines - line) is invariant under any shift caused by a fix
    #     strictly above this finding (both the finding's line number and
    #     the file's total line count move by the same delta), so this
    #     recognizes "I already tried this exact still-unresolved finding"
    #     regardless of where it now sits - freeing the budget for
    #     genuinely new candidates in a single pass. Snippet TEXT was tried
    #     first and rejected: two genuinely different findings can have
    #     byte-identical snippets (e.g. the same `except Exception: pass`
    #     boilerplate in two different functions), which collapsed them
    #     into one and silently dropped a real, independently-fixable
    #     second instance - a regression caught by an existing test.
    #     Distance-from-end has no such collision risk: it encodes POSITION,
    #     not TEXT, and two genuinely different findings essentially never
    #     share the same original line AND the same distance from EOF.
    # A finding only needs to match EITHER key to count as already-tried.
    attempted_lines: set[tuple[str, int]] = set()
    attempted_offsets: set[tuple[str, int]] = set()

    while len(results) < max_fixes:
        if _time.monotonic() - t_start > TIME_BUDGET:
            results.append({"rule_id": None, "line": None, "title": "(batch time budget)",
                            "status": "SKIPPED", "reasons": ["Batch time budget reached - remaining findings not attempted"]})
            break

        scope_code, scope_meta = _repair_scope(current, filename, language)
        fresh = analyze_code(scope_code, filename, _predictor, language)
        total_lines = len(scope_code.splitlines())
        candidates = [f for f in fresh["findings"]
                     if f["type"] in ("security", "correctness", "bug")
                     and (f["rule_id"], f["line"]) not in attempted_lines
                     and (f["rule_id"], total_lines - f["line"]) not in attempted_offsets
                     and (rule_filter is None or f["rule_id"] in rule_filter)]
        if not candidates:
            break
        f = candidates[0]
        attempted_lines.add((f["rule_id"], f["line"]))
        attempted_offsets.add((f["rule_id"], total_lines - f["line"]))

        try:
            res = generate_and_verify(current, filename, f, language,
                                       scope_code=scope_code, scope_report=fresh)
        except Exception as e:  # never crash the batch
            results.append({"rule_id": f["rule_id"], "line": f["line"], "title": f["title"],
                            "status": "ERROR", "reasons": [f"Repair error: {e}"]})
            skipped += 1
            continue
        entry = {"rule_id": f["rule_id"], "line": f["line"], "title": f["title"],
                 "status": res.status, "confidence": res.confidence,
                 "reasons": res.reasons[:2]}
        if f"{f['rule_id']}:{f['line']}" in conflicting_finding_ids:
            entry["overlaps_with_another_fix"] = True
        if res.status in ("VERIFIED", "VERIFIED_WITH_WARNINGS") and res.fixed_code:
            current = res.fixed_code          # chain the verified patch
            fixed += 1
            entry["security_after"] = res.after.get("security")
            log.info("[FIX-ALL] %s L%s -> %s", f["rule_id"], f["line"], res.status)
        else:
            skipped += 1
        results.append(entry)

    final_scope = _cut_at_module_boundary(current, MAX_ANALYZE_LINES) if first_scope_meta else current
    final_report = analyze_code(final_scope, filename, _predictor, language) if fixed else report
    return {
        "success": True,
        "fixed": fixed,
        "skipped": skipped,
        "results": results,
        "overlap_groups": overlap_groups,   # findings whose patch spans collided with another's (by original line range)
        "fixed_code": current if fixed else None,
        "before": {"security": report["summary"]["security_score"],
                   "bug_probability": report["summary"]["bug_probability"],
                   "findings": report["summary"]["counts"]["total"]},
        "after": {"security": final_report["summary"]["security_score"],
                  "bug_probability": final_report["summary"]["bug_probability"],
                  "findings": final_report["summary"]["counts"]["total"]},
    }


@router.post("/fix/all")
def fix_all(req: FixAllRequest):
    return _fix_all_for_code(req.code, req.filename, req.language, req.max_fixes)


_REPO_FIX_ALL_SUPPORTED_LANGUAGES = {"python", "javascript", "c", "cpp"}
_REPO_FIX_ALL_MAX_FILES = 200          # files worth even attempting, in priority order
_REPO_FIX_ALL_TIME_BUDGET_PER_FILE = 20.0   # seconds; generous enough for real fixes, bounded so one huge file can't stall the whole repo pass


def _repository_fix_all_core(repo_id: int, max_fixes_per_file: int = 25,
                              rule_filter: set[str] | None = None) -> dict:
    """Repo-wide Auto-Fix All (Phase 10 item 4): applies every non-overlapping
    verified fix across every analyzed file in a stored repo scan, re-
    analyzing each touched file and recalculating the repo dashboard's
    totals from the REAL post-fix state - never estimated from pre-fix
    counts.

    max_fixes_per_file bounds total ATTEMPTS (fixed + skipped), not just
    successful fixes - see _fix_all_for_code's `while len(results) <
    max_fixes` loop. A file whose first N candidates (by severity/line
    order) all turn out to have no deterministic repair (NEEDS_REVIEW) or
    get rejected can exhaust a low budget before the loop ever reaches a
    candidate further down the list that WOULD verify cleanly - observed
    live on a real repo: a 34-finding file had 8 genuinely fixable bare-
    except findings, but they sorted after 10+ SQL-concat/undefined-
    variable findings with no fixer, so the old default of 10 found zero
    fixes even though real ones existed. 25 (now the default, same as the
    existing per-file hard cap) clears that specific case; the per-file
    time budget below is the actual runaway-cost safety valve, not this
    count.

    rule_filter (Phase 14): threaded straight through to _fix_all_for_code -
    see its own docstring. Used by the Repository Assistant's repository_fix_all
    tool to scope a fix-all run to one rule (e.g. "fix all the SQL injection
    issues") instead of every fixable finding in the repo.

    Reuses `_fix_all_for_code` (the exact Phase 4 per-file engine fix/all
    already uses) once per file - no new fix logic, only this
    orchestration layer. Each file is re-analyzed FRESH from its own full
    stored content before fixing (same as the per-file path), so this
    cannot hit item 1's indexing bug even at repo scale: there is no
    shared/stale index here at all, since every file's fix pass is keyed
    by that file's own path and starts from that file's own fresh
    analysis, independently of every other file.

    Factored out of the HTTP endpoint (a thin wrapper below) so the
    Assistant's tool can call the exact same logic directly, as a plain
    function with plain argument values - never through FastAPI's Query()
    sentinel defaults, which only resolve to real values via dependency
    injection, not a direct Python call.

    Output includes a downloadable zip of unified-diff .diff files (one
    per file that was actually changed), with the same "never written
    back to GitHub" disclaimer the per-file fix UI already uses - these
    are local, in-memory patches against the stored scan's (redacted,
    capped) content, nothing is pushed anywhere.
    """
    import base64
    import difflib
    import io
    import zipfile

    data = storage.get_repository(repo_id)
    if data is None:
        raise HTTPException(status_code=404, detail="repository scan not found")
    scan = data["scan"]
    stored_files = data["files"]              # path -> content (redacted, capped)
    existing_entries = {f["file"]: f for f in (scan.get("files") or [])}

    # Prioritize files that actually have findings, worst first - if the
    # repo is too large to fully process in one request, the files most
    # worth fixing are attempted first rather than in arbitrary order.
    candidate_paths = [
        p for p, entry in existing_entries.items()
        if entry.get("language") in _REPO_FIX_ALL_SUPPORTED_LANGUAGES
        and (entry.get("counts") or {}).get("total", 0) > 0
        and p in stored_files
    ]
    candidate_paths.sort(key=lambda p: -(existing_entries[p]["counts"]["total"]))
    candidate_paths = candidate_paths[:_REPO_FIX_ALL_MAX_FILES]

    per_file_results = []
    updated_entries = dict(existing_entries)
    fixed_contents: dict[str, str] = {}
    zip_buf = io.BytesIO()
    touched_count = 0
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in candidate_paths:
            original = stored_files[path]
            language = existing_entries[path]["language"]
            try:
                result = _fix_all_for_code(original, path, language, max_fixes_per_file,
                                           time_budget=_REPO_FIX_ALL_TIME_BUDGET_PER_FILE,
                                           rule_filter=rule_filter)
            except Exception as e:
                per_file_results.append({"file": path, "fixed": 0, "skipped": 0,
                                         "before_findings": existing_entries[path]["counts"]["total"],
                                         "after_findings": existing_entries[path]["counts"]["total"],
                                         "error": str(e)})
                continue

            # Phase 13: for a file Fix All does NOT touch, use the STORED
            # scan's own baseline count, not a fresh re-scan - a stored
            # baseline can legitimately disagree with a live re-scan of the
            # same content (e.g. secret redaction changes a line's content
            # after the original scan ran), and reporting that mismatched
            # number here made the modal claim a drop the dashboard's real
            # total never showed for a file nothing was even attempted on.
            before_findings = existing_entries[path]["counts"]["total"]
            fixed_code = result.get("fixed_code")
            if result["fixed"] and fixed_code and fixed_code != original:
                touched_count += 1
                # Phase 13b: for a file Fix All DOES touch, "before" must be
                # a FRESH re-analysis of the ORIGINAL (pre-fix) content, not
                # the stored baseline - comparing a stale baseline against a
                # fresh post-fix count produced a real, observed self-
                # contradiction: "Fixed: 1, Before: 3, After: 3" (identical),
                # because the specific finding a fix resolved (CG-S103 in
                # one real repo) happened to be exactly the one the stored
                # baseline was already missing, so the buggy baseline (3)
                # coincidentally equalled the CORRECT post-fix count (3) -
                # masking a real drop from the TRUE pre-fix count (4). Both
                # sides of this comparison must come from calling the same
                # analyze_code() on directly comparable input (original vs
                # patched), never one historical number against one fresh
                # one, so a genuine fix always shows a genuine, honest delta.
                before_report = analyze_code(original, path, _predictor, language)
                before_findings = before_report["summary"]["counts"]["total"]
                # Re-analyze the FULL file fresh (not the verification-scope
                # slice) so the new stored entry's counts/hotspots are the
                # real post-fix state, same shape as a normal scan's entry.
                fresh_report = analyze_code(fixed_code, path, _predictor, language)
                c = fresh_report["summary"]["counts"]
                updated_entries[path] = {
                    "file": path, "language": fresh_report["language"],
                    "risk_level": fresh_report["summary"]["risk_level"],
                    "security_score": fresh_report["summary"]["security_score"],
                    "bug_probability": fresh_report["summary"]["bug_probability"],
                    "grade": fresh_report["summary"]["grade"],
                    "quality": fresh_report["quality"]["score"],
                    "counts": c,
                    "findings": fresh_report["findings"][:20],
                    "hotspots": fresh_report["hotspots"][:5],
                    "cached": False,
                }
                after_findings = c["total"]
                fixed_contents[path] = fixed_code
                diff_text = "".join(difflib.unified_diff(
                    original.splitlines(keepends=True), fixed_code.splitlines(keepends=True),
                    fromfile=f"a/{path}", tofile=f"b/{path}"))
                zf.writestr(f"{path}.diff", diff_text)
            else:
                after_findings = before_findings

            per_file_results.append({
                "file": path, "fixed": result["fixed"], "skipped": result["skipped"],
                "before_findings": before_findings, "after_findings": after_findings,
            })

    files_list = list(updated_entries.values())
    aggregates = aggregate_file_entries(files_list)
    scan = {
        **scan,
        "files": sorted(files_list, key=lambda f: (-f["counts"]["total"], f["file"])),
        "files_scanned": aggregates["files_scanned"],
        "languages": aggregates["languages"],
        "avg_bug_probability": aggregates["avg_bug_probability"],
        "avg_security_score": aggregates["avg_security_score"],
        "avg_quality_score": aggregates["avg_quality_score"],
        "findings": aggregates["findings"],
        "risk_level": aggregates["risk_level"],
    }
    storage.update_repository_summary(repo_id, scan)
    if fixed_contents:
        # The disclaimer below promises "only this stored scan's content
        # changes" - that was never actually true until this call existed:
        # only the summary/counts were persisted, so the real file content
        # stayed at its pre-fix text forever. Confirmed live as a real bug,
        # not a hypothetical: running Fix All twice in a row reported the
        # identical "N fixes applied" both times, because the second run
        # was still patching the SAME original, never-actually-saved text.
        storage.update_repository_files(repo_id, fixed_contents)

    total_fixed = sum(r["fixed"] for r in per_file_results)
    total_before = sum(r["before_findings"] for r in per_file_results)
    total_after = sum(r["after_findings"] for r in per_file_results)
    bundle_b64 = base64.b64encode(zip_buf.getvalue()).decode("ascii") if touched_count else None

    return {
        "success": True,
        "repo_id": repo_id,
        "files_considered": len(candidate_paths),
        "files_changed": touched_count,
        "total_fixed": total_fixed,
        "total_findings_before": total_before,
        "total_findings_after": total_after,
        "per_file": per_file_results,
        "repository_totals": {
            "findings": aggregates["findings"],
            "avg_security_score": aggregates["avg_security_score"],
            "avg_bug_probability": aggregates["avg_bug_probability"],
            "avg_quality_score": aggregates["avg_quality_score"],
            "risk_level": aggregates["risk_level"],
        },
        "bundle_b64": bundle_b64,
        "bundle_filename": f"codeguardian-fixes-repo-{repo_id}.zip" if bundle_b64 else None,
        "disclaimer": "Never written back to any real repository — only this stored scan's content changes.",
    }


@router.post("/repository/{repo_id}/fix-all")
def repository_fix_all(repo_id: int, max_fixes_per_file: int = Query(default=25, ge=1, le=50)):
    return _repository_fix_all_core(repo_id, max_fixes_per_file)


# ------------------------------------------------------------- assistant

@router.post("/chat")
def chat(req: ChatRequest):
    try:
        return chat_respond(req.message, req.context)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"assistant failed: {e}")


# ------------------------------------------------------------- runner

@router.post("/code/run")
def code_run(req: RunRequest):
    if not run_code_enabled():
        return JSONResponse(status_code=403, content={
            "ok": False, "status": "disabled",
            "detail": "Code execution is disabled in this deployment (CG_ENABLE_RUN_CODE=false). "
                     "See docs/SECURITY.md for why, and how to enable it safely.",
        })
    language = req.language if req.language in ("python", "c", "cpp") else "python"
    if language in ("c", "cpp") and not compilers_available().get(language):
        compiler = "gcc" if language == "c" else "g++"
        return JSONResponse(status_code=503, content={
            "ok": False, "status": "sandbox_error",
            "detail": f"{compiler} is not installed on this server - {language.upper()} execution "
                     f"is unavailable here. Install Xcode Command Line Tools (macOS: "
                     f"xcode-select --install) or gcc/g++ via your package manager.",
        })
    result = run_code_dispatch(req.code, language, req.timeout, req.stdin)
    if result.get("stderr") and language == "python":
        result["error"] = parse_traceback(result["stderr"])
    return result


# ------------------------------------------------------------- autocomplete

@router.post("/autocomplete")
def autocomplete_endpoint(req: AutocompleteRequest):
    return autocomplete(req.code, req.cursor)


# ------------------------------------------------------------- history / repos

@router.get("/history")
def get_history(limit: int = Query(default=50, ge=1, le=200)):
    return {"history": storage.history(limit)}


@router.get("/repository/history")
def get_repository_history(url: str, limit: int = Query(default=20, ge=1, le=50)):
    """Past scans of this exact repo URL, newest first - powers the 'compare
    against a previous scan' picker. Must be registered before
    /repository/{repo_id} or FastAPI tries to parse "history" as an int."""
    return {"history": storage.repository_history(url, limit)}


@router.get("/repository/{repo_id}")
def get_repo(repo_id: int):
    data = storage.get_repository(repo_id)
    if data is None:
        raise HTTPException(status_code=404, detail="repository scan not found")
    return data


@router.get("/repository/{repo_id}/file")
def get_repo_file(repo_id: int, path: str = Query(...)):
    data = storage.get_repository(repo_id)
    if data is None:
        raise HTTPException(status_code=404, detail="repository scan not found")
    content = data["files"].get(path)
    if content is None:
        raise HTTPException(status_code=404, detail="file not stored (capped or unsupported)")
    scan = data.get("scan", {})
    truncated = path in (scan.get("_viewer_truncated") or [])
    return {"path": path, "content": content, "repository": data["repo"],
            "truncated": truncated,
            "notice": ("File content is partially available — it exceeds the 200 KB retrieval limit."
                       if truncated else None)}


# ------------------------------------------------------------- exports

@router.post("/export/sarif")
def export_sarif(req: SarifRequest):
    report = req.report
    sev_map = {"critical": "error", "high": "error", "medium": "warning", "low": "note"}
    results = []
    for f in report.get("findings", []):
        results.append({
            "ruleId": f["rule_id"],
            "level": sev_map.get(f["severity"], "note"),
            "message": {"text": f"{f['title']} — {f.get('fix_summary', '')} [{f.get('cwe', '')}]"},
            "locations": [{
                "physicalLocation": {
                    "artifactLocation": {"uri": f.get("file") or report.get("filename", "snippet.py")},
                    "region": {"startLine": f["line"], "endLine": f.get("end_line", f["line"])},
                }
            }],
            "properties": {"security-severity": str(round(f.get("priority", 0) / 100, 3)),
                           "cwe": f.get("cwe"), "confidence": f.get("confidence")},
        })
    return JSONResponse({
        "$schema": "https://raw.githubusercontent.com/oasis-tcs/sarif-spec/master/Schemata/sarif-schema-2.1.0.json",
        "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {"name": "CodeGuardian AI", "version": "2.0",
                                 "informationUri": "https://github.com/codeguardian-ai"}},
            "results": results,
        }],
    })


@router.get("/rules")
def rules():
    """Every registered rule, read live from the rule files via `ast` - never
    a hand-maintained count (the project's own docs previously disagreed
    with each other and with the real number)."""
    from ..analysis.rule_inventory import collect_rules
    return {"rules": collect_rules()}


@router.get("/fix/coverage")
def fix_coverage():
    """Which rule IDs have a real deterministic fix generator - read live
    from the same registries scripts/fix_coverage.py generates
    docs/FIX_COVERAGE.md from (app/analysis/repair.py's PY_FIXES/JS_FIXES/
    C_FIXES), not a hand-copied list. Lets the UI (Fix Center) show "no fix
    available" honestly without calling the real generate-fix pipeline
    just to find that out for every finding in a large repo scan."""
    from ..analysis.repair import PY_FIXES, JS_FIXES, C_FIXES
    fixable = sorted(set(PY_FIXES) | set(JS_FIXES) | set(C_FIXES))
    return {"fixable_rule_ids": fixable}


@router.get("/languages")
def languages():
    def _ml_available(p) -> bool:
        if p.name == "python":
            return _predictor.available
        if p.name == "c":
            return _predictor.c_available
        return False

    compilers = compilers_available()
    run_available = {"python": True, "c": compilers["c"], "cpp": compilers["cpp"]}

    return {
        "languages": [
            {"name": p.name, "display": p.display,
             "extensions": sorted(p.extensions), "ml_enabled": p.ml_enabled,
             "ml_available": _ml_available(p),
             "run_available": run_available.get(p.name, False)}
            for p in PACKS.values()
        ]
    }


@router.get("/samples")
def samples():
    return {"samples": SAMPLES}


ML_SIGNAL_NOTE = "ML signal, not proof of a bug - a high score means structurally similar to past vulnerable/buggy code, not a guaranteed finding."
MODELS_DIR = Path(__file__).resolve().parent.parent / "models"


def _base_rate(dataset: dict) -> float | None:
    total = dataset.get("total")
    positives = dataset.get("vulnerable", dataset.get("buggy"))
    if not total:
        return None
    return round(positives / total, 4) if positives is not None else None


def _candidate_versions(lang: str) -> list[dict]:
    """Registered-but-not-active versions for this language (e.g. a newly
    trained model still pending review before registry.json's "active"
    pointer is deliberately flipped) - read straight from disk, never
    through Predictor's loaded/served model, so listing them here can
    never change what's actually served at inference time."""
    cfg = _predictor.registry.get(lang) or {}
    active = cfg.get("active")
    out = []
    for version in cfg.get("versions", []):
        if version == active:
            continue
        metrics_path = MODELS_DIR / lang / version / "metrics.json"
        if not metrics_path.exists():
            continue
        try:
            metrics = json.loads(metrics_path.read_text())
        except Exception:
            continue
        manifest_path = MODELS_DIR / lang / version / "data_manifest.json"
        manifest = {}
        if manifest_path.exists():
            try:
                manifest = json.loads(manifest_path.read_text())
            except Exception:
                manifest = {}
        out.append({
            "version": version,
            "status": "candidate - real CVEfixes data, weaker than current fallback, not promoted",
            "data_source": manifest.get("dataset_name") or metrics.get("dataset", {}).get("source"),
            "metrics": metrics,
            "feature_importance": metrics.get("feature_importance", []),
        })
    return out


@router.get("/model/info")
def model_info():
    comparison = None
    comp_path = MODELS_DIR / "python" / "v1_synthetic" / "comparison.json"
    if comp_path.exists():
        try:
            comparison = json.loads(comp_path.read_text())
        except Exception:
            comparison = None

    python_card = {
        "name": "XGBoost (gradient boosted trees) over Tree-sitter AST features",
        "version": _predictor.python_version,
        "available": _predictor.available,
        "data_source": "synthetic bug-injection data (see app/ml/dataset.py) - NOT real-world vulnerability data",
        "base_rate": _base_rate(_predictor.metrics.get("dataset", {})),
        "roc_auc": _predictor.metrics.get("test", {}).get("auc"),
        "pr_auc": None,   # not computed for this model - see Phase 7's honest-metrics note below
        "metrics": _predictor.metrics,
        "feature_importance": _predictor.importance,
        "comparison": comparison,
        "note": ML_SIGNAL_NOTE,
        "candidate_versions": _candidate_versions("python"),
    }
    c_card = {
        "name": (f"{_predictor.c_metrics.get('model', 'ML model')} over Tree-sitter AST features (calibrated)"
                if _predictor.c_available else
                "Heuristic structural scoring + Tree-sitter AST (no trained model loaded)"),
        "version": _predictor.c_version,
        "available": _predictor.c_available,
        "data_source": ("DiverseVul (real open-source C/C++ vulnerability fix commits)"
                        if _predictor.c_available else None),
        "base_rate": _base_rate(_predictor.c_metrics.get("dataset", {})),
        "roc_auc": _predictor.c_metrics.get("test", {}).get("roc_auc"),
        "pr_auc": _predictor.c_metrics.get("test", {}).get("pr_auc"),
        "metrics": _predictor.c_metrics,
        "feature_importance": _predictor.c_metrics.get("feature_importance", []),
        "comparison": None,
        "note": ML_SIGNAL_NOTE,
    }
    js_card = {
        "name": ("Heuristic structural scoring + Tree-sitter AST (no trained model yet - "
                "real-data training pending, see docs/ML.md Phase 7b)"
                if not _predictor.js_available else
                f"{_predictor.js_metrics.get('model', 'ML model')} over Tree-sitter AST features (calibrated)"),
        "version": _predictor.js_version,
        "available": True,
        "data_source": ("CVEfixes (real open-source JavaScript vulnerability fix commits)"
                        if _predictor.js_available else None),
        "base_rate": _base_rate(_predictor.js_metrics.get("dataset", {})),
        "roc_auc": _predictor.js_metrics.get("test", {}).get("roc_auc"),
        "pr_auc": _predictor.js_metrics.get("test", {}).get("pr_auc"),
        "metrics": _predictor.js_metrics,
        "feature_importance": _predictor.js_metrics.get("feature_importance", []),
        "comparison": None,
        "note": ML_SIGNAL_NOTE,
        "candidate_versions": _candidate_versions("javascript"),
    }
    heuristic_card = {
        "name": "Heuristic structural scoring + Tree-sitter AST (no trained model for this language)",
        "version": None,
        "available": True,
        "data_source": None,
        "base_rate": None,
        "roc_auc": None,
        "pr_auc": None,
        "metrics": {},
        "feature_importance": [],
        "comparison": None,
        "note": ML_SIGNAL_NOTE,
    }
    languages = {"python": python_card, "c": c_card, "javascript": js_card}
    for p in PACKS.values():
        if p.name not in languages:
            languages[p.name] = heuristic_card

    return {
        # top-level fields are the Python model (unchanged - back-compat for
        # existing callers that predate per-language models)
        **python_card,
        "languages": languages,
    }
