"""
CodeGuardian AI - Analysis pipeline (v3).

  code -> Tree-sitter AST -> features -> rules (security + correctness)
       -> hotspots (ML defect probability SEPARATED from security risk)
       -> aggregate verdict -> quality -> risk -> explanations -> priority

Multi-language: Python runs the full ML path (XGBoost); JavaScript and C run
the generic extractor + language rule packs with heuristic risk scoring.
"""
from __future__ import annotations

import importlib
from datetime import datetime, timezone

from ..core.ast_parser import parse_code, find_functions
from ..core.feature_extractor import extract_file_features, extract_function_features
from ..core.feature_extractor_c import c_hotspots
from ..core.languages import PACKS, LanguagePack, detect_language, generic_metrics, generic_hotspots
from ..core.quality import compute_quality
from ..core.risk import overall_risk, rank_findings
from ..analysis.security_rules import run_rules as run_rules_python, Finding
from ..analysis.rules_correctness import run_correctness
from ..analysis.py_scope import analyze_undefined_names
from ..ml.predictor import Predictor
from ..ml.explainer import explain_finding, overall_summary

SEV_ORDER = {"critical": 4, "high": 3, "medium": 2, "low": 1}
RANK_NAME = {"CRITICAL": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1, "NONE": 0}


def _rule_module_for(pack: LanguagePack):
    if pack.name == "python":
        return run_rules_python
    if pack.rule_module:
        try:
            mod = importlib.import_module(pack.rule_module)
            return mod.run_rules
        except Exception:
            return None
    return None


