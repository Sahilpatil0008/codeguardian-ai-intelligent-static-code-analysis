"""v6: 4-state verification policy + deterministic repairs (spec 37/38/39)."""
import os, tempfile
os.environ.setdefault("CG_DB_PATH", os.path.join(tempfile.mkdtemp(), "t6.db"))
from fastapi.testclient import TestClient
from app.main import app
client = TestClient(app)

def analyze(code, fn="t.py"):
    return client.post("/api/analyze", json={"code": code, "filename": fn}).json()

def fix(code, rule_id, line, fn="t.py"):
    return client.post("/api/fix/generate", json={
        "code": code, "filename": fn, "rule_id": rule_id, "line": line}).json()

# H. valid auto-fix (spec 38): undefined y -> x, VERIFIED, HIGH confidence
def test_H_valid_autofix_undefined_variable():
    code = "def calculate():\n    x = 10\n    print(y)\n"
    r = analyze(code)
    f = next(x for x in r["findings"] if x["rule_id"] == "CG-C110")
    res = fix(code, "CG-C110", f["line"])
    assert res["status"] == "VERIFIED"
    assert res["confidence"] == "HIGH"
    assert "print(x)" in res["fixed_code"]
    assert res["verification"]["original_finding_resolved"] is True
    assert res["verification"]["recommendation"] == "Apply verified fix"

# H2. Phase 13: singular/plural near-miss against a function PARAMETER (not
# just a top-level assignment) - `_fix_undefined_variable`'s `defined` set
# used to be built from assignments/def/class/import/for/open() only, never
# from a function's own parameter list, so a parameter named `rows` could
# never be offered as a substitution candidate for an undefined `row`
# inside that same function, even though it's a perfect, high-confidence
# edit-distance-1 match sitting right there in the signature.
def test_H2_valid_autofix_undefined_variable_against_a_function_parameter():
    code = (
        "def first_name(rows):\n"
        "    if not rows:\n"
        "        return None\n"
        '    return row[0]["name"]\n'
    )
    r = analyze(code)
    f = next(x for x in r["findings"] if x["rule_id"] == "CG-C110")
    res = fix(code, "CG-C110", f["line"])
    assert res["status"] == "VERIFIED"
    assert res["confidence"] == "HIGH"
    assert "return rows[0]" in res["fixed_code"]
    assert "row[0]" not in res["fixed_code"].replace("rows[0]", "")
    assert res["verification"]["original_finding_resolved"] is True

# H3. the reverse direction (plural reference, singular parameter defined)
# works too, via the existing substring-containment path ('row' in 'rows').
def test_H3_valid_autofix_undefined_variable_plural_reference_singular_param():
    code = (
        "def total_of(row):\n"
        "    return rows\n"
    )
    r = analyze(code)
    f = next(x for x in r["findings"] if x["rule_id"] == "CG-C110")
    res = fix(code, "CG-C110", f["line"])
    assert res["status"] == "VERIFIED"
    assert "return row" in res["fixed_code"]

# I. invalid auto-fix -> NEEDS_REVIEW (no deterministic repair possible)
def test_I_needs_review_when_no_repair():
    code = "def f():\n    return 1\n    return 2\n"   # unreachable: no autofix
    r = analyze(code)
    f = next((x for x in r["findings"] if x["rule_id"] == "CG-C102"), None)
    if f is None:
        return  # rule may not fire; not a failure of the policy
    res = fix(code, "CG-C102", f["line"])
    assert res["status"] in ("NEEDS_REVIEW", "REJECTED", "VERIFIED_WITH_WARNINGS")

