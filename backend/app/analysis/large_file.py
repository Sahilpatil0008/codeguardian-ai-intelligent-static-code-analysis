"""
CodeGuardian AI - Complete chunked analysis for arbitrarily large files (v17).

Replaces the old "analyze first 25k lines" cutoff. Strategy (spec §6-8):
  1. Parse the FULL source once with Tree-sitter (handles 100k+ lines).
  2. File metrics + ML hotspots from the full parse (batch prediction).
  3. Rule/correctness analysis in CHUNKS of module-level statements -
     chunk-local findings are remapped to ORIGINAL file line numbers.
  4. Single merged report: every line analyzed, nothing discarded.
"""
from __future__ import annotations

import datetime
import uuid

from ..core.ast_parser import parse_code, find_functions
from ..core.feature_extractor import extract_function_features, extract_file_features
from ..core.languages import PACKS, detect_language
from ..core.quality import compute_quality
from ..core.risk import overall_risk, rank_findings
from ..analysis.pipeline import _rule_module_for, SEV_ORDER
from ..analysis.rules_correctness import run_correctness
from ..analysis.py_scope import analyze_undefined_names
from ..analysis.security_rules import Finding
from ..ml.explainer import explain_finding, overall_summary

CHUNK_LINES = 20_000


def analyze_large_file_chunked(code: str, filename: str, predictor, language: str | None = None) -> dict:
    pack = PACKS.get(language or "", None) or detect_language(filename)
    result = parse_code(code)
    lines = code.split("\n")
    total_lines = len(lines)

    # ---- full-file metrics + batched ML hotspots ----
    functions = find_functions(result.tree, result.source)
    all_feats = [extract_function_features(fn, result.source) for fn in functions]
    all_probs = predictor.predict_batch(all_feats)
    metrics = extract_file_features(result, fn_features=all_feats)

    # ---- chunk boundaries at module-level statements ----
    boundaries = [0]
    for i, l in enumerate(lines):
        if 0 < i < total_lines and l and not l[0].isspace() \
                and not l.strip().startswith(("#", ")", "]", "}")):
            if i - boundaries[-1] >= CHUNK_LINES:
                boundaries.append(i)
    boundaries.append(total_lines)
    chunks = [(boundaries[i], boundaries[i + 1]) for i in range(len(boundaries) - 1)]

    # ---- chunked rule analysis, remapped to original coordinates ----
    runner = _rule_module_for(pack)
    findings_raw: list[Finding] = []
    for (start, _end) in chunks:
        chunk_code = "\n".join(lines[start:_end])
        cresult = parse_code(chunk_code)
        local: list[Finding] = []
        if runner:
            local.extend(runner(cresult, pack))
        if pack.name == "python":
            local.extend(run_correctness(cresult))
            local.extend(analyze_undefined_names(cresult))
        for f in local:
            findings_raw.append(Finding(f.rule_id, f.type, f.title, f.severity,
                                        f.line + start, f.end_line + start,
                                        f.snippet, f.cwe, f.confidence))

    # ---- findings with explanations + stable ids + original where ----
    span_of = {}
    for fn in functions:
        fname = f"{fn.parent_class}.{fn.name}" if fn.parent_class else fn.name
        span_of[(fn.start_line, fn.end_line)] = fname
    findings = []
    for f in findings_raw:
        exp = explain_finding(f, code)
        fn_name = next((n for (s, e), n in span_of.items() if s <= f.line <= e), None)
        findings.append({
            "rule_id": f.rule_id, "type": f.type, "title": f.title, "severity": f.severity,
            "line": f.line, "end_line": f.end_line, "snippet": f.snippet, "cwe": f.cwe,
            "confidence": round(f.confidence, 2),
            "where": f"{filename}:{fn_name}()" if fn_name else f"{filename}:{f.line}",
            **exp,
        })
    findings = rank_findings(findings)
    seen: dict[str, int] = {}
    for f in findings:
        base = f"{f['rule_id']}:{f['line']}"
        n = seen.get(base, 0)
        seen[base] = n + 1
        f["id"] = base if n == 0 else f"{base}#{n + 1}"

    # ---- hotspots from the FULL parse (original coordinates) ----
    hotspots = []
    for fn, feats, prob in zip(functions, all_feats, all_probs):
        hits = sum(1 for f in findings_raw if f.line <= fn.end_line and f.end_line >= fn.start_line)
        worst, wr = "NONE", 0
        for f in findings_raw:
            if f.line <= fn.end_line and f.end_line >= fn.start_line and SEV_ORDER[f.severity] > wr:
                worst, wr = f.severity, SEV_ORDER[f.severity]
        ml_risk = "HIGH" if prob >= 0.7 else "MEDIUM" if prob >= 0.45 else "LOW"
        overall = ("CRITICAL" if worst == "critical" else
                   "HIGH" if worst == "high" or ml_risk == "HIGH" else
                   "MEDIUM" if worst == "medium" or ml_risk == "MEDIUM" else "LOW")
        reasons = [f"{hits} security finding(s)"] if hits else []
        if feats["complexity"] >= 8:
            reasons.append(f"complexity {feats['complexity']}")
        if not reasons:
            reasons.append("structurally simple")
        hotspots.append({
            "name": ((f"{fn.parent_class}.{fn.name}" if fn.parent_class else fn.name) + "()"),
            "line": fn.start_line, "end_line": fn.end_line,
            "lines": fn.end_line - fn.start_line + 1, "params": fn.params,
            "complexity": feats["complexity"], "n_branches": feats.get("n_branches", 0),
            "n_loops": feats.get("n_loops", 0), "variables": feats.get("identifiers", 0),
            "ast_nodes": feats.get("graph_nodes", 0),
            "probability": round(prob, 3),
            "model_confidence": round(0.5 + abs(prob - 0.5), 2),
            "risk_level": overall, "ml_risk": ml_risk,
            "security_risk": worst.upper(), "security_findings": hits,
            "reasons": reasons,
        })
    hotspots.sort(key=lambda h: -h["probability"])

    # ---- aggregate verdict from the COMPLETE finding set ----
    summary = predictor.aggregate_file(
        function_probs=[(h["name"], h["line"], h["probability"], h["lines"]) for h in hotspots],
        findings=findings_raw, has_syntax_errors=result.had_errors)
    quality = compute_quality(metrics, summary)
    risk = overall_risk(quality, summary)

    report = {
        "analysis_id": uuid.uuid4().hex[:12],
        "filename": filename, "language": pack.name,
        "analyzer": "CodeGuardian AI 3.0 (chunked-complete)",
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "parse_ok": not result.had_errors, "syntax_error_lines": result.error_lines,
        "summary": summary, "quality": quality, "risk": risk, "metrics": metrics,
        "findings": findings, "hotspots": hotspots,
        "model": {"name": "XGBoost + Tree-sitter AST features", "available": predictor.available,
                  "test_metrics": predictor.metrics.get("test", {}),
                  "dataset": predictor.metrics.get("dataset", {})},
        "large_file": {"total_lines": total_lines, "chunks": len(chunks), "mode": "chunked-complete"},
    }
    report["summary"]["ai_summary"] = overall_summary(report)
    return report
