"""
Phase 10 item 1 - regression tests for the real root cause behind "every
row in the findings list shows the identical location regardless of which
row it is" + "Auto-Fix All reports 0 fixed / 1 need review against
thousands of findings".

ROOT CAUSE (confirmed by direct reproduction, not guessed): NOT the
virtualized Issues.jsx list (that code was read and is correct - see the
matching frontend regression test in Issues.test.jsx, which proves it with
1,200 synthetic rows sampled deep into the scrolled range). The actual bug
is in `app/analysis/security_rules.py::_rule_sql` (rule CG-S104): its
"taint-lite" tracking kept `tainted_vars: dict[str, int]` keyed by VARIABLE
NAME ONLY, mapping to the single LAST assignment line seen for that name.
Any file with two or more functions that happen to reuse a generic local
name for their SQL string (e.g. "query", "sql", "cmd" - an extremely common
real-world pattern) had every earlier assignment's line silently
overwritten by the last one, so every `execute(<that name>)` call anywhere
in the file/chunk reported the SAME single line - the last assignment's
line, not its own. At real-world scale (thousands of same-named vars
across a huge file) this collapses THOUSANDS of distinct findings onto a
literal handful of lines (one per chunk, since large_file.py's 20,000-line
chunking resets `_rule_sql`'s walk per chunk).

This also fully explains the Auto-Fix-All symptom without a second bug:
`routes.py::fix_all` dedupes attempted findings by `(rule_id, line)`. When
thousands of DISTINCT findings all reported the SAME (rule_id, line), the
very first attempt legitimately consumed that one key, and every
subsequent "different" finding was (correctly, GIVEN the bad input)
filtered out as "already attempted" - producing exactly the reported
"0 fixed, 1 need review" against a large finding count. Fix-all's own
dedup logic was never wrong; it was being fed systematically-colliding
line numbers.

Fix: `tainted_vars` is now `dict[str, list[int]]` (every assignment line,
not just the last), and each `execute()` call binds to the NEAREST
PRECEDING same-named assignment (by line), not a shared global one.
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.analysis.security_rules import _rule_sql
from app.core.ast_parser import parse_code
from app.main import app


def _generate_source(n: int) -> str:
    """n functions, EACH using the same generic variable name "query" for
    its tainted SQL string - the exact pattern that collapsed before the
    fix. Distinct per-function suffixes in the SQL text make it possible to
    also assert the file is semantically what we think it is, independent
    of the bug under test."""
    lines = []
    for i in range(n):
        lines.append(f"def handler_{i}(user_input):")
        lines.append(f"    query = \"SELECT * FROM t WHERE id = \" + user_input  # row {i}")
        lines.append("    cursor.execute(query)")
        lines.append("    return query")
        lines.append("")
    return "\n".join(lines)


def test_tiny_two_function_case_no_longer_collapses():
    """The smallest possible reproduction - two functions, same var name,
    no chunking involved at all. Before the fix both findings reported the
    SECOND function's assignment line; each must now report its own."""
    code = (
        "def handler_a(user_input):\n"
        "    query = \"SELECT * FROM t WHERE id = \" + user_input\n"
        "    cursor.execute(query)\n"
        "\n"
        "def handler_b(user_input):\n"
        "    query = \"SELECT * FROM users WHERE name = \" + user_input\n"
        "    cursor.execute(query)\n"
    )
    result = parse_code(code)
    findings = _rule_sql(result)
    assert len(findings) == 2
    lines = sorted(f.line for f in findings)
    assert lines == [2, 6], f"expected each finding at its OWN assignment line, got {lines}"


def test_rule_sql_distinct_lines_at_scale_1000():
    """1000 functions sharing the variable name "query" - every finding
    must report its own distinct, correct line. Directly regression-tests
    the reported symptom at a scale close to the user's real 7,555-finding
    case, without needing the full 100k-line chunked pipeline for speed."""
    n = 1000
    code = _generate_source(n)
    result = parse_code(code)
    findings = _rule_sql(result)
    assert len(findings) == n, f"expected {n} findings (one per function), got {len(findings)}"
    found_lines = [f.line for f in findings]
    assert len(set(found_lines)) == n, (
        f"expected {n} DISTINCT lines, got only {len(set(found_lines))} distinct values - "
        f"this is the exact collapse bug if it regresses"
    )
    # Each finding's line must be the ASSIGNMENT line of its OWN function,
    # not merely "some distinct value" - _generate_source emits 5 lines per
    # function (def/query/execute/return/blank), so handler_i's
    # "query = ..." line is 5*i + 2 (1-indexed source).
    for i, f in enumerate(sorted(findings, key=lambda f: f.line)):
        assert f.line == 5 * i + 2, f"finding {i} expected at line {5*i+2}, got {f.line}"


