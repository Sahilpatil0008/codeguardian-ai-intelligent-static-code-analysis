"""
CodeGuardian AI - Unified Risk Engine.

Transparent, configurable aggregation of security + quality + defect
probability into one verdict. Kept SEPARATE from the legacy
`predictor.aggregate_file` (which remains for backward compatibility);
this engine consumes its outputs and adds the overall risk score.

Formula (documented in API responses):

    Overall = Security×0.40 + Quality×0.25 + Reliability×0.20 + Maintainability×0.15

Weights configurable via CG_RISK_WEIGHTS="s,q,r,m".
"""
from __future__ import annotations

import os

DEFAULT_WEIGHTS = {"security": 0.40, "quality": 0.25, "reliability": 0.20, "maintainability": 0.15}


def get_weights() -> dict[str, float]:
    raw = os.environ.get("CG_RISK_WEIGHTS", "")
    if not raw:
        return dict(DEFAULT_WEIGHTS)
    try:
        s, q, r, m = [float(x) for x in raw.split(",")]
        total = s + q + r + m or 1.0
        return {"security": s / total, "quality": q / total, "reliability": r / total, "maintainability": m / total}
    except Exception:
        return dict(DEFAULT_WEIGHTS)


def overall_risk(quality: dict, summary: dict) -> dict:
    """quality: output of core.quality.compute_quality; summary: pipeline summary."""
    w = get_weights()
    parts = {
        "security": quality["dimensions"]["security"],
        "quality": quality["score"],
        "reliability": quality["dimensions"]["reliability"],
        "maintainability": quality["dimensions"]["maintainability"],
    }
    score = round(sum(parts[k] * w[k] for k in parts))
    verdict = ("EXCELLENT" if score >= 90 else "GOOD" if score >= 75 else
               "FAIR" if score >= 60 else "POOR" if score >= 40 else "CRITICAL")
    return {
        "overall_score": score,
        "verdict": verdict,
        "components": parts,
        "formula": "Overall = " + " + ".join(f"{k}×{round(v, 2)}" for k, v in w.items()),
        "weights_source": os.environ.get("CG_RISK_WEIGHTS") and "CG_RISK_WEIGHTS env" or "defaults",
    }


# ------------------------------------------------------- priority engine

# Exploitability heuristics per rule family (0..1) - how directly an
# attacker can leverage the issue in typical deployments.
EXPLOITABILITY = {
    "CG-S101": 0.95, "CG-S104": 0.9, "CG-S103": 0.85, "CG-S102": 0.6,
    "CG-S105": 0.55, "CG-S107": 0.5, "CG-S108": 0.45, "CG-S106": 0.4,
    "JS-S101": 0.95, "JS-S102": 0.9, "JS-S103": 0.85, "JS-S104": 0.8,
    "JS-S105": 0.85, "JS-S106": 0.7, "JS-S107": 0.5, "JS-S108": 0.3,
    "C-S101": 0.95, "C-S102": 0.85, "C-S103": 0.8, "C-S104": 0.85,
    "C-S105": 0.85, "C-S106": 0.85, "C-S107": 0.8, "C-S108": 0.8,
}
SEV_WEIGHT = {"critical": 1.0, "high": 0.7, "medium": 0.4, "low": 0.15}


def priority_score(finding: dict) -> float:
    """Priority = severity × exploitability × confidence × exposure. 0..100."""
    exploit = EXPLOITABILITY.get(finding.get("rule_id", ""), 0.3)
    # exposure: injection-class issues on lines with external input rank higher
    exposure = 1.0 if finding.get("type") == "security" else 0.7
    sev = SEV_WEIGHT.get(finding.get("severity", "low"), 0.2)
    conf = finding.get("confidence", 0.7)
    return round(100 * sev * exploit * conf * exposure, 1)


def rank_findings(findings: list[dict]) -> list[dict]:
    for f in findings:
        f["priority"] = priority_score(f)
    return sorted(findings, key=lambda f: -f["priority"])
