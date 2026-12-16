"""
CodeGuardian AI - Code Quality Engine.

Computes a transparent 5-dimension quality profile from AST metrics:

  Maintainability, Complexity, Security, Reliability, Documentation

and an overall score with EXPLICIT weights (env-configurable). Nothing is
hidden - the payload always includes the formula and per-dimension details
so the dashboard / report can show exactly how the score was produced.
"""
from __future__ import annotations

import os
from typing import Any

# Overall = security*w1 + maintainability*w2 + reliability*w3 + complexity*w4 (+ documentation*w5)
DEFAULT_WEIGHTS = {
    "security": 0.35,
    "maintainability": 0.25,
    "reliability": 0.20,
    "complexity": 0.10,
    "documentation": 0.10,
}


def get_weights() -> dict[str, float]:
    """Weights are configurable via CG_QUALITY_WEIGHTS="s,m,r,c,d" (sum normalized)."""
    raw = os.environ.get("CG_QUALITY_WEIGHTS", "")
    if not raw:
        return dict(DEFAULT_WEIGHTS)
    try:
        s, m, r, c, d = [float(x) for x in raw.split(",")]
        total = s + m + r + c + d or 1.0
        return {"security": s / total, "maintainability": m / total,
                "reliability": r / total, "complexity": c / total, "documentation": d / total}
    except Exception:
        return dict(DEFAULT_WEIGHTS)


def _clamp(v: float) -> float:
    return max(0.0, min(100.0, v))


def compute_quality(metrics: dict[str, Any], summary: dict[str, Any]) -> dict:
    """metrics: file metrics; summary: pipeline summary (counts, bug_probability)."""
    counts = summary.get("counts", {})
    lines = max(metrics.get("code_lines", 1), 1)
    n_fn = max(metrics.get("num_functions", 0), 1)
    max_cx = metrics.get("max_complexity", 1)
    avg_cx = metrics.get("avg_complexity", 1)
    max_fn_len = metrics.get("max_function_length", 0)
    comment_ratio = metrics.get("comment_ratio", 0.0)

    # --- Maintainability: long functions & deep nesting & avg length hurt
    maintain = 100.0
    maintain -= 12.0 * (max_fn_len > 60) + 6.0 * (max_fn_len > 40)
    maintain -= 8.0 * (metrics.get("ast_max_depth", 1) > 60)
    maintain -= 10.0 * (max(metrics.get("total_loops", 0) - 3, 0) / 6.0)
    maintain -= min(15.0, (max_fn_len / 100.0) * 10.0)

    # --- Complexity: cyclomatic profile
    complexity = 100.0
    complexity -= 28.0 * min(max_cx / 15.0, 1.0)
    complexity -= 18.0 * min(avg_cx / 8.0, 1.0)

    # --- Security: derived from finding severities
    security = 100.0
    security -= 30 * counts.get("critical", 0)
    security -= 18 * counts.get("high", 0)
    security -= 7 * counts.get("medium", 0)
    security -= 2 * counts.get("low", 0)

    # --- Reliability: tracks ML bug probability & error handling presence
    bug_p = summary.get("bug_probability", 0.0)
    reliability = 100.0 * (1.0 - bug_p)
    try_cov = min(metrics.get("total_try_except", 0) / max(n_fn, 1), 1.0)
    reliability += 6.0 * try_cov

    # --- Documentation: comment density (docstrings count as comments in AST)
    documentation = _clamp(comment_ratio * 400.0)  # 25% comments => 100

    dims = {
        "maintainability": round(_clamp(maintain)),
        "complexity": round(_clamp(complexity)),
        "security": round(_clamp(security)),
        "reliability": round(_clamp(reliability)),
        "documentation": round(_clamp(documentation)),
    }

    weights = get_weights()
    overall = sum(dims[k] * w for k, w in weights.items())

    doc_evidence = "limited" if (comment_ratio == 0 and lines <= 25) else "ok"
    return {
        "score": round(_clamp(overall)),
        "grade": _grade(overall),
        "dimensions": dims,
        "documentation_evidence": doc_evidence,
        "formula": {
            "overall": " + ".join(f"{k}×{round(w, 2)}" for k, w in weights.items()),
            "weights_source": os.environ.get("CG_QUALITY_WEIGHTS") and "CG_QUALITY_WEIGHTS env" or "defaults",
            "notes": {
                "security": "-30/critical, -18/high, -7/medium, -2/low",
                "reliability": "100×(1−P(bug)) + small bonus for error handling",
                "documentation": "comment_ratio×400 capped at 100 (25% comments ⇒ 100)",
            },
        },
    }


def _grade(score: float) -> str:
    return ("A" if score >= 90 else "B" if score >= 75 else
            "C" if score >= 60 else "D" if score >= 40 else "F")
