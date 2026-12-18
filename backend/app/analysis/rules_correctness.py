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


def _enclosing_try_catches(node, names: set[str], source: bytes) -> bool:
    """True if `node` is lexically inside a try_statement whose except
    clause(s) would catch any of `names`, or is a bare `except:`."""
    cur = node.parent
    while cur is not None:
        if cur.type == "try_statement":
            for n, _ in walk(cur):
                if n.type == "except_clause":
                    txt = node_text(n, source)
                    if "except:" in txt.replace(" ", "") or any(nm in txt for nm in names):
                        return True
        cur = cur.parent
    return False


def _rule_unguarded_numeric_input(result: ParseResult) -> list[Finding]:
    """`int(input(...))` / `float(input(...))` - or `x = input(...)` later
    converted with int()/float() - without a try/except for ValueError.
    Non-numeric input (empty line, letters) raises ValueError and crashes."""
    out = []
    functions = find_functions(result.tree, result.source)
    scope_text = {fn.node.id: node_text(fn.node, result.source) for fn in functions}
    module_text = node_text(result.tree.root_node, result.source)

    def _enclosing_fn_text(n):
        cur = n.parent
        while cur is not None:
            if cur.type == "function_definition":
                return scope_text.get(cur.id, module_text)
            cur = cur.parent
        return module_text

    for n, _ in walk(result.tree.root_node):
        if n.type != "call" or call_name(n, result.source) not in {"int", "float"}:
            continue
        args = n.child_by_field_name("arguments")
        if args is None:
            continue
        first_arg = next((c for c in args.named_children), None)
        if first_arg is None:
            continue
        from_input = False
        if first_arg.type == "call" and call_name(first_arg, result.source) == "input":
            from_input = True
        elif first_arg.type == "identifier":
            name = node_text(first_arg, result.source)
            fn_text = _enclosing_fn_text(n)
            if re.search(rf"\b{re.escape(name)}\s*=\s*input\s*\(", fn_text):
                from_input = True
        if not from_input:
            continue
        if _enclosing_try_catches(n, {"ValueError", "Exception", "BaseException"}, result.source):
            continue
        fname = call_name(n, result.source)
        out.append(Finding(
            "CG-C105", "bug",
            f"Unguarded {fname}(input(...)) - raises ValueError on non-numeric input",
            "medium", _line(n), _end(n), _snippet(result, _line(n)),
            "CWE-20", 0.85))
    return out


_MATH_UNSAFE = {
    "math.sqrt": "negative", "sqrt": "negative",
    "math.log": "non-positive", "log": "non-positive",
    "math.log2": "non-positive", "log2": "non-positive",
    "math.log10": "non-positive", "log10": "non-positive",
}


def _rule_math_domain(result: ParseResult) -> list[Finding]:
    """math.sqrt()/math.log() on an argument that is not a known-safe
    literal and has no visible guard - raises ValueError at runtime for
    negative (sqrt) or non-positive (log) input."""
    module_text = node_text(result.tree.root_node, result.source)
    bare_imported = bool(re.search(r"from\s+math\s+import\b", module_text))
    functions = find_functions(result.tree, result.source)
    scope_text = {fn.node.id: node_text(fn.node, result.source) for fn in functions}

    def _enclosing_fn_text(n):
        cur = n.parent
        while cur is not None:
            if cur.type == "function_definition":
                return scope_text.get(cur.id, module_text)
            cur = cur.parent
        return module_text

    out = []
    for n, _ in walk(result.tree.root_node):
        if n.type != "call":
            continue
        fname = call_name(n, result.source)
        if fname not in _MATH_UNSAFE:
            continue
        if fname in {"sqrt", "log", "log2", "log10"} and not bare_imported:
            continue
        args = n.child_by_field_name("arguments")
        if args is None:
            continue
        first_arg = next((c for c in args.named_children), None)
        if first_arg is None:
            continue
        if first_arg.type == "integer" or first_arg.type == "float":
            try:
                val = float(node_text(first_arg, result.source))
                if val >= 0:
                    continue   # known-safe literal
            except ValueError:
                pass
        fn_text = _enclosing_fn_text(n)
        if first_arg.type == "identifier":
            name = node_text(first_arg, result.source)
            if re.search(rf"if\s+{re.escape(name)}\s*(>=|>|<|<=)\s*0", fn_text):
                continue
        if _enclosing_try_catches(n, {"ValueError", "Exception", "BaseException"}, result.source):
            continue
        domain = _MATH_UNSAFE[fname]
        out.append(Finding(
            "CG-C106", "bug",
            f"{fname}(...) called with an unchecked argument - raises ValueError for {domain} input",
            "medium", _line(n), _end(n), _snippet(result, _line(n)),
            "CWE-20", 0.8))
    return out