def analyze_code(
    code: str,
    filename: str = "snippet.py",
    predictor: Predictor | None = None,
    language: str | None = None,
) -> dict:
    """Analyze one source string. Language is auto-detected from `filename`."""
    pack = PACKS.get(language or "", None) or detect_language(filename, code)
    predictor = predictor or Predictor()

    result = parse_code(code) if pack.name == "python" else pack.parse(code)

    if result.had_errors:
        return _syntax_error_report(result, pack, filename)

    # ---- 1. rule engine FIRST (security + correctness) so hotspots can
    #         separate ML defect probability from SECURITY risk
    runner = _rule_module_for(pack)
    findings_raw: list[Finding] = runner(result, pack) if runner else []
    if pack.name == "python":
        findings_raw += run_correctness(result)
        findings_raw += analyze_undefined_names(result)
    findings_raw.sort(key=lambda f: (f.line, -SEV_ORDER[f.severity]))

    def _security_in_span(start: int, end: int) -> dict:
        worst, worst_rank, hits = "NONE", 0, 0
        for f in findings_raw:
            if f.line <= end and f.end_line >= start:
                hits += 1
                if SEV_ORDER[f.severity] > worst_rank:
                    worst, worst_rank = f.severity, SEV_ORDER[f.severity]
        return {"count": hits, "risk": worst.upper()}

    # ---- 2. metrics + hotspots
    if pack.name == "python":
        functions = find_functions(result.tree, result.source)
        span_of = {}
        hotspots = []
        # batch: single DMatrix for the entire file (large-file performance)
        all_feats = [extract_function_features(fn, result.source) for fn in functions]
        all_probs = predictor.predict_batch(all_feats)
        metrics = extract_file_features(result, fn_features=all_feats)
        for fn, feats, prob in zip(functions, all_feats, all_probs):
            n_lines = fn.end_line - fn.start_line + 1
            ml_risk = "HIGH" if prob >= 0.7 else "MEDIUM" if prob >= 0.45 else "LOW"
            sec = _security_in_span(fn.start_line, fn.end_line)
            overall = ("CRITICAL" if sec["risk"] == "CRITICAL" else
                       "HIGH" if sec["risk"] == "HIGH" or ml_risk == "HIGH" else
                       "MEDIUM" if sec["risk"] == "MEDIUM" or ml_risk == "MEDIUM" else "LOW")
            reasons = []
            if sec["count"]:
                reasons.append(f"{sec['count']} security finding(s) in this function")
            if feats["complexity"] >= 8:
                reasons.append(f"high cyclomatic complexity ({feats['complexity']})")
            if feats["max_nesting"] >= 10:
                reasons.append(f"deep nesting ({feats['max_nesting']} levels)")
            if feats["n_loops"] >= 2:
                reasons.append(f"{feats['n_loops']} loops")
            if feats["n_except"]:
                reasons.append(f"{feats['n_except']} exception handler(s)")
            if feats["has_mutable_default"]:
                reasons.append("mutable default argument")
            if feats["magic_numbers"] >= 3:
                reasons.append(f"{feats['magic_numbers']} magic numbers")
            if not reasons:
                reasons.append("structurally simple, low signal")
            fname = (f"{fn.parent_class}.{fn.name}" if fn.parent_class else fn.name)
            span_of[(fn.start_line, fn.end_line)] = fname
            hotspots.append({
                "name": fname + "()",
                "line": fn.start_line,
                "end_line": fn.end_line,
                "lines": n_lines,
                "params": fn.params,
                "complexity": feats["complexity"],
                "n_branches": feats.get("n_branches", 0),
                "n_loops": feats.get("n_loops", 0),
                "variables": feats.get("identifiers", 0),
                "ast_nodes": feats.get("graph_nodes", 0),
                "probability": round(prob, 3),
                # decision-margin confidence: |p - 0.5| mapped to 0.5..1.0.
                # NOT a calibrated probability - documented in ML.md.
                "model_confidence": round(0.5 + abs(prob - 0.5), 2),
                "risk_level": overall,
                "ml_risk": ml_risk,
                "security_risk": sec["risk"] if sec["risk"] != "NONE" else "NONE",
                "security_findings": sec["count"],
                "reasons": reasons,
            })
        hotspots.sort(key=lambda h: (-RANK_NAME.get(h["risk_level"], 0), -h["probability"]))
    else:
        metrics = generic_metrics(result, pack)
        span_of = {}
        # cpp deliberately NEVER sets c_model_used=True, even though the C
        # model is loaded and extract_c_function_features() can run on a real
        # C++ function without crashing (Phase 15 experiment, both verified).
        # The model stays blind to C++'s actual risk idioms - UNSAFE_CALLS/
        # MEMORY_CALLS in feature_extractor_c.py are C API names
        # (malloc/strcpy/...); `new`/`delete` are keyword expressions, not
        # call_expression nodes, so they never populate those features at
        # all - and DiverseVul's C-training filter (prepare_diversevul.py)
        # excludes anything with real class/template syntax, so the model
        # never saw this distribution during training either. Measured
        # output on real C++ (classes, new/delete, range-for) was bounded
        # and non-crashing but compressed into a narrow low range regardless
        # of the function's actual C++-specific risk - not garbage, but not
        # informative, so C++ stays on the same labelled heuristic path as
        # every other language with no trained model (generic_hotspots
        # below), never the real C test metrics under a fake-confident
        # C++ number.
        c_model_used = pack.name == "c" and predictor.c_available
        hotspots = (c_hotspots(result, predictor.predict_c_function) if c_model_used
                   else generic_hotspots(result, pack))
        for h in hotspots:
            sec = _security_in_span(h["line"], h["end_line"])
            h["security_risk"] = sec["risk"]
            h["security_findings"] = sec["count"]
            h["ml_risk"] = h["risk_level"]
            # calibrated model probability for C when the trained model is
            # loaded; otherwise the same labelled heuristic confidence as JS/C++
            h["model_confidence"] = round(0.5 + abs(h["probability"] - 0.5), 2) if c_model_used else 0.55
            h["risk_level"] = ("CRITICAL" if sec["risk"] == "CRITICAL" else
                               "HIGH" if sec["risk"] == "HIGH" or h["ml_risk"] == "HIGH" else
                               "MEDIUM" if sec["risk"] == "MEDIUM" or h["ml_risk"] == "MEDIUM" else "LOW")
        hotspots.sort(key=lambda h: (-RANK_NAME.get(h["risk_level"], 0), -h["probability"]))

    # ---- 3. aggregate file-level verdict
    summary = predictor.aggregate_file(
        function_probs=[(h["name"], h["line"], h["probability"], h["lines"]) for h in hotspots],
        findings=findings_raw,
        has_syntax_errors=result.had_errors,
    )

    # ---- 4. explanations + priority + WHERE
    findings = []
    for f in findings_raw:
        exp = explain_finding(f, code)
        fn_name = next((name for (s, e), name in span_of.items() if s <= f.line <= e), None)
        findings.append({
            "rule_id": f.rule_id,
            "type": f.type,
            "title": f.title,
            "severity": f.severity,
            "line": f.line,
            "end_line": f.end_line,
            "snippet": f.snippet,
            "cwe": f.cwe,
            "confidence": round(f.confidence, 2),
            "where": f"{filename}:{fn_name}()" if fn_name else f"{filename}:{f.line}",
            **exp,
        })
    findings = rank_findings(findings)
    seen_ids: dict[str, int] = {}
    for f in findings:
        base = f"{f['rule_id']}:{f['line']}"
        n = seen_ids.get(base, 0)
        seen_ids[base] = n + 1
        f["id"] = base if n == 0 else f"{base}#{n + 1}"

    # ---- 5. quality + unified risk (with human-readable reasons)
    quality = compute_quality(metrics, summary)
    risk = overall_risk(quality, summary)
    risk["reasons"] = _risk_reasons(summary, quality, hotspots)

    import uuid
    report = {
        "analysis_id": uuid.uuid4().hex[:12],
        "filename": filename,
        "language": pack.name,
        "analyzer": "CodeGuardian AI 3.0",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "parse_ok": not result.had_errors,
        "syntax_error_lines": result.error_lines,
        "summary": summary,
        "quality": quality,
        "risk": risk,
        "metrics": metrics,
        "findings": findings,
        "hotspots": hotspots,
        "model": _model_block(pack, predictor),
    }
    report["summary"]["ai_summary"] = overall_summary(report)
    return report


