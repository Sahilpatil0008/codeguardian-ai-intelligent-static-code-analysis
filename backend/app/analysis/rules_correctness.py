"""
CodeGuardian AI - Correctness & bug engine (Type: CORRECTNESS/BUG/PERFORMANCE).

High-confidence detectors only - no speculative findings. Each rule requires
a clear structural signature (unguarded division, dead code, etc.).
"""
from __future__ import annotations

import re

from ..core.ast_parser import ParseResult, walk, node_text, call_name, find_functions
from .security_rules import Finding


def _line(n) -> int:
    return n.start_point[0] + 1


def _end(n) -> int:
    return n.end_point[0] + 1


def _snippet(result: ParseResult, line: int, end_line: int | None = None) -> str:
    text = result.source.decode("utf-8", errors="replace").splitlines()
    return "\n".join(text[max(0, line - 1):min(len(text), end_line or line)])


def _rule_division_by_zero(result: ParseResult) -> list[Finding]:
    """Division by (statically obvious) zero: literal `x / 0` (HIGH conf),
    or `x / len(y)` without an empty-guard (MEDIUM conf)."""
    out = []
    # literal zero divisor - works at any scope, obvious runtime error
    for n, _ in walk(result.tree.root_node):
        if n.type == "binary_operator":
            import re as _re
            txt = node_text(n, result.source)
            if _re.search(r"/\s*0(?![.\d])", txt):
                out.append(Finding(
                    "CG-C101", "correctness",
                    "Division by the literal zero - ZeroDivisionError when this code runs",
                    "high", _line(n), _end(n), _snippet(result, _line(n)), "CWE-369", 0.97))
    for fn in find_functions(result.tree, result.source):
        fn_text = node_text(fn.node, result.source)
        guarded_vars: set[str] = set()
        # recognize guards: `if not X:` / `if not len(X):` / `if len(X) == 0`
        for m in re.finditer(r"if\s+not\s+(?:len\()?\s*(\w+)\s*\)?\s*:", fn_text):
            guarded_vars.add(m.group(1))
        for m in re.finditer(r"if\s+len\((\w+)\)\s*==\s*0\s*:", fn_text):
            guarded_vars.add(m.group(1))
        for m in re.finditer(r"if\s+(\w+)\s*:", fn_text):
            if re.search(r"=\s*\[\s*\]|=\s*\{\s*\}", fn_text):
                guarded_vars.add(m.group(1))
        for n, _ in walk(fn.node):
            if n.type == "binary_operator":
                txt = node_text(n, result.source)
                m = re.search(r"/\s*len\((\w+)\)", txt)
                if m and m.group(1) not in guarded_vars:
                    out.append(Finding(
                        "CG-C101", "correctness",
                        "Possible division by zero: len() used as divisor without an empty check",
                        "medium", _line(n), _end(n), _snippet(result, _line(n)),
                        "CWE-369", 0.82))
                    break   # one per function
    return out


def _rule_unreachable_code(result: ParseResult) -> list[Finding]:
    """Statements after an unconditional return at the same block level."""
    out = []
    for fn in find_functions(result.tree, result.source):
        body = fn.node.child_by_field_name("body")
        if body is None:
            continue
        for block in [n for n, _ in walk(body) if n.type == "block"]:
            returned = False
            for child in block.named_children:
                if returned and child.type not in {"comment"}:
                    out.append(Finding(
                        "CG-C102", "correctness",
                        "Unreachable code after return statement",
                        "low", _line(child), _end(child), _snippet(result, _line(child)),
                        "CWE-561", 0.9))
                    break
                if child.type == "return_statement":
                    returned = True
    return out


def _rule_range_len(result: ParseResult) -> list[Finding]:
    """`for i in range(len(x)):` - non-pythonic indexing (quality/perf)."""
    out = []
    for n, _ in walk(result.tree.root_node):
        if n.type == "for_statement":
            txt = node_text(n, result.source)
            if re.search(r"range\s*\(\s*len\s*\(", txt):
                out.append(Finding(
                    "CG-P201", "performance",
                    "range(len(...)) loop - use enumerate() or iterate directly",
                    "low", _line(n), _end(n), _snippet(result, _line(n)),
                    "CWE-1073", 0.85))
    return out