def _rule_unused_import(result: ParseResult) -> list[Finding]:
    """A module-level import whose bound name never appears again in the
    file (textual occurrence count - conservative: shadowing elsewhere
    just suppresses the finding rather than risking a false positive)."""
    root = result.tree.root_node
    full_text = node_text(root, result.source)
    out = []
    for n in root.named_children:
        if n.type not in {"import_statement", "import_from_statement"}:
            continue
        names: list[str] = []
        if n.type == "import_statement":
            for clause in n.children:
                if clause.type == "dotted_name" and clause.children:
                    names.append(node_text(clause.children[0], result.source))
                elif clause.type == "aliased_import":
                    alias = clause.child_by_field_name("alias")
                    if alias is not None:
                        names.append(node_text(alias, result.source))
        else:
            module_name = n.child_by_field_name("module_name")
            if module_name is not None and node_text(module_name, result.source) == "__future__":
                continue
            module_name_id = module_name.id if module_name is not None else None
            for c in n.children:
                if c.type == "aliased_import":
                    alias = c.child_by_field_name("alias")
                    if alias is not None:
                        names.append(node_text(alias, result.source))
                elif c.type == "wildcard_import":
                    continue   # `from x import *` - nothing specific to track
                elif c.type in {"dotted_name", "identifier"} and c.id != module_name_id:
                    names.append(node_text(c, result.source))
        for name in names:
            if name.startswith("_") or name == "*":
                continue
            if len(re.findall(rf"\b{re.escape(name)}\b", full_text)) <= 1:
                out.append(Finding(
                    "CG-Q304", "quality", f"Unused import '{name}'",
                    "low", _line(n), _end(n), _snippet(result, _line(n)), "", 0.7))
    return out


def _rule_unused_variable(result: ParseResult) -> list[Finding]:
    """A local variable assigned with `=` but never read again in the same
    function. Tuple/attribute/subscript targets and names starting with
    `_` are skipped (common "intentionally ignored" convention)."""
    out = []
    for fn in find_functions(result.tree, result.source):
        body = fn.node.child_by_field_name("body") or fn.node
        write_only: dict[str, int] = {}
        read_names: set[str] = set()
        for n, _ in walk(body):
            if n.type == "identifier":
                parent = n.parent
                left = parent.child_by_field_name("left") if parent is not None else None
                if (parent is not None and parent.type == "assignment"
                        and left is not None and left.id == n.id):
                    name = node_text(n, result.source)
                    write_only.setdefault(name, n.start_point[0] + 1)
                else:
                    read_names.add(node_text(n, result.source))
        for name, line in write_only.items():
            if name.startswith("_") or name in read_names:
                continue
            out.append(Finding(
                "CG-Q305", "quality", f"Variable '{name}' is assigned but never used",
                "low", line, line, _snippet(result, line), "", 0.75))
    return out


RULES = [
    _rule_param_division,
    _rule_division_by_zero,
    _rule_unreachable_code,
    _rule_range_len,
    _rule_string_concat_loop,
    _rule_undefined_lookup,
    _rule_unguarded_numeric_input,
    _rule_math_domain,
    _rule_unused_import,
    _rule_unused_variable,
]


def run_correctness(result: ParseResult, pack=None) -> list[Finding]:
    out: list[Finding] = []
    for rule in RULES:
        try:
            out.extend(rule(result))
        except Exception:
            continue
    return out
