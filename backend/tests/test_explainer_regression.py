"""
Regression tests for three bugs fixed in the explainer / AI review text:

1. The per-severity summary counts must each reflect their own bucket, not
   the grand total repeated for every severity (previously it said e.g.
   "8 critical, 8 high, 8 medium" when there was only 1 critical finding).
2. The "WHY IT MATTERS" line must use the top finding's real "why" text,
   not a random filler sentence unrelated to the finding.
3. No rule-catalog template may leak a literal "{fn}" / "{snippet_clean}"
   placeholder into the rendered explanation, why text or fix summary -
   for every rule currently registered across all four rule files.
"""
from fastapi.testclient import TestClient

from app.analysis.security_rules import Finding
from app.ml.explainer import CATALOG, GENERIC, explain_finding, overall_summary
from app.main import app

client = TestClient(app)

ALL_RULE_IDS = sorted(set(CATALOG.keys()) | {
    # rules that intentionally fall back to GENERIC (no catalog entry yet)
    "CG-S109", "CG-S110",
    "CG-C101", "CG-C102", "CG-C103", "CG-C104", "CG-P201", "CG-P202",
    "C-S109", "C-B201", "C-B202",
    "JS-Q201",
})


def _finding(rule_id, severity="high", snippet="dangerous_call(user_input)"):
    return Finding(
        rule_id=rule_id,
        type="security",
        title="Test finding",
        severity=severity,
        line=1,
        end_line=1,
        snippet=snippet,
        cwe="CWE-0",
        confidence=0.9,
    )


def test_no_placeholder_leaks_for_every_registered_rule():
    for rule_id in ALL_RULE_IDS:
        for snippet in ("dangerous_call(user_input)", "no_call_here_at_all"):
            exp = explain_finding(_finding(rule_id, snippet=snippet))
            for key in ("explanation", "why", "fix_summary", "fix_code"):
                text = exp[key]
                assert "{fn}" not in text, f"{rule_id}/{key} leaked a {{fn}} placeholder: {text!r}"
                assert "{snippet_clean}" not in text, f"{rule_id}/{key} leaked {{snippet_clean}}: {text!r}"
                assert "{name}" not in text, f"{rule_id}/{key} leaked a {{name}} placeholder: {text!r}"


def test_cg_c110_explanation_is_specific_not_generic_boilerplate():
    """Phase 13: CG-C110 (undefined variable) used to fall through to the
    GENERIC catalog entry ("This pattern historically correlates with
    defects in similar code." / "Review and simplify the construct.") -
    true but useless for a crash bug with a specific, well-understood
    cause. It now names the actual undefined variable (extracted from the
    finding's own title) and states plainly the exact condition under
    which CodeGuardian can auto-fix it, so clicking Explain communicates
    why no fix was offered without a separate Generate Fix attempt."""
    finding = Finding(
        rule_id="CG-C110", type="correctness",
        title="Undefined variable 'row' — NameError when this code runs",
        severity="high", line=8, end_line=8,
        snippet="    return row[0]", cwe="", confidence=0.85,
    )
    exp = explain_finding(finding)
    assert "row" in exp["explanation"]
    assert "historically correlates" not in exp["explanation"]   # not the generic filler
    assert "NameError" in exp["why"]
    assert "auto-fixes this only when" in exp["fix_summary"]
    assert "row" in exp["fix_summary"]


def test_generic_fallback_has_no_placeholders():
    exp = explain_finding(_finding("CG-UNKNOWN-RULE"))
    for key in ("explanation", "why", "fix_summary", "fix_code"):
        assert "{fn}" not in exp[key]
        assert "{snippet_clean}" not in exp[key]


def _fake_report(counts):
    total = sum(counts.values())
    top = {
        "title": "Top issue", "line": 1, "rule_id": "CG-S101", "cwe": "CWE-95",
        "where": "f.py:func()", "why": "Because it executes untrusted input.",
        "explanation": "Because it executes untrusted input. More detail.",
        "fix_summary": "Do the safe thing.",
    }
    return {
        "summary": {"counts": {**counts, "total": total}, "bug_probability": 0.5},
        "metrics": {"code_lines": 10, "max_complexity": 1},
        "findings": [top],
        "hotspots": [],
    }


def test_summary_counts_are_per_severity_not_total():
    report = _fake_report({"critical": 1, "high": 5, "medium": 2, "low": 0})
    paras = overall_summary(report)
    what = paras[0]
    assert "1 critical" in what
    assert "5 high" in what
    assert "2 medium" in what
    # the historical bug repeated the grand total (8) for every bucket
    assert "8 critical" not in what
    assert "8 medium" not in what


def test_why_it_matters_uses_the_finding_why_not_random_filler():
    report = _fake_report({"critical": 1, "high": 0, "medium": 0, "low": 0})
    paras = overall_summary(report)
    why_line = next(p for p in paras if p.startswith("WHY IT MATTERS"))
    assert "Because it executes untrusted input" in why_line


def test_analyze_endpoint_summary_counts_match_findings():
    code = (
        "import pickle\n"
        "API_KEY = \"sk-live-9f3c2ab7d84e1f\"\n"
        "\n"
        "def load(blob):\n"
        "    return pickle.loads(blob)\n"
        "\n"
        "def get(cursor, uid):\n"
        "    q = \"SELECT * FROM users WHERE id = \" + uid\n"
        "    cursor.execute(q)\n"
    )
    r = client.post("/api/analyze", json={"code": code, "filename": "bad.py"})
    assert r.status_code == 200
    body = r.json()
    counts = body["summary"]["counts"]
    by_sev = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    for f in body["findings"]:
        by_sev[f["severity"]] += 1
    assert counts["critical"] == by_sev["critical"]
    assert counts["high"] == by_sev["high"]
    assert counts["medium"] == by_sev["medium"]
    assert counts["low"] == by_sev["low"]
    for f in body["findings"]:
        assert "{fn}" not in f["explanation"]
        assert "{fn}" not in f["why"]
        assert "{fn}" not in f["fix_summary"]
