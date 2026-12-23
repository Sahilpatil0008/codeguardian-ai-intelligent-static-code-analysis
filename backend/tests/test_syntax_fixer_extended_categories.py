"""
Three more bounded, mechanically-safe syntax-error categories on top of
the existing colon/semicolon/bracket (Phase 10) and keyword-typo fixers:
missing comma, missing opening "(", and an unterminated single-line
string literal - Python/JavaScript/C/C++ where applicable. Same
verify-then-offer discipline as every other fixer: a wrong guess never
gets reported "fixed", it falls through to manual review.

NOT in scope, confirmed and documented rather than silently promised:
  * Multiple simultaneous missing commas in one expression - a single
    insertion does not make a multi-gap expression parse cleanly, so
    generate_and_verify correctly rejects it rather than claim partial
    progress; the finding stays manual-review until a human (or a later
    fix-all pass, one gap at a time) resolves every gap.
  * Missing "[" (list literal) or "{" (block) openers - unlike a missing
    "(", there is no single obviously-correct insertion point to guess.
  * Multi-line unterminated strings (Python triple-quotes, JS template
    literals) - these commonly span lines INTENTIONALLY, so "closing"
    one would risk breaking genuinely valid code; left alone entirely.
  * Anything requiring real semantic understanding of author intent
    (e.g. which of two ambiguous bracket types was meant) stays manual
    review, never a guess.
"""
from __future__ import annotations

from app.analysis.pipeline import analyze_code
from app.analysis.repair import (
    _fix_missing_comma, _fix_missing_opening_paren, _fix_unterminated_string,
    _find_single_missing_opening_paren,
)
from app.analysis.verify_fix import generate_and_verify


def _syntax_finding(report):
    return next(f for f in report["findings"] if f["rule_id"] == "syntax-error")


def _assert_fixed(code, filename, language=None):
    report = analyze_code(code, filename, language=language)
    finding = _syntax_finding(report)
    result = generate_and_verify(code, filename, finding, language)
    assert result.status in ("VERIFIED", "VERIFIED_WITH_WARNINGS"), result.reasons
    after = analyze_code(result.fixed_code, filename, language=language)
    assert after["parse_ok"] is True
    return result.fixed_code


def _assert_not_fixed(code, filename, language=None):
    report = analyze_code(code, filename, language=language)
    finding = _syntax_finding(report)
    result = generate_and_verify(code, filename, finding, language)
    assert result.status not in ("VERIFIED", "VERIFIED_WITH_WARNINGS")


# =============================================================== missing comma

def test_missing_comma_python_call_args():
    assert "print(1, 2)" in _assert_fixed("print(1 2)\n", "a.py")


def test_missing_comma_python_list_literal():
    assert "[1, 2, 3]" in _assert_fixed("x = [1, 2 3]\n", "a.py")


def test_missing_comma_javascript_call_args():
    assert "console.log(1, 2)" in _assert_fixed("console.log(1 2);\n", "a.js")


def test_missing_comma_javascript_array_literal():
    assert "[1, 2, 3]" in _assert_fixed("let x = [1, 2 3];\n", "a.js")


def test_missing_comma_c_call_args():
    fixed = _assert_fixed('int main() {\n    printf("%d" 5);\n    return 0;\n}\n', "a.c")
    assert 'printf("%d", 5);' in fixed


def test_missing_comma_c_typed_parameter_list():
    fixed = _assert_fixed("int add(int a int b) {\n    return a + b;\n}\n", "a.c")
    assert "int add(int a, int b)" in fixed


def test_missing_comma_cpp_call_args():
    fixed = _assert_fixed("void f() {\n    foo(1 2);\n}\n", "a.cpp")
    assert "foo(1, 2);" in fixed


def test_missing_comma_cpp_typed_parameter_list():
    fixed = _assert_fixed("int add(int a int b) {\n    return a + b;\n}\n", "a.cpp")
    assert "int add(int a, int b)" in fixed


def test_missing_comma_double_gap_correctly_rejected_not_partially_claimed():
    """Two missing commas in one list - a single insertion leaves the file
    still unparseable, so this must stay manual review, never report
    partial progress as "fixed"."""
    _assert_not_fixed("x = [1 2 3]\n", "a.py")


def test_missing_comma_not_triggered_by_block_body_braces():
    """Regression guard: an earlier version counted "{" as a bracket for
    this check too, which made EVERY statement inside a function body
    register as "inside a bracket" - misfiring on a keyword typo's own
    two halves ("retrun a + b;") before the keyword-typo fixer got a
    turn. "{" must never contribute to this fixer's depth count."""
    lines = ["int add(int a, int b) {", "    retrun a + b;", "}"]
    assert _fix_missing_comma(lines, 2, "", "syntax-error", "c") is None


def test_missing_comma_never_breaks_string_concatenation():
    """Python/C/C++ adjacent string literals are valid concatenation, not
    a missing comma - must never be touched."""
    lines = ['x = ("hello" "world")']
    assert _fix_missing_comma(lines, 1, "", "syntax-error", "python") is None


