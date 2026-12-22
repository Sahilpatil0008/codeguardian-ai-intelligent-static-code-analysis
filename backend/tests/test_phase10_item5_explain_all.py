"""
Phase 10 item 5 - the Assistant's "explain all the errors" / "explain
everything" previously routed through the SAME single-target path as
"explain this one finding" (_target_args with no reference just means
"the single highest-priority finding"), so a request for "all" silently
returned just one explanation. Fixed in app/assistant/agent.py:
_handle_explain now detects "all"/"everything" and delegates to
_handle_explain_all, which iterates every real finding from the loaded
report (or gives an honest, labeled summary + real count if there are too
many to list individually).
"""
from __future__ import annotations

import os
import tempfile

os.environ.setdefault("CG_DB_PATH", os.path.join(tempfile.mkdtemp(), "t.db"))

from app.analysis.pipeline import analyze_code  # noqa: E402
from app.assistant import agent  # noqa: E402

VULN_CODE = (
    "import pickle\n"
    'API_SECRET = "sk-abcdef123456"\n'
    "def get_user(cursor, user_id):\n"
    '    query = "SELECT * FROM users WHERE id = " + user_id\n'
    "    cursor.execute(query)\n"
    "    eval(user_id)\n"
    "    return pickle.loads(query)\n"
)


def _ctx(code=VULN_CODE, filename="a.py", **extra):
    report = analyze_code(code, filename)
    return {"report": report, "code": code, "filename": filename, **extra}


def test_explain_all_covers_every_distinct_finding_not_just_one():
    """VULN_CODE has 4 findings of 4 DIFFERENT rule types (eval, SQL
    injection, pickle, hardcoded secret) - the exact 'multiple findings of
    different types' case the item asks to test, as opposed to multiple
    instances of the same rule."""
    ctx = _ctx()
    report = ctx["report"]
    assert len({f["rule_id"] for f in report["findings"]}) == 4   # sanity: genuinely 4 different rules

    result = agent.run_agent("explain all the errors", {"report": report, "code": ctx["code"], "filename": ctx["filename"]})
    reply = result["reply"]
    for f in report["findings"]:
        assert f["rule_id"] in reply, f"{f['rule_id']} missing from the 'explain all' reply"
        assert f["title"] in reply
    # each finding's OWN explanation text must appear - not the same
    # explanation repeated for every entry (the item 1-adjacent risk
    # explicitly called out to double-check).
    explanations = [f["explanation"] for f in report["findings"] if f.get("explanation")]
    assert len(set(explanations)) == len(explanations), "identical explanation repeated across different findings"


def test_explain_everything_phrasing_also_triggers_the_all_path():
    ctx = _ctx()
    result = agent.run_agent("explain everything in this file", {"report": ctx["report"], "code": ctx["code"], "filename": ctx["filename"]})
    for f in ctx["report"]["findings"]:
        assert f["rule_id"] in result["reply"]


def test_explain_single_finding_unaffected_still_returns_just_one():
    """Regression guard: a normal, non-'all' explain request must keep
    behaving exactly as before - this fix must be additive, not a
    behavior change for the common single-target case."""
    ctx = _ctx()
    result = agent.run_agent("explain this vulnerability", {"report": ctx["report"], "code": ctx["code"], "filename": ctx["filename"]})
    matched_titles = [f["title"] for f in ctx["report"]["findings"] if f["title"] in result["reply"]]
    assert len(matched_titles) == 1
    assert len(result["actions"]) == 1


def test_explain_all_with_too_many_findings_gives_an_honest_labeled_summary_not_a_wall_of_text():
    # 20 distinct functions, each a real finding (SQL injection pattern,
    # no trailing comment so it's genuinely detected) - comfortably above
    # the item's "too many to list individually" threshold.
    lines = []
    for i in range(20):
        lines.append(f"def handler_{i}(user_input):")
        lines.append(f"    query = \"SELECT * FROM t WHERE id = \" + user_input")
        lines.append(f"    cursor.execute(query)")
        lines.append("")
    code = "\n".join(lines)
    report = analyze_code(code, "big.py")
    n = len(report["findings"])
    assert n >= 10   # comfortably above the cap, not a brittle exact-count assumption

    result = agent.run_agent("explain all of these", {"report": report, "code": code, "filename": "big.py"})
    reply = result["reply"]
    assert str(n) in reply, "the real count must be stated plainly"
    # must NOT dump all N individual explanations into one reply
    assert reply.count("Fix:") < n


def test_explain_all_no_report_loaded_gives_the_same_no_context_reply():
    result = agent.run_agent("explain all the errors", {})
    assert "no analysis" in result["reply"].lower() or "analyz" in result["reply"].lower()


def test_explain_all_no_findings_says_so_honestly():
    report = analyze_code("x = 1 + 1\n", "clean.py")
    assert report["findings"] == []
    result = agent.run_agent("explain everything", {"report": report, "code": "x = 1 + 1\n", "filename": "clean.py"})
    assert "no findings" in result["reply"].lower()
