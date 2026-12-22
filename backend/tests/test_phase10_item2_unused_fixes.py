"""
Phase 10 item 2 - deterministic fixers for "unused import" (CG-Q304) and
"unused variable" (CG-Q305). Both detection rules already existed, Python
only (`app/analysis/rules_correctness.py`); there is no JS or C equivalent
rule today, so no fixer is registered for those languages - adding one
would mean inventing a new detection rule, which is out of this item's
explicit scope (the item asked for FIXERS for rules that already detect
these patterns).

Goes through the real verify-then-offer pipeline (generate_and_verify),
same as every other fix in this codebase - a patch is only ever reported
VERIFIED if the patched code re-parses, the target finding is actually
gone, and no new finding was introduced.
"""
from __future__ import annotations

from app.analysis.pipeline import analyze_code
from app.analysis.verify_fix import generate_and_verify


def _finding(report, rule_id):
    return next(f for f in report["findings"] if f["rule_id"] == rule_id)


# ------------------------------------------------------------- unused import

def test_unused_import_whole_statement_removed_and_verified():
    code = "import os\nimport json\n\ndef f():\n    return json.dumps({})\n"
    report = analyze_code(code, "a.py")
    finding = _finding(report, "CG-Q304")
    assert finding["line"] == 1   # the unused `import os` line
    result = generate_and_verify(code, "a.py", finding, "python")
    assert result.status in ("VERIFIED", "VERIFIED_WITH_WARNINGS"), result.reasons
    assert "import os" not in result.fixed_code
    assert "import json" in result.fixed_code   # untouched, still used
    after = analyze_code(result.fixed_code, "a.py")
    assert not any(f["rule_id"] == "CG-Q304" and f["line"] == 1 for f in after["findings"])


def test_unused_import_multi_name_only_unused_name_removed():
    code = "import os, sys\n\ndef f():\n    return os.getcwd()\n"
    report = analyze_code(code, "a.py")
    finding = _finding(report, "CG-Q304")
    result = generate_and_verify(code, "a.py", finding, "python")
    assert result.status in ("VERIFIED", "VERIFIED_WITH_WARNINGS"), result.reasons
    assert "import os" in result.fixed_code
    assert "sys" not in result.fixed_code


def test_unused_import_NOT_touched_when_actually_used_elsewhere():
    """Negative case: an import flagged unused by a stale/hypothetical
    finding must not be deleted if the fixer's own re-check finds it's
    actually used - direct unit test of the fixer's conservative re-verify,
    independent of whether the detection rule itself would still fire."""
    from app.analysis.repair import _fix_unused_import
    lines = ["import os", "", "def f():", "    return os.getcwd()"]
    patch = _fix_unused_import(lines, 1, "", "CG-Q304")
    assert patch is None


# ------------------------------------------------------------ unused variable

def test_unused_variable_simple_assignment_removed_and_verified():
    code = "def f():\n    unused = 1\n    return 2\n"
    report = analyze_code(code, "a.py")
    finding = _finding(report, "CG-Q305")
    result = generate_and_verify(code, "a.py", finding, "python")
    assert result.status in ("VERIFIED", "VERIFIED_WITH_WARNINGS"), result.reasons
    assert "unused" not in result.fixed_code
    assert "return 2" in result.fixed_code
    after = analyze_code(result.fixed_code, "a.py")
    assert not any(f["rule_id"] == "CG-Q305" for f in after["findings"])


def test_unused_variable_NOT_deleted_when_reassigned_and_later_used():
    """Negative case: a variable that LOOKS unused at its first assignment
    but is reassigned and later read must never be deleted. The real
    detection rule wouldn't even flag this (it requires zero reads in the
    whole function), so this calls the fixer directly to prove ITS OWN
    safety check also refuses, in case it's ever invoked on stale/wrong
    finding data."""
    from app.analysis.repair import _fix_unused_variable
    lines = ["def f():", "    x = 1", "    x = 2", "    return x"]
    patch = _fix_unused_variable(lines, 2, "", "CG-Q305")
    assert patch is None


def test_unused_variable_NOT_deleted_when_rhs_has_a_call():
    """Negative case: deleting `result = some_api_call()` would silently
    drop the call's side effect even though `result` itself is unused -
    must be left for manual review, never guessed."""
    from app.analysis.repair import _fix_unused_variable
    lines = ["def f():", "    result = some_api_call()", "    return 2"]
    patch = _fix_unused_variable(lines, 2, "", "CG-Q305")
    assert patch is None


def test_no_fixer_registered_for_js_or_c_unused_rules():
    """There is no unused-import/unused-variable DETECTION rule for JS or
    C today (only Python's CG-Q304/CG-Q305 exist) - confirms this plainly
    rather than silently implying coverage that doesn't exist."""
    from app.analysis.repair import JS_FIXES, C_FIXES
    assert "CG-Q304" not in JS_FIXES and "CG-Q305" not in JS_FIXES
    assert "CG-Q304" not in C_FIXES and "CG-Q305" not in C_FIXES