def test_missing_comma_never_fires_on_keyword_followed_by_value():
    """"return 5", "new Foo" etc. are valid juxtapositions, not gaps."""
    lines = ["def f():", "    return 5"]
    assert _fix_missing_comma(lines, 2, "", "syntax-error", "python") is None


# ===================================================== missing opening "("

def test_missing_opening_paren_python_top_level_call():
    fixed = _assert_fixed(
        "def compute(a, b):\n    return a + b\n\nresult = compute 1, 2)\nprint(result)\n", "a.py")
    assert "compute( 1, 2)" in fixed


def test_missing_opening_paren_javascript_call():
    fixed = _assert_fixed(
        "function compute(a, b) { return a + b; }\n"
        "const result = compute 1, 2);\nconsole.log(result);\n", "a.js")
    assert "compute( 1, 2)" in fixed


def test_missing_opening_paren_c_call_nested_inside_function_body():
    """Regression guard: an earlier version required the FULL bracket
    stack ([{  / ]}) to be completely empty, which almost never happens
    in real C/C++/JS since a call is nested inside at least one function
    body's "{" - this must fire even though "{" is open around it."""
    fixed = _assert_fixed(
        "int add(int a, int b) { return a + b; }\n"
        "int main() {\n    int r = add 1, 2);\n    return r;\n}\n", "a.c")
    assert "add( 1, 2)" in fixed


def test_missing_opening_paren_cpp_call_nested_inside_function_body():
    fixed = _assert_fixed(
        "int add(int a, int b) { return a + b; }\n"
        "void f() {\n    int r = add 1, 2);\n}\n", "a.cpp")
    assert "add( 1, 2)" in fixed


def test_missing_opening_paren_real_extra_closer_not_hijacked():
    """A genuinely EXTRA closing paren (nothing missing, just one too
    many) is the existing stray-closer fixer's territory, not this one -
    must still resolve correctly via that separate path."""
    fixed = _assert_fixed("def f():\n    return (1 + 2));\n", "a.py")
    assert "return (1 + 2);" in fixed


def test_missing_opening_paren_bracket_type_mismatch_not_guessed_by_this_fixer():
    """"x = [1, 2)]" - a ')' where ']' was meant - has no identifiable
    preceding call identifier, so THIS fixer must decline (whatever the
    overall pipeline does next via some other fixer is out of scope for
    this specific function's contract)."""
    lines = ["x = [1, 2)]"]
    assert _fix_missing_opening_paren(lines, 1, "", "syntax-error", "python") is None


def test_missing_opening_paren_two_missing_in_file_not_guessed():
    lines = ["a = compute 1, 2)", "b = compute2 3, 4)"]
    assert _find_single_missing_opening_paren(lines) is None


# ================================================= unterminated string

def test_unterminated_string_python():
    fixed = _assert_fixed('x = "hello\nprint(x)\n', "a.py")
    assert 'x = "hello"' in fixed


def test_unterminated_string_javascript():
    fixed = _assert_fixed('let x = "hello;\nconsole.log(x);\n', "a.js")
    assert 'x = "hello";' in fixed


def test_unterminated_string_c():
    fixed = _assert_fixed('int main() {\n    char *x = "hello;\n    return 0;\n}\n', "a.c")
    assert '"hello";' in fixed


def test_unterminated_string_cpp():
    fixed = _assert_fixed('void f() {\n    std::string x = "hello;\n}\n', "a.cpp")
    assert '"hello";' in fixed


def test_unterminated_string_inserts_before_trailing_boundary_not_after():
    """"print("hello)" must become `print("hello")`, never
    `print("hello)"` (quote after the boundary punctuation, wrong) nor
    `print("hello";)` (statement terminator trapped inside the string)."""
    fixed = _assert_fixed('def greet(name):\n    print("hello)\n', "a.py")
    assert 'print("hello")' in fixed


def test_unterminated_string_python_triple_quote_left_alone():
    """A legitimate multi-line triple-quoted string must never be treated
    as "unterminated" - it parses cleanly and the fixer is never even
    invoked, but also guard the fixer's own logic directly."""
    code = 'x = """hello\nworld"""\n'
    report = analyze_code(code, "a.py")
    assert report["parse_ok"] is True
    lines = code.splitlines()
    assert _fix_unterminated_string(lines, 1, "", "syntax-error", "python") is None


def test_unterminated_string_js_template_literal_left_alone():
    """A legitimate multi-line JS template literal must never be treated
    as unterminated - backticks commonly span lines intentionally."""
    code = "let x = `hello\nworld`;\n"
    report = analyze_code(code, "a.js")
    assert report["parse_ok"] is True
    lines = code.splitlines()
    assert _fix_unterminated_string(lines, 1, "", "syntax-error", "javascript") is None


def test_unterminated_string_ambiguous_both_quote_types_odd_not_guessed():
    """A line with BOTH ' and " showing an odd unescaped count - which one
    is actually unterminated is ambiguous from text alone."""
    lines = ['x = "hello \' world']
    assert _fix_unterminated_string(lines, 1, "", "syntax-error", "python") is None