def _syntax_error_report(result, pack: LanguagePack, filename: str) -> dict:
    """A file that does not parse gets NO rule engine, NO ML prediction and
    NO numeric score - those all assume a valid AST. It must never read as
    100/A (or any other real-looking number); every numeric field that would
    normally come from analysis is None, and the grade is the literal string
    'N/A' with the reason spelled out in the risk reasons and AI summary."""
    import uuid

    text = result.source.decode("utf-8", errors="replace")
    all_lines = text.splitlines()

    def _line_text(n: int) -> str:
        return all_lines[n - 1] if 0 < n <= len(all_lines) else ""

    findings = []
    seen: dict[str, int] = {}
    for err in result.errors:
        base = f"syntax-error:{err['line']}"
        n = seen.get(base, 0)
        seen[base] = n + 1
        findings.append({
            "rule_id": "syntax-error",
            "type": "bug",
            "title": "Syntax error",
            "severity": "critical",
            "line": err["line"],
            "end_line": err["line"],
            "snippet": _line_text(err["line"]),
            "cwe": "",
            "confidence": 1.0,
            "where": f"{filename}:{err['line']}:{err['col']}",
            "explanation": (f"The file does not parse: {err['message']} at line {err['line']}, "
                           f"column {err['col']}."),
            "why": ("Security rules, correctness rules and the ML defect model all require a valid "
                   "AST, so none of them ran on this file - there is no security score, quality "
                   "score or bug probability until this is fixed."),
            "fix_summary": f"Fix the syntax error ({err['message']}) so the file parses, then re-analyze.",
            "fix_code": "# Fix the syntax error at the location above, then click Analyze again.",
            "references": [],
            "id": base if n == 0 else f"{base}#{n + 1}",
        })

    first = result.errors[0]
    counts = {"critical": len(findings), "high": 0, "medium": 0, "low": 0, "total": len(findings)}
    summary = {
        "bug_probability": None,
        "risk_level": "CRITICAL",
        "security_score": None,
        "grade": "N/A",
        "counts": counts,
        "ai_summary": [
            f"WHAT IS WRONG — the file does not parse: {len(findings)} syntax error(s), starting at "
            f"line {first['line']}, column {first['col']} ({first['message']}).",
            "WHY IT MATTERS — the rule engine, correctness checks and the ML defect model all "
            "require a valid AST. None of them ran, so there is no security score, quality score "
            "or bug probability to show for this file - not a 0, not a 100, just not computable.",
            "WHAT TO DO — fix the syntax error(s) listed above and re-analyze. A fix will only be "
            "offered once the patched code parses and re-analysis passes.",
        ],
    }
    metrics = {
        "lines": len(all_lines),
        "code_lines": sum(1 for l in all_lines if l.strip()),
    }
    report = {
        "analysis_id": uuid.uuid4().hex[:12],
        "filename": filename,
        "language": pack.name,
        "analyzer": "CodeGuardian AI 3.0",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "parse_ok": False,
        "syntax_error_lines": result.error_lines,
        "syntax_errors": result.errors,
        "summary": summary,
        "quality": {
            "score": None,
            "grade": "N/A",
            "dimensions": {"maintainability": None, "complexity": None, "security": None,
                          "reliability": None, "documentation": None},
            "documentation_evidence": "unavailable",
            "formula": {"overall": None, "weights_source": None, "notes": {}},
        },
        "risk": {"overall_score": None, "verdict": "N/A",
                 "reasons": ["file does not parse - fix the syntax error(s) to get a risk assessment"]},
        "metrics": metrics,
        "findings": findings,
        "hotspots": [],
        "model": {"name": None, "data_source": None, "available": False,
                  "test_metrics": {}, "dataset": {}, "model_version": None},
    }
    return report


