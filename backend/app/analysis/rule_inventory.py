"""
CodeGuardian AI - rule inventory, generated from the real rule registry.

Parses the five rule files with Python's own `ast` module and reads the
actual `Finding(...)` constructor call sites - this is the one source of
truth the project's docs are supposed to match, instead of a hand-maintained
count that has drifted before (README said "16 rules" and "35 rules" in two
places; the real registered count is 44 - later 49 once py_scope.py's
scope-aware undefined-variable rule, CG-C110, was added to this list too;
it was real and registered the whole time, just invisible to this
generator until then).

Two calling conventions exist in the codebase and both are handled:
  - security_rules.py uses keyword arguments (rule_id=, type=, severity=, cwe=)
  - rules_js.py / rules_correctness.py / py_scope.py use positional arguments
    in the same field order as the Finding dataclass
  - rules_c.py mostly builds Findings from a DANGER_CALLS dict of
    (rule_id, severity, title, cwe, confidence) tuples, so those are parsed
    directly from the dict literal instead of the call site

A single rule_id can legitimately appear more than once with a DIFFERENT
severity (e.g. CG-S104 "possible SQL injection" is "high" in one branch and
"critical" in another, CG-C101 is "high" in one check and "medium" in
another) - these are real, different checks sharing an id, not duplicates,
so they are kept as distinct rows rather than collapsed.
"""
from __future__ import annotations

import ast
from pathlib import Path

ANALYSIS_DIR = Path(__file__).resolve().parent

FILES = [
    ("security_rules.py", "python"),
    ("rules_js.py", "javascript"),
    ("rules_c.py", "c"),
    ("rules_cpp.py", "cpp"),
    ("rules_correctness.py", "python"),
    ("py_scope.py", "python"),
]


def _str_const(node) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _str_consts(node) -> list[str]:
    """Like _str_const, but also handles `"a" if cond else "b"` (and nested
    ternaries) by walking both branches and collecting every literal string
    reachable - used for severity="high" if not has_handler else (...) in
    security_rules.py's bare-except rule, which picks between three
    severities at runtime depending on which branch the code takes. Dropping
    that rule because severity isn't a single constant would silently hide a
    real, registered rule from the inventory."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.IfExp):
        return _str_consts(node.body) + _str_consts(node.orelse)
    return []


def _call_arg(call: ast.Call, index: int, keyword: str):
    for kw in call.keywords:
        if kw.arg == keyword:
            return kw.value
    if index < len(call.args):
        return call.args[index]
    return None


def _findings_from_calls(source: str) -> list[dict]:
    """Generic extractor for Finding(...) call sites with literal
    rule_id/type/severity/cwe, by keyword or by Finding dataclass field
    position (rule_id, type, title, severity, line, end_line, snippet, cwe,
    confidence). Calls where rule_id/severity/cwe aren't literals (rules_c.py's
    dict-driven checks) are silently skipped here and handled separately."""
    tree = ast.parse(source)
    out = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "Finding"):
            continue
        rule_id = _str_const(_call_arg(node, 0, "rule_id"))
        type_ = _str_const(_call_arg(node, 1, "type"))
        severities = _str_consts(_call_arg(node, 3, "severity"))
        cwe = _str_const(_call_arg(node, 7, "cwe"))
        if rule_id is None or not severities:
            continue
        for severity in severities:
            out.append({"id": rule_id, "category": type_, "severity": severity, "cwe": cwe})
    return out


def _c_rules_from_danger_calls(source: str) -> list[dict]:
    """rules_c.py's DANGER_CALLS = {"gets": ("C-S101", "critical", "...", "CWE-242", 0.99), ...}
    is a plain dict-of-tuples literal - read it directly rather than trying
    to trace the loop that unpacks it into Finding(rid, "security", ..., sev, ..., cwe, ...)."""
    tree = ast.parse(source)
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "DANGER_CALLS" for t in node.targets
        ):
            table = ast.literal_eval(node.value)
            for rule_id, severity, _title, cwe, _confidence in table.values():
                out.append({"id": rule_id, "category": "security", "severity": severity, "cwe": cwe})
    return out


def collect_rules() -> list[dict]:
    """Every registered rule across all four rule files, deduplicated only
    when id+category+severity+cwe are ALL identical (the same check reached
    from two code paths) - genuinely different severities for the same id
    are kept as separate rows."""
    rows: list[dict] = []
    for filename, language in FILES:
        source = (ANALYSIS_DIR / filename).read_text()
        found = _findings_from_calls(source)
        if filename == "rules_c.py":
            found += _c_rules_from_danger_calls(source)
        for r in found:
            r["language"] = language
        rows.extend(found)

    seen = set()
    deduped = []
    for r in rows:
        key = (r["id"], r["category"], r["severity"], r["cwe"], r["language"])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(r)
    deduped.sort(key=lambda r: (r["language"], r["id"], r["severity"]))
    return deduped
