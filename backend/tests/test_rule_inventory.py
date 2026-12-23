"""
Locks in the real rule counts (security_rules.py has 18 checks, rules_c.py
12, rules_js.py 9, rules_cpp.py 5, rules_correctness.py 10 = 55 total -
rules_correctness.py grew from 6 to 10 in Phase 1, Part 2: unguarded
int()/float() on input(), unchecked math.sqrt()/math.log(), unused imports,
unused variables; rules_c.py grew from 11 to 12 in Phase 4: C-B203 unchecked
malloc/calloc/realloc return value, added alongside its deterministic fix
generator; rules_cpp.py is new in Phase 15: CPP-B301..CPP-B305 (new/delete
mismatches, raw owning pointers, catch-by-value, iterator invalidation) on
top of every rules_c.py check it reuses, which stay counted under "c" since
they're the identical rule, not a cpp duplicate). If someone adds or removes
a rule, this test's failure is the signal to update docs - not the other way
around (no hand-maintained count should ever need editing once a generator
exists).
"""
from fastapi.testclient import TestClient
from app.analysis.rule_inventory import collect_rules
from app.main import app

client = TestClient(app)


def test_rules_endpoint_matches_collect_rules():
    r = client.get("/api/rules")
    assert r.status_code == 200
    body = r.json()["rules"]
    assert len(body) == len(collect_rules())
    assert {row["id"] for row in body} == {row["id"] for row in collect_rules()}


def test_collects_the_real_known_rule_count():
    rows = collect_rules()
    ids = {r["id"] for r in rows}
    assert len(ids) == 55, f"expected 55 distinct rule ids, got {len(ids)}: {sorted(ids)}"


def test_every_row_has_the_required_fields():
    rows = collect_rules()
    assert rows, "collect_rules() returned nothing"
    for r in rows:
        assert r["id"], r
        assert r["language"] in ("python", "javascript", "c", "cpp"), r
        assert r["severity"] in ("critical", "high", "medium", "low"), r
        assert r["category"], r
        # cwe is None for a handful of quality/bug rules that genuinely have none - never fabricated


def test_per_file_rule_id_counts_match_the_audited_numbers():
    rows = collect_rules()
    py_ids = {r["id"] for r in rows if r["language"] == "python"}
    c_ids = {r["id"] for r in rows if r["language"] == "c"}
    js_ids = {r["id"] for r in rows if r["language"] == "javascript"}
    cpp_ids = {r["id"] for r in rows if r["language"] == "cpp"}
    # security_rules.py (18) + rules_correctness.py (10) + py_scope.py's
    # CG-C110 (1), all language="python"
    assert len(py_ids) == 18 + 10 + 1
    assert len(c_ids) == 12
    assert len(js_ids) == 9
    assert len(cpp_ids) == 5


def test_a_rule_with_a_context_dependent_severity_keeps_every_real_variant():
    """CG-B201's severity is `"high" if not has_handler else ("medium" if swallow else "low")`
    - a real rule with three real severities depending on the code it's
    checking, not three separate rules and not one arbitrarily-picked value."""
    rows = collect_rules()
    b201_severities = {r["severity"] for r in rows if r["id"] == "CG-B201"}
    assert b201_severities == {"high", "medium", "low"}