ML_SIGNAL_NOTE = "ML signal, not proof of a bug - a high score means structurally similar to past vulnerable/buggy code, not a guaranteed finding."


def _model_block(pack: LanguagePack, predictor: Predictor) -> dict:
    """Per-language model honesty block for the report + /api/model/info:
    Python = synthetic bug-injection XGBoost (existing model); C = real
    DiverseVul-trained model when loaded; JS = real CVEfixes-trained model
    once Phase 7b lands, else the same labelled heuristic as every other
    unsupported language. Never silently upgraded."""
    if pack.name == "python":
        return {
            "name": "XGBoost + Tree-sitter AST features",
            "data_source": "synthetic bug-injection data (see app/ml/dataset.py) - NOT real-world vulnerability data",
            "available": predictor.available,
            "test_metrics": predictor.metrics.get("test", {}),
            "dataset": predictor.metrics.get("dataset", {}),
            "model_version": predictor.python_version,
            "note": ML_SIGNAL_NOTE,
        }
    if pack.name == "c" and predictor.c_available:
        return {
            "name": f"{predictor.c_metrics.get('model', 'ML model')} + Tree-sitter AST features (calibrated)",
            "data_source": "DiverseVul (real open-source C/C++ vulnerability fix commits)",
            "available": True,
            "test_metrics": predictor.c_metrics.get("test", {}),
            "dataset": predictor.c_metrics.get("dataset", {}),
            "model_version": predictor.c_version,
            "note": ML_SIGNAL_NOTE,
        }
    if pack.name == "javascript" and predictor.js_available:
        return {
            "name": f"{predictor.js_metrics.get('model', 'ML model')} + Tree-sitter AST features (calibrated)",
            "data_source": "CVEfixes (real open-source JavaScript vulnerability fix commits)",
            "available": True,
            "test_metrics": predictor.js_metrics.get("test", {}),
            "dataset": predictor.js_metrics.get("dataset", {}),
            "model_version": predictor.js_version,
            "note": ML_SIGNAL_NOTE,
        }
    return {
        "name": "Heuristic structural scoring + Tree-sitter AST (no trained model loaded for this language)",
        "data_source": None,
        "available": True,
        "test_metrics": {},
        "dataset": {},
        "model_version": None,
        "note": ML_SIGNAL_NOTE,
    }


def _risk_reasons(summary: dict, quality: dict, hotspots: list[dict]) -> list[str]:
    """Why this file is rated the way it is - explicit, never a black box."""
    c = summary["counts"]
    reasons = []
    if c.get("critical"):
        reasons.append(f"{c['critical']} critical security finding(s)")
    if c.get("high"):
        reasons.append(f"{c['high']} high-severity finding(s)")
    hot_high = [h for h in hotspots if h.get("security_risk") in ("CRITICAL", "HIGH")]
    if hot_high:
        reasons.append(f"{len(hot_high)} high-security-risk function(s): " + ", ".join(h["name"] for h in hot_high[:3]))
    ml_high = [h for h in hotspots if h.get("ml_risk") == "HIGH"]
    if ml_high:
        reasons.append(f"{len(ml_high)} high ML defect-probability function(s) (structural, not security)")
    if quality["dimensions"]["security"] < 60:
        reasons.append(f"security dimension {quality['dimensions']['security']}/100 (finding-driven)")
    if quality["dimensions"]["maintainability"] < 60:
        reasons.append(f"maintainability {quality['dimensions']['maintainability']}/100 (structure-driven)")
    if not reasons:
        reasons.append("no critical/high findings and moderate structural risk")
    return reasons