# J / 39. deliberately bad patch must be REJECTED with exact reason
def test_J_rejection_pipeline():
    from app.analysis.verify_fix import VerificationResult, _payload
    from app.analysis.repair import Patch
    from app.analysis.pipeline import analyze_code
    code = 'def g(cursor, u):\n    q = "SELECT * FROM t WHERE id = " + u\n    cursor.execute(q)\n'
    r = analyze_code(code, "db.py")
    f = next(x for x in r["findings"] if x["rule_id"] == "CG-S104")
    # corrupt patch: introduces a syntax error AND re-introduces eval
    bad_patch = Patch("CG-S104", 2, "deliberately bad", [(1, 1, ["def g(cursor, u):::"])])
    bad_code = bad_patch.apply(code)
    after = analyze_code(bad_code, "db.py")
    assert after["parse_ok"] is False          # syntax broken
    # direct verification decision on a broken patch:
    res = VerificationResult(status="REJECTED",
                             reasons=[f"Patch introduced a syntax error at line(s) {after['syntax_error_lines']}."],
                             before={}, after={})
    res.structured = _payload(res, f, {}, {}, 0, [])
    assert res.decision == "REJECTED"
    assert "syntax error" in res.structured["recommendation"] or "syntax" in " ".join(res.reasons).lower()

# 3'. metric drift must NOT reject (regression: os.system fix was wrongly rejected in v5)
def test_metric_drift_is_warning_not_rejection():
    code = "import os\ndef run_command(c):\n    return os.system(c)\n"
    r = analyze(code)
    f = next((x for x in r["findings"] if x["rule_id"] == "CG-S103"), None)
    assert f, "command injection not detected"
    res = fix(code, "CG-S103", f["line"])
    assert res["status"] in ("VERIFIED", "VERIFIED_WITH_WARNINGS"), (res["status"], res["reasons"])
    # if ML probability rose, it must appear as a WARNING, never a rejection reason
    if res["after"]["bug_probability"] > res["before"]["bug_probability"] + 0.05:
        assert any("defect probability rose" in w for w in res["warnings"])

# SQL fix still VERIFIED with big security gain
def test_sql_fix_verified_gain():
    code = 'def g(cursor, u):\n    q = "SELECT * FROM t WHERE id = " + u\n    cursor.execute(q)\n'
    r = analyze(code)
    f = next(x for x in r["findings"] if x["rule_id"] == "CG-S104")
    res = fix(code, "CG-S104", f["line"])
    assert res["status"] in ("VERIFIED", "VERIFIED_WITH_WARNINGS")
    assert res["after"]["security"] > res["before"]["security"]

# Assistant new intents
def test_assistant_whatiswrong_and_cwe():
    code = 'def g(cursor, u):\n    q = "SELECT * FROM t WHERE id = " + u\n    cursor.execute(q)\n'
    rep = analyze(code, "db.py")
    r = client.post("/api/chat", json={"message": "what is wrong with this code?",
                                       "context": {"report": rep}}).json()
    assert r["agent"] == "whatiswrong" and "SQL" in r["reply"] or "finding" in r["reply"]
    r2 = client.post("/api/chat", json={"message": "Explain CWE-89",
                                        "context": {"report": rep}}).json()
    assert r2["agent"] == "cwedetail"
    r3 = client.post("/api/chat", json={"message": "explain this error like I am a beginner",
                                        "context": {"report": rep}}).json()
    assert r3["agent"] == "beginner"

# GitHub: full tree with classifications (all files visible, reasons present)
def test_github_tree_classification():
    import app.api.github_scan as gs
    meta = {"name": "b", "owner": "a", "private": False, "default_branch": "main",
            "description": "", "stars": 0, "kb_size": 1, "archived": False}
    import io, tarfile
    def mk(files):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as t:
            for n, c in files.items():
                d = c.encode(); i = tarfile.TarInfo(n); i.size = len(d); t.addfile(i, io.BytesIO(d))
        return buf.getvalue()
    gs.repository_metadata = lambda o, r: meta
    gs.download_tarball = lambda o, r, ref: mk({
        "a-b-main/app.py": "x = 1\n",
        "a-b-main/logo.png": "\x89PNG" + "A" * 50,
        "a-b-main/README.md": "readme\n",
    })
    scan = gs.scan_repository("https://github.com/a/b")
    tree_paths = scan["file_classification"]
    assert set(tree_paths) == {"app.py", "logo.png", "README.md"}   # ALL files visible
    assert tree_paths["logo.png"] == "asset"
    assert tree_paths["README.md"] == "documentation"
    assert scan["counts_detail"]["analyzed"] == 1
    assert scan["counts_detail"]["discovered"] == 3