def _rule_string_concat_loop(result: ParseResult) -> list[Finding]:
    """`s = s + x` inside a loop - quadratic string building."""
    out = []
    for fn in find_functions(result.tree, result.source):
        loops = [n for n, _ in walk(fn.node) if n.type in {"for_statement", "while_statement"}]
        for loop in loops:
            for n, _ in walk(loop):
                if n.type == "assignment":
                    txt = node_text(n, result.source)
                    m = re.match(r"^(\w+)\s*\+=\s*\w+", txt) or re.match(r"^(\w+)\s*=\s*\1\s*\+", txt)
                    if m and n.type == "assignment":
                        out.append(Finding(
                            "CG-P202", "performance",
                            f"String built with '+=' in a loop ({m.group(1)}) - collect parts and ''.join() instead",
                            "low", _line(n), _end(n), _snippet(result, _line(n)),
                            "CWE-1073", 0.75))
                        break
    return out


def _rule_undefined_lookup(result: ParseResult) -> list[Finding]:
    """dict[key] access without .get()/in-guard where key derives from a
    function parameter (conservative: only flags double-lookups `if k in d: ... d[k]`ok
    is fine; flags bare d[param] when d was never checked) - kept minimal to
    avoid false positives: flags only `x = d[k]` where d is a literal dict
    defined in the same function and k is not a literal."""
    out = []
    for fn in find_functions(result.tree, result.source):
        literals = set()
        for n, _ in walk(fn.node):
            if n.type == "assignment":
                left = n.child_by_field_name("left")
                right = n.child_by_field_name("right")
                if left is not None and right is not None and right.type == "dictionary":
                    literals.add(node_text(left, result.source))
        for n, _ in walk(fn.node):
            if n.type == "subscript":
                base = n.child_by_field_name("value")
                idx = n.child_by_field_name("subscript") or [c for c in n.children if c.is_named and c is not base]
                if base is None or not idx:
                    continue
                btxt = node_text(base, result.source)
                itxt = node_text(idx[0], result.source)
                if btxt in literals and itxt and itxt[0].isalpha():
                    out.append(Finding(
                        "CG-C103", "correctness",
                        f"Lookup of non-literal key '{itxt}' in locally-defined dict {btxt} - possible KeyError",
                        "low", _line(n), _end(n), _snippet(result, _line(n)),
                        "CWE-754", 0.6))
                    break
    return out


def _rule_param_division(result: ParseResult) -> list[Finding]:
    """`x / b` where b is an unguarded FUNCTION PARAMETER: potential
    ZeroDivisionError. Deliberately LOW severity + low confidence (§15):
    a division by a parameter is legal code - flagged as 'potential issue,
    manual review', never CRITICAL."""
    out = []
    for fn in find_functions(result.tree, result.source):
        params = fn.node.child_by_field_name("parameters")
        if params is None:
            continue
        pnames = {node_text(c, result.source) for c, _ in walk(params) if c.type == "identifier"}
        fn_text = node_text(fn.node, result.source)
        import re as _re
        guarded = any(
            _re.search(rf"if\s+{pn}\s*==\s*0", fn_text) or _re.search(rf"if\s+not\s+{pn}\b", fn_text)
            for pn in pnames)
        if guarded:
            continue
        for n, _ in walk(fn.node):
            if n.type == "binary_operator":
                txt = node_text(n, result.source)
                m = _re.search(r"/\s*([A-Za-z_]\w*)\s*$", txt)
                if m and m.group(1) in pnames:
                    out.append(Finding(
                        "CG-C104", "correctness",
                        f"Potential division by zero: parameter '{m.group(1)}' is unguarded "
                        "(manual review recommended)",
                        "low", _line(n), _end(n), _snippet(result, _line(n)), "CWE-369", 0.6))
                    break
    return out


RULES = [
    _rule_param_division,
    _rule_division_by_zero,
    _rule_unreachable_code,
    _rule_range_len,
    _rule_string_concat_loop,
    _rule_undefined_lookup,
]


def run_correctness(result: ParseResult, pack=None) -> list[Finding]:
    out: list[Finding] = []
    for rule in RULES:
        try:
            out.extend(rule(result))
        except Exception:
            continue
    return out
