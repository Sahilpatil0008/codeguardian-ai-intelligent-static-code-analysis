"""v2 platform tests: repair agent, verification, quality, chat, runner, history, SARIF."""
import os
import tempfile

# isolated DB for tests
os.environ["CG_DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

client = TestClient(app)


# ------------------------------------------------------------- quality/risk

def test_quality_and_risk_in_report():
    r = client.post("/api/analyze", json={"code": "def add(a, b):\n    return a + b\n"})
    body = r.json()
    assert body["quality"]["score"] >= 0
    assert set(body["quality"]["dimensions"]) == {
        "maintainability", "complexity", "security", "reliability", "documentation"}
    assert body["quality"]["formula"]["overall"]
    assert body["risk"]["overall_score"] >= 0
    assert "Overall =" in body["risk"]["formula"]


def test_priority_ranking():
    code = (
        "import pickle\n"
        "def f(blob, items=[]):\n"
        "    x = pickle.loads(blob)\n"
        "    items.append(x)\n"
        "    return items\n"
    )
    r = client.post("/api/analyze", json={"code": code})
    findings = r.json()["findings"]
    assert all("priority" in f for f in findings)
    priorities = [f["priority"] for f in findings]
    assert priorities == sorted(priorities, reverse=True)


# ------------------------------------------------------------- repair + verify

SQL_VULN = (
    "def get_user(cursor, user_id):\n"
    '    query = "SELECT * FROM users WHERE id = " + user_id\n'
    "    cursor.execute(query)\n"
    "    return cursor.fetchone()\n"
)

def test_fix_generate_sql_injection_verified():
    r = client.post("/api/analyze", json={"code": SQL_VULN, "filename": "db.py"})
    sqli = next(f for f in r.json()["findings"] if f["rule_id"] == "CG-S104")
    fix = client.post("/api/fix/generate", json={
        "code": SQL_VULN, "filename": "db.py", "rule_id": "CG-S104", "line": sqli["line"]})
    assert fix.status_code == 200
    body = fix.json()
    assert body["decision"] == "VERIFIED", body["reasons"]
    assert "cursor.execute(query, (user_id,))" in body["fixed_code"]
    assert body["after"]["security"] > body["before"]["security"]
    assert body["after"]["findings"] < body["before"]["findings"]
    assert body["changed_lines"] >= 1


def test_fix_mutable_default_verified():
    code = "def add_item(item, items=[]):\n    items.append(item)\n    return items\n"
    r = client.post("/api/analyze", json={"code": code})
    f = next(x for x in r.json()["findings"] if x["rule_id"] == "CG-B202")
    fix = client.post("/api/fix/generate", json={
        "code": code, "filename": "m.py", "rule_id": "CG-B202", "line": f["line"]})
    body = fix.json()
    assert body["decision"] == "VERIFIED", body["reasons"]
    assert "items is None" in body["fixed_code"]


def test_fix_eval_verified():
    code = "def run(expr):\n    return eval(expr)\n"
    r = client.post("/api/analyze", json={"code": code})
    f = r.json()["findings"][0]
    fix = client.post("/api/fix/generate", json={
        "code": code, "filename": "e.py", "rule_id": "CG-S101", "line": f["line"]})
    body = fix.json()
    assert body["decision"] == "VERIFIED", body["reasons"]
    assert "literal_eval" in body["fixed_code"]


def test_fix_eval_assignment_form_preserves_variable_name():
    """Regression: the eval fix used to always rename the target to `value`
    regardless of the original variable - `result = eval(x)` followed by
    `return result` turned into an undefined-variable NameError once
    `result` was renamed. Must now preserve the original name."""
    code = "def run_report(expression):\n    result = eval(expression)\n    return result\n"
    r = client.post("/api/analyze", json={"code": code})
    f = next(x for x in r.json()["findings"] if x["rule_id"] == "CG-S101")
    fix = client.post("/api/fix/generate", json={
        "code": code, "filename": "e.py", "rule_id": "CG-S101", "line": f["line"]})
    body = fix.json()
    assert body["decision"] == "VERIFIED", body["reasons"]
    assert "result = ast.literal_eval(expression)" in body["fixed_code"]
    assert "return result" in body["fixed_code"]
    # the fixed code must actually be free of undefined-variable findings
    assert not any("Undefined variable" in title for title in body["verification"]["new_findings"])


def test_fix_c_strcpy_argument_order():
    """Regression: an earlier version inserted the size argument as the
    2nd parameter (strncpy(dst, n, src)) instead of the 3rd
    (strncpy(dst, src, n)) - wrong signature, would not compile."""
    from app.analysis.repair import generate_patch
    code = (
        "void greet(char *name) {\n"
        "    char greeting[32];\n"
        "    strcpy(greeting, \"hello \");\n"
        "    printf(\"%s\", greeting);\n"
        "}\n"
    )
    patch = generate_patch(code, "c", {"rule_id": "C-S102", "line": 3, "snippet": "strcpy(greeting, \"hello \");"})
    assert patch is not None
    fixed = patch.apply(code)
    assert 'strncpy(greeting, "hello ", sizeof(greeting) - 1);' in fixed


def test_fix_c_gets_verified():
    code = (
        "#include <stdio.h>\n"
        "int main(void) {\n"
        "    char name[64];\n"
        "    gets(name);\n"
        "    printf(\"%s\", name);\n"
        "    return 0;\n"
        "}\n"
    )
    r = client.post("/api/analyze", json={"code": code, "filename": "m.c"})
    f = next(x for x in r.json()["findings"] if x["rule_id"] == "C-S101")
    fix = client.post("/api/fix/generate", json={
        "code": code, "filename": "m.c", "rule_id": "C-S101", "line": f["line"]})
    body = fix.json()
    assert body["decision"] == "VERIFIED", body["reasons"]
    assert "fgets" in body["fixed_code"]


def test_fix_verify_endpoint():
    r = client.post("/api/fix/verify", json={
        "code": SQL_VULN, "filename": "db.py", "rule_id": "CG-S104", "line": 2})
    assert r.status_code == 200
    assert r.json()["decision"] in ("VERIFIED", "REJECTED")


def test_fix_not_found():
    r = client.post("/api/fix/generate", json={
        "code": "x = 1\n", "filename": "a.py", "rule_id": "CG-S101", "line": 1})
    assert r.status_code == 404


# ------------------------------------------------------------- chat

def test_chat_security_agent():
    r = client.post("/api/chat", json={
        "message": "find all vulnerabilities",
        "context": {"report": _report(SQL_VULN, "db.py"), "code": SQL_VULN}})
    body = r.json()
    assert body["agent"] == "security"
    assert "security finding" in body["reply"].lower()


def test_chat_risk_agent():
    report = _report(SQL_VULN, "db.py")
    r = client.post("/api/chat", json={"message": "why is my security score low?",
                                       "context": {"report": report}})
    body = r.json()
    assert body["agent"] == "risk"
    assert "Overall" in body["reply"] or "formula" in body["reply"].lower()


def test_chat_repair_agent_verified():
    report = _report(SQL_VULN, "db.py")
    r = client.post("/api/chat", json={"message": "fix the sql injection",
                                       "context": {"report": report, "code": SQL_VULN,
                                                   "filename": "db.py"}})
    body = r.json()
    assert body["agent"] == "repair"
    assert "VERIFIED" in body["reply"] or "REJECTED" in body["reply"]


def test_chat_no_context():
    r = client.post("/api/chat", json={"message": "why is this risky?"})
    assert r.status_code == 200
    assert "analyze" in r.json()["reply"].lower()


def _report(code, filename):
    r = client.post("/api/analyze", json={"code": code, "filename": filename})
    return r.json()


# ------------------------------------------------------------- runner

def test_run_code_success():
    r = client.post("/api/code/run", json={"code": "print('Hello World')\nprint(6 * 7)\n"})
    body = r.json()
    assert body["ok"] is True
    assert "Hello World" in body["stdout"]
    assert "42" in body["stdout"]
    assert body["exit_code"] == 0
    assert body["duration_s"] < 5
    assert body["memory_mb"] > 0


def test_run_code_runtime_error_with_explain():
    r = client.post("/api/code/run", json={"code": "x = undefined_var\n"})
    body = r.json()
    assert body["ok"] is False
    assert body["error"]["type"] == "NameError"
    assert body["error"]["line"] == 1


def test_run_code_blocks_dangerous():
    for evil in [
        "import subprocess\nsubprocess.run(['ls'])",
        "import socket\ns = socket.socket()",
        "eval('1+1')",
        "import os\nos.system('echo hi')",
    ]:
        r = client.post("/api/code/run", json={"code": evil})
        body = r.json()
        assert body["blocked"] is True, evil
        assert body["reasons"]


def test_run_code_timeout():
    r = client.post("/api/code/run", json={"code": "while True:\n    pass\n", "timeout": 3})
    body = r.json()
    assert body["ok"] is False
    assert "limit" in " ".join(body["reasons"]).lower() or body["exit_code"] is None


# ------------------------------------------------------------- autocomplete

def test_autocomplete_keywords_and_snippets():
    r = client.post("/api/autocomplete", json={"code": "pri", "cursor": 3})
    labels = [s["label"] for s in r.json()["suggestions"]]
    assert "print" in labels

    r = client.post("/api/autocomplete", json={"code": "def calc_", "cursor": 9})
    assert any(s["kind"] == "snippet" for s in r.json()["suggestions"])


def test_autocomplete_file_symbols():
    code = "def process_payment(order):\n    return order\n\npro"
    r = client.post("/api/autocomplete", json={"code": code, "cursor": len(code)})
    labels = [s["label"] for s in r.json()["suggestions"]]
    assert "process_payment" in labels


# ------------------------------------------------------------- history

def test_history_records_scans():
    client.post("/api/analyze", json={"code": "x = 1\n"})
    r = client.get("/api/history")
    body = r.json()
    assert body["history"], "history should not be empty"
    entry = body["history"][0]
    assert {"security_score", "quality_score", "risk_level", "counts"} <= set(entry)


# ------------------------------------------------------------- SARIF

def test_sarif_export():
    report = _report(SQL_VULN, "db.py")
    r = client.post("/api/export/sarif", json={"report": report})
    assert r.status_code == 200
    sarif = r.json()
    assert sarif["version"] == "2.1.0"
    assert sarif["runs"][0]["tool"]["driver"]["name"] == "CodeGuardian AI"
    results = sarif["runs"][0]["results"]
    assert results
    assert any(res["ruleId"] == "CG-S104" for res in results)
    assert results[0]["locations"][0]["physicalLocation"]["region"]["startLine"] >= 1


def test_sarif_export_uses_per_finding_file_for_multi_file_reports():
    """Repo-wide exports flatten findings from many files into one list -
    each result's artifactLocation must point at ITS OWN file, not a single
    top-level filename shared by every finding (that would mislabel every
    finding except the first file's)."""
    findings = [
        {"rule_id": "CG-S101", "severity": "critical", "title": "eval", "line": 3, "file": "a/one.py"},
        {"rule_id": "CG-S104", "severity": "high", "title": "sql", "line": 7, "file": "b/two.py"},
    ]
    r = client.post("/api/export/sarif", json={"report": {"filename": "repo-name", "findings": findings}})
    assert r.status_code == 200
    results = r.json()["runs"][0]["results"]
    uris = {res["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] for res in results}
    assert uris == {"a/one.py", "b/two.py"}


# ------------------------------------------------------------- model comparison

def test_model_info_contains_comparison():
    r = client.get("/api/model/info")
    body = r.json()
    assert body["comparison"] is not None
    models = {m["model"] for m in body["comparison"]["results"]}
    assert {"Logistic Regression", "Random Forest", "XGBoost"} == models


# ------------------------------------------------------------- redaction

def test_secret_redaction():
    from app.core.redact import redact_secrets
    text = 'API_KEY = "sk_live_9f3c2ab7d84e1fa9"\nprint("hi")\n'
    out, count = redact_secrets(text)
    assert count >= 1
    assert "sk_live_9f3c2ab7d84e1fa9" not in out
    assert "***REDACTED***" in out


# ------------------------------------------------- v4 reliability regressions

def test_structured_ai_summary():
    code = ('def get_user(cursor, user_id):\n'
            '    query = "SELECT * FROM users WHERE id = " + user_id\n'
            '    cursor.execute(query)\n')
    r = client.post("/api/analyze", json={"code": code, "filename": "db.py"})
    paras = r.json()["summary"]["ai_summary"]
    joined = "\n".join(paras)
    # v6 contract: 4 questions (spec §14)
    for section in ("WHAT IS WRONG", "WHY IT MATTERS", "WHAT TO DO"):
        assert section in joined, section
    assert "SQL" in joined  # actual finding, not generic prose
    # clean-code variant must be honest, not template fluff
    clean = client.post("/api/analyze", json={"code": "def add(a, b):\n    return a + b\n"})
    cj = "\n".join(clean.json()["summary"]["ai_summary"])
    assert "No security or correctness issues" in cj and "does not prove" in cj


def test_source_hash_in_report():
    r = client.post("/api/analyze", json={"code": "x = 1\n"})
    body = r.json()
    assert body["source_hash"] and len(body["source_hash"]) == 16
    assert body["model"]["model_version"]


def test_runner_infinite_loop_reason():
    r = client.post("/api/code/run", json={"code": "while True:\n    pass\n", "timeout": 3})
    body = r.json()
    assert body["ok"] is False
    assert body.get("reasons") or body["exit_code"] is None  # never a silent failure


def test_assistant_fix_this_uses_selected_finding():
    code = ('import os\n'
            'def run_command(c):\n    return os.system(c)\n\n'
            'def g(cursor, u):\n    q = "SELECT * FROM t WHERE id = " + u\n    cursor.execute(q)\n')
    report = client.post("/api/analyze", json={"code": code, "filename": "m.py"}).json()
    selected = next(f for f in report["findings"] if f["rule_id"] == "CG-S103")
    r = client.post("/api/chat", json={
        "message": "fix this",
        "context": {"report": report, "code": code, "filename": "m.py", "selectedFinding": selected}})
    body = r.json()
    assert body["agent"] == "repair"
    assert "shell command injection" in body["reply"].lower()  # targeted the SELECTED finding (verification may legitimately reject)


# ------------------------------------------------- v11: auto-fix all

def test_fix_all_chains_verified_patches():
    code = ('import os\n\n'
            'def get_user(cursor, user_id):\n'
            '    query = "SELECT * FROM users WHERE id = " + user_id\n'
            '    cursor.execute(query)\n'
            '    return query\n\n'
            'def calc():\n'
            '    price = 100\n'
            '    total = price * 5\n'
            '    return total\n')
    r = client.post("/api/fix/all", json={"code": code, "filename": "app.py"})
    b = r.json()
    assert b["success"] is True
    assert b["fixed"] >= 1
    assert b["after"]["security"] > b["before"]["security"]
    assert b["after"]["findings"] < b["before"]["findings"]
    # no duplicate execute in the chained patch
    assert b["fixed_code"].count("cursor.execute") == 1
    # unfixable findings reported, not silently dropped
    statuses = {x["status"] for x in b["results"]}
    assert any(s in ("VERIFIED", "VERIFIED_WITH_WARNINGS") for s in statuses)


def test_fix_all_survives_line_shifting_patches():
    """Regression: fix/all used to compute the findings list and line
    numbers ONCE upfront (and verify every subsequent patch against a
    stale, never-updated scope_code). The eval fix inserts an extra line
    (`import ast`), shifting every finding below it - with the bug, every
    fix after the first eval fix targeted the WRONG line in the
    already-patched code and silently failed (NEEDS_REVIEW), even though
    each one is independently verified-working. A file with an eval fix
    BEFORE several other independently-fixable findings must still resolve
    nearly all of them."""
    code = (
        'import pickle\n'
        'import requests\n\n'
        'API_SECRET = "sk-live-9f3c2ab7d84e1f"\n\n'
        'def run_report(expression):\n'
        '    result = eval(expression)\n'
        '    return result\n\n'
        'def load_session(blob):\n'
        '    session = pickle.loads(blob)\n'
        '    return session\n\n'
        'def sync_profile(url, profile):\n'
        '    resp = requests.get(url, verify=False)\n'
        '    return resp.json()\n'
    )
    r = client.post("/api/fix/all", json={"code": code, "filename": "app.py"})
    b = r.json()
    assert b["success"] is True
    # before this fix: only the FIRST finding (eval, before any line shift)
    # ever verified; everything below it silently failed once the eval fix
    # shifted their line numbers.
    assert b["fixed"] >= 3, f"expected eval+pickle+verify=False all fixed, got: {b['results']}"
    assert b["after"]["security"] > b["before"]["security"] + 50
    # each line-shifting patch must still target real code, not garbage -
    # the fixed source must still parse
    import ast as _ast
    _ast.parse(b["fixed_code"])


def test_fix_all_clean_code():
    r = client.post("/api/fix/all", json={"code": "def add(a, b):\n    return a + b\n"})
    b = r.json()
    assert b["fixed"] == 0 and b["results"] == [] and b["fixed_code"] is None


def test_fix_all_reports_overlapping_patches():
    """Two findings whose deterministic patches touch the same original line
    (CG-B202's mutable-default fix spans lines 1-2; CG-S101's eval fix is at
    line 2) must be surfaced as overlapping - informational, not a reason to
    skip them (the iterative loop still re-analyzes fresh each time and can
    resolve both), but the batch result must say so explicitly rather than
    silently hiding the risk."""
    code = "def f(items=[]):\n    x = eval(input())\n    return items\n"
    r = client.post("/api/fix/all", json={"code": code, "filename": "a.py"})
    b = r.json()
    assert b["overlap_groups"], "expected at least one reported overlap group"
    overlapped_ids = {g["findingId"] for g in b["overlap_groups"]}
    assert "CG-B202:1" in overlapped_ids
    flagged = [row for row in b["results"] if row.get("overlaps_with_another_fix")]
    assert any(row["rule_id"] == "CG-B202" for row in flagged)
    # the OTHER (non-conflicting-winner) finding must not be flagged
    assert not any(row["rule_id"] == "CG-S101" and row.get("overlaps_with_another_fix") for row in b["results"])


def test_fix_all_no_overlaps_for_independent_findings():
    code = "import pickle\nx = pickle.loads(data)\ny = eval(other)\n"
    r = client.post("/api/fix/all", json={"code": code, "filename": "a.py"})
    b = r.json()
    assert b["overlap_groups"] == []
    assert not any(row.get("overlaps_with_another_fix") for row in b["results"])