def test_rule_sql_distinct_variable_names_with_prefix_collisions():
    """A second, distinct bug found while screenshotting item 1's fix: the
    taint-lite match used plain substring containment (`var in text`), so
    a variable name that is a PREFIX of another ("query_1" vs "query_10",
    "query_11", ... "query_19") falsely matched and collapsed all of
    them onto "query_1"'s own line - the same observable symptom as item
    1's original bug (many findings reporting one shared wrong line), but
    a different root cause (string containment instead of a word-boundary
    match), only visible when functions use distinct-but-prefix-colliding
    variable names rather than one name reused everywhere. Fixed by
    switching to a word-boundary regex."""
    lines = []
    for i in range(20):
        lines.append(f"def unsafe_query_{i}(user_input):")
        lines.append(f"    query_{i} = \"SELECT * FROM t WHERE id = \" + user_input")
        lines.append("    cursor.execute(query_" + str(i) + ")")
        lines.append(f"    return query_{i}")
        lines.append("")
    code = "\n".join(lines)
    result = parse_code(code)
    findings = _rule_sql(result)
    assert len(findings) == 20
    found_lines = sorted(f.line for f in findings)
    assert found_lines == [5 * i + 2 for i in range(20)]


def test_rule_sql_distinct_lines_at_scale_2000():
    """Same assertion at double the scale, to prove this isn't a
    coincidental pass at one specific size (e.g. an off-by-one that only
    happens to work out at n=1000)."""
    n = 2000
    code = _generate_source(n)
    result = parse_code(code)
    findings = _rule_sql(result)
    assert len(findings) == n
    found_lines = [f.line for f in findings]
    assert len(set(found_lines)) == n


def test_rule_sql_two_different_var_names_both_reported():
    """A secondary bug in the same function: the "external input, no
    execute() call" branch only ever emitted ONE finding for the whole
    file (`list(tainted_vars.items())[:1]`), silently dropping every other
    DISTINCT tainted variable name. Two different dangerous variable names
    must each be reported."""
    code = (
        "def a():\n"
        "    user_id = input('id: ')\n"
        "    query = \"SELECT * FROM t WHERE id = \" + user_id\n"
        "\n"
        "def b():\n"
        "    user_name = input('name: ')\n"
        "    sql = \"SELECT * FROM t WHERE name = \" + user_name\n"
    )
    result = parse_code(code)
    findings = _rule_sql(result)
    assert len(findings) == 2, f"expected one finding per distinct tainted variable name, got {len(findings)}"
    lines = sorted(f.line for f in findings)
    assert lines == [3, 7]


def test_large_file_chunked_report_has_distinct_where_at_scale():
    """End-to-end through the real large-file chunked pipeline (the exact
    code path the user's 100k-line report went through), at a size that
    exercises multiple 20,000-line chunks. Every finding's `where` must be
    distinct and must name the function that actually contains it."""
    from app.analysis.large_file import analyze_large_file_chunked
    from app.ml.predictor import Predictor

    n = 5000   # spans multiple CHUNK_LINES=20_000 boundaries at 5 lines/function
    code = _generate_source(n)
    predictor = Predictor()
    report = analyze_large_file_chunked(code, "big.py", predictor, "python")
    findings = report["findings"]
    assert len(findings) == n
    wheres = [f["where"] for f in findings]
    assert len(set(wheres)) == n, (
        f"expected {n} distinct 'where' values, got only {len(set(wheres))} - "
        f"the exact 'every row shows the same location' symptom if this regresses"
    )
    # Spot-check specific rows across the whole range, including deep into
    # later chunks - the bug only ever manifested per-chunk, so a check
    # confined to chunk 0 alone would have missed it. _generate_source
    # emits 5 lines per function, so handler_i's assignment is at 5*i + 2.
    by_line = {f["line"]: f["where"] for f in findings}
    assert by_line[2] == "big.py:handler_0()"
    assert by_line[5 * 2500 + 2] == "big.py:handler_2500()"
    assert by_line[5 * (n - 1) + 2] == f"big.py:handler_{n - 1}()"


def test_fix_all_iterates_past_the_first_attempt_not_stuck_on_one_shared_key():
    """Before the fix: routes.py's fix_all dedupes attempted findings by
    (rule_id, line); since every CG-S104 finding in a file with repeated
    variable names reported the SAME line, the loop consumed that one key
    on attempt 1 and then had NOTHING left to attempt - reproducing the
    reported "complete - 0 fixed, 1 need review" against a large finding
    count. This proves fix_all now actually attempts as many DISTINCT
    findings as it's asked for (max_fixes), not a fixed subset of 1."""
    client = TestClient(app)
    n = 60
    code = _generate_source(n)
    resp = client.post("/api/fix/all", json={
        "code": code, "filename": "mid.py", "language": "python", "max_fixes": 25,
    })
    assert resp.status_code == 200
    data = resp.json()
    results = data["results"]
    # Must have attempted 25 DIFFERENT findings (one per max_fixes slot),
    # not immediately run out of candidates after the first.
    assert len(results) == 25
    attempted_lines = [r["line"] for r in results if r.get("rule_id") == "CG-S104"]
    assert len(set(attempted_lines)) == len(attempted_lines), (
        "fix_all re-attempted / collapsed onto a shared line instead of "
        "processing distinct findings"
    )
    assert len(attempted_lines) == 25
