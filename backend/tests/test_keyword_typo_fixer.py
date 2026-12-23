"""
Syntax-error auto-fix was flagged early in this project as a real gap
("syntax errors should auto-fix automatically") but was never actually
built beyond detection (Phase 1) plus three narrow structural patterns
(Phase 10: missing ':'/';' and a single stray closing bracket - see
test_phase10_item3_syntax_fixer.py). This adds exactly one more bounded,
mechanically-safe case: a near-miss reserved-keyword typo (e.g.
"clas"/"retrun"/"improt"/"calss") in Python, JavaScript, C and C++, with
the same verify-then-offer discipline as every other fixer - a wrong
guess never gets reported "fixed", it just falls through to manual review.

NOT in scope, confirmed and documented rather than silently promised:
  * Missing brackets, deeply malformed code - ambiguous insertion point,
    same as Phase 10's existing stray-bracket fixer's own scope limit.
  * A C++ "namespace" typo specifically is NOT even detected as a syntax
    error by this tool at all (a separate, pre-existing detection gap,
    not a fixer gap) - tree-sitter-cpp's grammar is permissive enough to
    reinterpret `namspace app { ... }` as a valid function definition
    (return type "namspace", function name "app") with has_error=False,
    confirmed by dumping the actual parse tree. "clas"/"retrun"/"pulic"
    typos ARE genuinely detected and are what this suite verifies against.
"""
from __future__ import annotations

from app.analysis.pipeline import analyze_code
from app.analysis.repair import RESERVED_KEYWORDS, _edit_distance, _fix_keyword_typo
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


# ------------------------------------------------------------------- C++

def test_cpp_class_keyword_typo_fixed_even_though_error_cascades_downstream():
    """tree-sitter's error recovery reports the error 2 LINES past the
    actual typo (it tries to parse "clas Foo" as a function returning type
    "clas" named "Foo", only failing once it hits the constructor-like
    body) - the bounded backward window must still find it."""
    code = "clas Foo {\npublic:\n    Foo() {}\n};\n"
    report = analyze_code(code, "thing.cpp")
    assert report["syntax_error_lines"] == [3]   # confirms the cascade is real
    fixed = _assert_fixed(code, "thing.cpp")
    assert "class Foo {" in fixed


def test_cpp_public_keyword_typo_fixed():
    fixed = _assert_fixed("class Foo {\npulic:\n    Foo() {}\n};\n", "thing.cpp")
    assert "public:" in fixed


def test_cpp_namespace_typo_is_not_even_detected_as_a_syntax_error():
    """Documents a real, separate limitation (detection, not the fixer):
    tree-sitter-cpp's grammar is permissive enough to reinterpret a
    misspelled "namespace" as a valid function declaration."""
    code = "namspace app {\n    void f() {}\n}\n"
    report = analyze_code(code, "thing.cpp")
    assert report["parse_ok"] is True
    assert report["syntax_error_lines"] == []


def test_c_style_syntax_fix_still_works_in_a_cpp_file():
    """CPP_FIXES' "syntax-error" entry must keep the structural ';' check
    rules_c.py-derived C_FIXES already had, not just the new typo path."""
    fixed = _assert_fixed("int main() {\n    int x = 1\n    return x;\n}\n", "thing.cpp")
    assert "int x = 1;" in fixed


# ---------------------------------------------------------------- Python

def test_python_import_keyword_typo_fixed():
    fixed = _assert_fixed("improt os\n\nos.getcwd()\n", "a.py")
    assert "import os" in fixed


def test_python_class_keyword_typo_fixed_transposition():
    """"calss" is Levenshtein-2 from BOTH "class" and "pass"/"False" (a
    coincidental tie that would make a naive fixer refuse to guess) but is
    a transposition-distance-1 match for "class" alone once adjacent swaps
    are scored at cost 1 instead of 2 substitutions - this is exactly the
    tie-breaking Damerau-Levenshtein is for."""
    fixed = _assert_fixed("calss Greeter:\n    def greet(self):\n        print('hi')\n", "a.py")
    assert "class Greeter:" in fixed


def test_python_return_keyword_typo_fixed():
    fixed = _assert_fixed("def add(a, b):\n    retrun a + b\n", "a.py")
    assert "return a + b" in fixed


# ------------------------------------------------------------------- JS

def test_javascript_function_keyword_typo_fixed():
    fixed = _assert_fixed("fucntion add(a, b) {\n    return a + b;\n}\n", "a.js")
    assert "function add(a, b)" in fixed


# -------------------------------------------------------------------- C

def test_c_return_keyword_typo_fixed():
    fixed = _assert_fixed("int add(int a, int b) {\n    retrun a + b;\n}\n", "a.c")
    assert "return a + b;" in fixed


# ------------------------------------------------------- scope / safety

def test_short_keyword_never_auto_corrected_even_if_close():
    """"fro" is Levenshtein/Damerau-1 from "for", but both are under
    MIN_KEYWORD_LEN - too many short legitimate identifiers sit at
    distance 1 from 2-3 character keywords ("id"~"if", "no"~"in") to ever
    guess confidently."""
    lines = ["fro i in range(10):", "    print(i)"]
    assert _fix_keyword_typo(lines, 1, "", "syntax-error", "python") is None


def test_ambiguous_typo_between_two_equally_close_keywords_not_guessed(monkeypatch):
    """A token equidistant between two DIFFERENT real keywords must never
    be guessed - "flas" is distance-1 from both a synthetic "flag" and
    "flat" keyword, deliberately injected so this is a controlled,
    reproducible tie rather than hoping to stumble on one in a real
    language's keyword list."""
    monkeypatch.setitem(RESERVED_KEYWORDS, "testlang", {"flag", "flat"})
    lines = ["flas x = 1"]
    assert _fix_keyword_typo(lines, 1, "", "syntax-error", "testlang") is None


def test_valid_code_with_near_keyword_identifiers_never_touched():
    """Real, valid identifiers that merely resemble a keyword (clazz, fors)
    must never trigger anything - the fixer only ever runs when a real
    syntax-error finding already exists, and this code has none."""
    code = ("class Foo:\n    def __init__(self):\n"
           "        self.clazz = 'ok'\n        self.fors = []\n")
    report = analyze_code(code, "a.py")
    assert report["parse_ok"] is True
    assert not any(f["rule_id"] == "syntax-error" for f in report["findings"])


def test_genuinely_missing_bracket_still_falls_through_to_manual_review():
    """A hard case (ambiguous insertion point) must still report
    NEEDS_REVIEW, not a wrong guess from the new typo path."""
    _assert_not_fixed("def add(a, b:\n    return a + b\n", "a.py")


def test_edit_distance_scores_adjacent_transposition_as_one():
    assert _edit_distance("calss", "class") == 1
    assert _edit_distance("clas", "class") == 1
    assert _edit_distance("calss", "pass") == 2
    assert _edit_distance("calss", "False") == 2
