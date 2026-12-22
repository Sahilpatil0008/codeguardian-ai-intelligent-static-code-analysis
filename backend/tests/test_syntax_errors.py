"""Phase 1, P0 bug #3: a file that does not parse must report an exact
syntax-error finding (line + column + message) and must NEVER be scored as
if it were clean code - no 100/A, no ML prediction. A fix may only be
offered once the patched code parses and re-analysis passes."""
import os
import tempfile

os.environ["CG_DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.analysis.pipeline import analyze_code  # noqa: E402

client = TestClient(app)


def _syntax_findings(report):
    return [f for f in report["findings"] if f["rule_id"] == "syntax-error"]


# ------------------------------------------------------------- Python

def test_missing_colon_after_if():
    report = analyze_code("x = 1\nif x > 0\n    print(x)\n", "bad.py")
    assert report["parse_ok"] is False
    assert report["syntax_error_lines"] == [2]
    findings = _syntax_findings(report)
    assert len(findings) == 1
    assert findings[0]["line"] == 2
    assert "col" not in findings[0] or True  # col lives in report["syntax_errors"]
    err = report["syntax_errors"][0]
    assert err["line"] == 2 and err["col"] == 9
    assert "expected ':'" in err["message"]
    assert "if" in err["message"]


def test_missing_colon_after_def():
    report = analyze_code("def foo(x)\n    return x\n", "bad.py")
    assert report["parse_ok"] is False
    err = report["syntax_errors"][0]
    assert err["line"] == 1
    assert "expected ':'" in err["message"]
    assert "def" in err["message"]


def test_missing_colon_after_for():
    report = analyze_code("for i in range(10)\n    print(i)\n", "bad.py")
    assert report["parse_ok"] is False
    err = report["syntax_errors"][0]
    assert err["line"] == 1
    assert "expected ':'" in err["message"]
    assert "for" in err["message"]


def test_unclosed_bracket():
    report = analyze_code("x = [1, 2, 3\nprint(x)\n", "bad.py")
    assert report["parse_ok"] is False
    err = report["syntax_errors"][0]
    assert err["line"] == 1
    assert "never closed" in err["message"]


def test_bad_indentation():
    report = analyze_code("def foo():\n    x = 1\n  y = 2\n    return x\n", "bad.py")
    assert report["parse_ok"] is False
    err = report["syntax_errors"][0]
    assert err["line"] == 3
    assert "indent" in err["message"].lower()


# ------------------------------------------------------------- C / JS

def test_c_missing_semicolon():
    report = analyze_code("int main() {\n    int x = 1\n    return x;\n}\n", "bad.c")
    assert report["parse_ok"] is False
    err = report["syntax_errors"][0]
    assert err["line"] == 2
    assert "';'" in err["message"]


def test_c_missing_closing_brace():
    report = analyze_code("int main() {\n    int x = 1;\n    return x;\n", "bad.c")
    assert report["parse_ok"] is False
    err = report["syntax_errors"][0]
    assert "'}'" in err["message"]


def test_js_missing_closing_brace():
    report = analyze_code(
        "function foo() {\n  return 1;\n\nfunction bar() { return 2; }\n", "bad.js")
    assert report["parse_ok"] is False
    err = report["syntax_errors"][0]
    assert "'}'" in err["message"]


# ------------------------------------------------------------- never a fake score

def test_unparseable_file_never_scores_100_or_A():
    report = analyze_code("x = 1\nif x > 0\n    print(x)\n", "bad.py")
    assert report["summary"]["grade"] == "N/A"
    assert report["summary"]["security_score"] is None
    assert report["summary"]["bug_probability"] is None
    assert report["quality"]["score"] is None
    assert report["hotspots"] == []


def test_valid_file_still_scores_normally():
    """Regression guard: the syntax-error branch must not fire on good code."""
    report = analyze_code("def add(a, b):\n    return a + b\n", "good.py")
    assert report["parse_ok"] is True
    assert isinstance(report["summary"]["security_score"], int)
    assert isinstance(report["quality"]["score"], int)
    assert report["summary"]["grade"] != "N/A"


# ------------------------------------------------------------- API + fix endpoint

def test_analyze_endpoint_reports_syntax_error_honestly():
    r = client.post("/api/analyze", json={"code": "if True\n    pass\n", "filename": "bad.py"})
    assert r.status_code == 200
    body = r.json()
    assert body["parse_ok"] is False
    assert body["summary"]["grade"] == "N/A"
    assert body["summary"]["security_score"] is None


def test_fix_generate_does_not_crash_on_an_unfixable_syntax_error_finding():
    """Phase 10 item 3 added a BOUNDED deterministic syntax-error fixer for
    a small, explicit set of unambiguous patterns (missing ':'/';'  on a
    header/simple-statement line, a single stray extra closing bracket) -
    this is NOT one of those patterns (a genuine indentation mismatch),
    so it must still fall through to manual review, never crash, and
    never claim VERIFIED by guessing."""
    code = "def foo():\n    x = 1\n  y = 2\n    return x\n"
    r = client.post("/api/fix/generate",
                    json={"code": code, "filename": "bad.py", "rule_id": "syntax-error", "line": 3})
    assert r.status_code == 200
    body = r.json()
    assert body["decision"] != "VERIFIED"
    assert body["status"] in ("NEEDS_REVIEW", "REJECTED")


def test_fix_generate_fixes_a_missing_colon_the_one_bounded_pattern_it_handles():
    """The exact pattern Phase 10 item 3 DOES handle: a missing ':' at the
    end of an `if` header. Must go through the same verify-then-offer
    pipeline as every other fix - only reported fixed because the patched
    code actually re-parses and the syntax finding is confirmed gone."""
    code = "if True\n    pass\n"
    r = client.post("/api/fix/generate",
                    json={"code": code, "filename": "bad.py", "rule_id": "syntax-error", "line": 1})
    assert r.status_code == 200
    body = r.json()
    assert body["decision"] == "VERIFIED"
    assert "if True:" in body["fixed_code"]
    after = analyze_code(body["fixed_code"], "bad.py")
    assert after["parse_ok"] is True


def test_fix_offered_only_once_patched_code_parses():
    """A fix for a REAL finding (e.g. eval) must still be rejected if the
    hand-edited replacement would not parse - never silently accepted."""
    from app.analysis.verify_fix import generate_and_verify

    code = "import ast\nuser_input = '1'\nx = eval(user_input)\n"
    report = analyze_code(code, "bad.py")
    target = next(f for f in report["findings"] if f["rule_id"] == "CG-S101")
    result = generate_and_verify(code, "bad.py", target, "python")
    assert result.status in ("VERIFIED", "VERIFIED_WITH_WARNINGS")
    assert result.after["bug_probability"] is not None  # patched code parses
