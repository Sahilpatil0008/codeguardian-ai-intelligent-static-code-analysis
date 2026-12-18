"""Phase 1, P0 bug #2: real correctness rules for the common patterns in the
reported square-root program - each labelled Bug or Quality (never
Security), each with a line number and a fix suggestion, each with a
positive and a negative test case."""
from app.analysis.pipeline import analyze_code


def _ids(report):
    return [f["rule_id"] for f in report["findings"]]


def _find(report, rule_id):
    return next(f for f in report["findings"] if f["rule_id"] == rule_id)


# ------------------------------------------------- unguarded input() conversion (CG-C105)

def test_unguarded_float_input_flagged():
    report = analyze_code('x = float(input("n: "))\nprint(x)\n', "t.py")
    assert "CG-C105" in _ids(report)
    f = _find(report, "CG-C105")
    assert f["type"] == "bug"
    assert f["line"] == 1
    assert f["fix_summary"]


def test_guarded_float_input_not_flagged():
    report = analyze_code(
        'try:\n    x = float(input("n: "))\nexcept ValueError:\n    x = 0.0\nprint(x)\n', "t.py")
    assert "CG-C105" not in _ids(report)


# ------------------------------------------------- unchecked math domain (CG-C106)

def test_unchecked_sqrt_flagged():
    report = analyze_code("import math\nx = 9\nprint(math.sqrt(x))\n", "t.py")
    assert "CG-C106" in _ids(report)
    f = _find(report, "CG-C106")
    assert f["type"] == "bug"
    assert f["line"] == 3


def test_guarded_sqrt_not_flagged():
    report = analyze_code(
        "import math\ndef f(x):\n    if x >= 0:\n        return math.sqrt(x)\n    return None\n", "t.py")
    assert "CG-C106" not in _ids(report)


def test_sqrt_of_safe_literal_not_flagged():
    report = analyze_code("import math\nprint(math.sqrt(4))\n", "t.py")
    assert "CG-C106" not in _ids(report)


# ------------------------------------------------- unused imports (CG-Q304)

def test_unused_import_flagged():
    report = analyze_code("import os\nimport sys\nprint(sys.argv)\n", "t.py")
    assert "CG-Q304" in _ids(report)
    f = _find(report, "CG-Q304")
    assert f["type"] == "quality"
    assert "os" in f["title"]


def test_used_import_not_flagged():
    report = analyze_code("import sys\nprint(sys.argv)\n", "t.py")
    assert "CG-Q304" not in _ids(report)


def test_unused_from_import_flagged():
    report = analyze_code("from os import path\nprint('hi')\n", "t.py")
    assert "CG-Q304" in _ids(report)


def test_used_from_import_not_flagged():
    report = analyze_code("from os import path\nprint(path)\n", "t.py")
    assert "CG-Q304" not in _ids(report)


# ------------------------------------------------- unused variables (CG-Q305)

def test_unused_variable_flagged():
    report = analyze_code(
        "def f():\n    x = compute()\n    return 1\ndef compute():\n    return 2\n", "t.py")
    assert "CG-Q305" in _ids(report)
    f = _find(report, "CG-Q305")
    assert f["type"] == "quality"


def test_used_variable_not_flagged():
    report = analyze_code(
        "def f():\n    x = compute()\n    return x\ndef compute():\n    return 2\n", "t.py")
    assert "CG-Q305" not in _ids(report)


def test_underscore_variable_never_flagged():
    report = analyze_code("def f():\n    _ = compute()\n    return 1\ndef compute():\n    return 2\n", "t.py")
    assert "CG-Q305" not in _ids(report)


# ------------------------------------------------- undefined names (CG-C110, pre-existing)

def test_undefined_name_flagged():
    report = analyze_code("def f():\n    return totally_undefined_name\n", "t.py")
    assert "CG-C110" in _ids(report)


def test_defined_name_not_flagged():
    report = analyze_code("def f():\n    x = 1\n    return x\n", "t.py")
    assert "CG-C110" not in _ids(report)


# ------------------------------------------------- unreachable code (CG-C102, pre-existing)

def test_unreachable_code_flagged():
    report = analyze_code("def f():\n    return 1\n    print('dead')\n", "t.py")
    assert "CG-C102" in _ids(report)


def test_no_unreachable_code_not_flagged():
    report = analyze_code("def f():\n    print('alive')\n    return 1\n", "t.py")
    assert "CG-C102" not in _ids(report)


# ------------------------------------------------- division by possibly-zero value (CG-C101, pre-existing)

def test_division_by_zero_literal_flagged():
    report = analyze_code("def f(x):\n    return x / 0\n", "t.py")
    assert "CG-C101" in _ids(report)


def test_division_by_nonzero_literal_not_flagged():
    report = analyze_code("def f(x):\n    return x / 2\n", "t.py")
    assert "CG-C101" not in _ids(report)


# ------------------------------------------------- the reported regression itself

def test_square_root_program_now_produces_findings():
    """The exact bug report: float(input(...)) + math.sqrt(...) used to
    produce almost nothing. It must now flag both real issues, each as
    Bug (not Security), each with a fix suggestion and a line number."""
    code = (
        "import math\n"
        "\n"
        "def main():\n"
        "    num = float(input(\"Enter a number: \"))\n"
        "    result = math.sqrt(num)\n"
        "    print(f\"The square root of {num} is {result}\")\n"
        "\n"
        "main()\n"
    )
    report = analyze_code(code, "sqrt.py")
    assert report["parse_ok"] is True
    ids = _ids(report)
    assert "CG-C105" in ids
    assert "CG-C106" in ids
    for rule_id in ("CG-C105", "CG-C106"):
        f = _find(report, rule_id)
        assert f["type"] in ("bug", "quality")
        assert f["type"] != "security"
        assert f["line"] > 0
        assert f["fix_summary"]
    # undefined-names must NOT false-positive on this program: math, input,
    # float, print are all builtins/stdlib, and num/result are locally bound
    assert "CG-C110" not in ids


def test_undefined_names_sound_on_other_sqrt_style_variants():
    """Same confirmation across a few nearby shapes of the reported
    program, so this isn't just one lucky case: a bare top-level script
    (no function wrapper), and a version using math.log instead of sqrt."""
    variants = [
        'import math\nnum = float(input("n: "))\nprint(math.sqrt(num))\n',
        'import math\n\n\ndef f(x):\n    if x > 0:\n        return math.log(x)\n    return None\n\n\nprint(f(2.0))\n',
    ]
    for code in variants:
        report = analyze_code(code, "sqrt.py")
        assert report["parse_ok"] is True
        assert "CG-C110" not in _ids(report), f"false positive undefined-name in: {code!r}"
