"""
CodeGuardian AI - Fix Verification Agent (v6: 4-state policy).

Policy (spec-compliant): metric changes are SIGNALS, not rejection reasons.

  VERIFIED                patch applies · parses · original finding gone ·
                          no new critical/high security finding
  VERIFIED_WITH_WARNINGS  as above, but non-critical regressions observed
                          (metric drift, new medium/low findings)
  NEEDS_REVIEW            original finding persists OR verification cannot
                          prove resolution (no fix generated)
  REJECTED                patch cannot apply, syntax broken, or a NEW
                          critical/high security finding is introduced

Never rejected merely because complexity/ML-probability/AST metrics changed.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .pipeline import analyze_code
from .repair import Patch
from .patch_model import DeterministicProposer, PatchHunk, apply_patch_hunk, extract_local_context
from ..core.quality import compute_quality
from ..core.risk import overall_risk

_DEFAULT_PROPOSER = DeterministicProposer()

SEV_RANK = {"critical": 4, "high": 3, "medium": 2, "low": 1}


@dataclass
class VerificationResult:
    status: str                       # VERIFIED | VERIFIED_WITH_WARNINGS | NEEDS_REVIEW | REJECTED
    reasons: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    before: dict = field(default_factory=dict)
    after: dict = field(default_factory=dict)
    changed_lines: int = 0
    fixed_code: str = ""
    patch: Patch | None = None
    patch_hunk: PatchHunk | None = None   # formal {file,startLine,endLine,originalText,replacementText,findingId,confidence}
    description: str = ""
    confidence: str = "HIGH"          # HIGH deterministic+verified | MEDIUM heuristic
    structured: dict = field(default_factory=dict)

    @property
    def decision(self):               # backward-compat for older callers
        return {"VERIFIED": "VERIFIED", "VERIFIED_WITH_WARNINGS": "VERIFIED",
                "NEEDS_REVIEW": "REJECTED", "REJECTED": "REJECTED"}[self.status]


def _pct(x) -> str:
    return f"{x:.0%}" if isinstance(x, (int, float)) else "N/A"


def _health(report: dict) -> dict:
    summary = report["summary"]
    if summary.get("security_score") is None:
        # file does not parse - no AST, so no quality/risk to compute
        return {
            "security": None, "bug_probability": None, "quality": None,
            "findings": summary["counts"]["total"], "risk_level": summary.get("risk_level", "CRITICAL"),
            "overall": None,
        }
    quality = compute_quality(report["metrics"], summary)
    risk = overall_risk(quality, summary)
    return {
        "security": summary["security_score"],
        "bug_probability": summary["bug_probability"],
        "quality": quality["score"],
        "findings": summary["counts"]["total"],
        "risk_level": summary["risk_level"],
        "overall": risk["overall_score"],
    }


def _key(f):
    return (f["rule_id"] if isinstance(f, dict) else f.rule_id,
            f["line"] if isinstance(f, dict) else f.line)


def generate_and_verify(code: str, filename: str, finding: dict, language: str | None = None,
                        scope_code: str | None = None, scope_report: dict | None = None,
                        proposer=None) -> VerificationResult:
    """Verify against `scope_code` (large files: the analyzed slice) while the
    patch itself is generated from and applied to the FULL source.

    `proposer` defaults to the deterministic rule engine (DeterministicProposer)
    but accepts any PatchProposer - this is the seam a future LLM-based
    proposer (or a test double) plugs into without changing anything else
    in this pipeline. Every hunk a proposer returns, however it was
    produced, goes through apply_patch_hunk()'s validation (line bounds +
    originalText match) before a single character of real code is touched -
    a malformed or hallucinated hunk is rejected here, never crashes and
    never gets marked verified.
    """
    lang = language or report_language(filename)
    verify_code = scope_code if scope_code is not None else code
    before_report = scope_report if scope_report is not None else analyze_code(verify_code, filename)
    before = _health(before_report)
    proposer = proposer or _DEFAULT_PROPOSER

    context = extract_local_context(code, finding.get("line", 1) if isinstance(finding, dict) else 1, lang)
    try:
        hunk = proposer.propose(code, filename, lang, finding, context)
    except Exception as e:
        result = VerificationResult(
            status="NEEDS_REVIEW", confidence="LOW", before=before, after=dict(before),
            reasons=[f"The patch proposer raised an error — manual review required ({e})."])
        result.structured = _payload(result, finding, before, before, 0, [])
        return result

    if hunk is None:
        result = VerificationResult(
            status="NEEDS_REVIEW", confidence="LOW", before=before, after=dict(before),
            reasons=["No deterministic repair available for this finding type — manual review required."])
        result.structured = _payload(result, finding, before, before, 0, [])
        return result

    if not isinstance(hunk, PatchHunk):
        # a malformed/non-conforming proposer (notably a future LLM-based
        # one) returned something that isn't even the right shape - treat
        # exactly like "no fix available", never crash on a missing attribute.
        result = VerificationResult(
            status="NEEDS_REVIEW", confidence="LOW", before=before, after=dict(before),
            reasons=["The patch proposer returned a malformed result (not a PatchHunk) — manual review required."])
        result.structured = _payload(result, finding, before, before, 0, [])
        return result

    fixed_code, apply_error = apply_patch_hunk(code, hunk)
    if fixed_code is None:
        result = VerificationResult(
            status="REJECTED", confidence="LOW", before=before, after=dict(before),
            patch_hunk=hunk, description=hunk.description,
            reasons=[f"Proposed patch could not be applied: {apply_error}"])
        result.structured = _payload(result, finding, before, before, 0, [])
        return result
    if fixed_code.strip() == code.strip():
        result = VerificationResult(
            status="NEEDS_REVIEW", confidence="LOW", before=before, after=dict(before),
            patch_hunk=hunk, description=hunk.description,
            reasons=["No code change was generated — the repair engine returned the original source."])
        result.structured = _payload(result, finding, before, before, 0, [])
        return result
    # verification runs on the patched SLICE (patch lines lie inside it for
    # slice findings); the returned fixed_code is the full patched source
    if verify_code is code:
        patched_scope = fixed_code
    else:
        patched_scope, scope_err = apply_patch_hunk(verify_code, hunk)
        if patched_scope is None:   # defensive: slice/full mismatch - fall back to the full patch
            patched_scope = fixed_code
    after_report = analyze_code(patched_scope, filename)
    after = _health(after_report)

    blockers: list[str] = []
    warnings: list[str] = []
    syntax_valid = after_report["parse_ok"]

    # 1. syntax must remain valid  → REJECTED
    if not syntax_valid:
        blockers.append(f"Patch introduced a syntax error at line(s) {after_report['syntax_error_lines']}.")

    # 2. original finding must disappear  → REJECTED
    before_same = sum(1 for f in before_report["findings"] if f["rule_id"] == finding["rule_id"])
    after_same = sum(1 for f in after_report["findings"] if f["rule_id"] == finding["rule_id"])
    resolved = after_same < before_same
    if not resolved:
        blockers.append("Original finding still detected after the patch.")

    # 3. NEW findings (line-shifted duplicates are not new)
    before_keys = {_key(f) for f in before_report["findings"]}
    before_sig = {(f["rule_id"], f["snippet"].strip()) for f in before_report["findings"]}
    new_findings = [f for f in after_report["findings"]
                    if _key(f) not in before_keys and (f["rule_id"], f["snippet"].strip()) not in before_sig]
    new_high = [f for f in new_findings if SEV_RANK[f["severity"]] >= 3]
    new_minor = [f for f in new_findings if SEV_RANK[f["severity"]] < 3]
    if new_high:   # → REJECTED
        blockers.append("Patch introduced new " + ", ".join(
            f"{f['severity'].upper()} {f.get('cwe') or f['rule_id']} at line {f['line']}: {f['title']}" for f in new_high))
    elif new_minor:
        warnings.append("New minor finding(s): " + "; ".join(f"{f['title']} (line {f['line']})" for f in new_minor))

    # 4. metric drift = WARNINGS ONLY (never rejection — spec §3). Skipped
    #    when either side has no score (e.g. a patch broke parsing, which is
    #    already a REJECTED blocker above - these are just not comparable).
    if isinstance(after["security"], (int, float)) and isinstance(before["security"], (int, float)):
        if after["security"] < before["security"]:
            warnings.append(f"Security score changed {before['security']} → {after['security']}.")
    if isinstance(after["bug_probability"], (int, float)) and isinstance(before["bug_probability"], (int, float)):
        if after["bug_probability"] > before["bug_probability"] + 0.05:
            warnings.append(f"Predicted defect probability rose {_pct(before['bug_probability'])} → "
                            f"{_pct(after['bug_probability'])} (structural signal, not a security regression).")
    if isinstance(after["quality"], (int, float)) and isinstance(before["quality"], (int, float)):
        if after["quality"] < before["quality"] - 5:
            warnings.append(f"Quality score changed {before['quality']} → {after['quality']}.")

    if blockers:
        status, reasons = "REJECTED", blockers
    elif warnings:
        status = "VERIFIED_WITH_WARNINGS"
        reasons = [f"Original finding resolved ({finding['rule_id']}); verification passed with warnings."] + warnings
    else:
        status = "VERIFIED"
        reasons = [f"Original finding resolved ({finding['rule_id']}).",
                   f"Security {before['security']} → {after['security']} · P(defect) "
                   f"{_pct(before['bug_probability'])} → {_pct(after['bug_probability'])} · "
                   f"findings {before['findings']} → {after['findings']}."]

    changed = hunk.endLine - hunk.startLine + 1
    result = VerificationResult(status=status, reasons=reasons, warnings=warnings,
                                before=before, after=after, changed_lines=changed,
                                fixed_code=fixed_code if status != "REJECTED" else "",
                                patch_hunk=hunk, description=hunk.description)
    result.structured = _payload(result, finding, before, after, changed, new_findings)
    return result


def _payload(result: VerificationResult, finding: dict, before: dict, after: dict,
             changed: int, new_findings: list) -> dict:
    return {
        "finding_id": finding.get("rule_id", ""),
        "status": result.status,
        "confidence": result.confidence,
        "original_finding_resolved": result.status in ("VERIFIED", "VERIFIED_WITH_WARNINGS"),
        "syntax_valid": True if result.status != "REJECTED" else not any("syntax" in r.lower() for r in result.reasons),
        "new_findings": [f["title"] for f in new_findings],
        "new_critical_findings": sum(1 for f in new_findings if f["severity"] == "critical"),
        "new_high_findings": sum(1 for f in new_findings if f["severity"] == "high"),
        "security_before": before.get("security"),
        "security_after": after.get("security"),
        "bug_probability_before": before.get("bug_probability"),
        "bug_probability_after": after.get("bug_probability"),
        "changed_lines": changed,
        "reasons": result.reasons,
        "warnings": result.warnings,
        "patch_hunk": result.patch_hunk.to_dict() if result.patch_hunk else None,
        "recommendation": {
            "VERIFIED": "Apply verified fix",
            "VERIFIED_WITH_WARNINGS": "Apply fix — review the warnings",
            "NEEDS_REVIEW": "Manual review required",
            "REJECTED": "Do not apply — see reasons",
        }[result.status],
    }


def report_language(filename: str) -> str:
    """Delegates to the real language registry (`core.languages.detect_language`)
    instead of re-implementing its own extension map: an earlier, independent
    copy of this map here had no cpp branch at all (nor typescript/tsx), so
    every .cpp file silently fell through to "python" - which broke BOTH fix
    dispatch (generate_patch("python", ...) never matches a C-/CPP-prefixed
    rule_id) AND extract_local_context/propose's enclosing-function detection
    (PACKS["python"] parses C++ source with the wrong grammar). One registry,
    not two independently-maintained ones that can silently drift apart."""
    from ..core.languages import detect_language
    return detect_language(filename).name
