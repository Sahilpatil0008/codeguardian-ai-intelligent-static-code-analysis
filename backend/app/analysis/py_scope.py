"""
CodeGuardian AI - Python scope/symbol analysis (correctness layer).

Deterministic undefined-name detection over the Tree-sitter AST:
  PASS 1  collect definitions per scope (module + functions, with chains)
  PASS 2  collect identifier references in reference position
Report references with no visible definition and no builtin match.

Deliberately conservative to avoid false positives:
  * function bodies see the whole module scope (functions run later)
  * module-level code requires definitions on earlier-or-equal lines
  * keyword-argument names, attribute names, import aliases and
    definition names are NOT references
Only claims what static reasoning supports.
"""
from __future__ import annotations

import builtins

from ..core.ast_parser import ParseResult, walk, node_text, find_functions, FunctionInfo
from .security_rules import Finding

BUILTINS = set(dir(builtins)) | {
    "self", "cls", "__file__", "__name__", "__doc__", "__all__",
    "__version__", "__main__", "_", "__package__", "__spec__", "__loader__",
}

ASSIGN_TYPES = {"assignment", "augmented_assignment", "named_expression"}
DEF_STMTS = {"function_definition", "class_definition"}


def _collect_as_patterns(root, defs: set, source: bytes, def_lines: dict | None = None):
    """Collect aliases from as_pattern nodes (with X as f / except E as e)."""
    for n, _ in walk(root):
        if n.type == "as_pattern":
            alias = n.child_by_field_name("alias") or n.child_by_field_name("alternative")
            if alias is not None:
                for c, _ in walk(alias):     # as_pattern_target wraps the identifier
                    if c.type == "identifier":
                        nm = node_text(c, source)
                        defs.add(nm)
                        if def_lines is not None:
                            def_lines.setdefault(nm, n.start_point[0] + 1)


def _collect_target_names(node, defs: set, source: bytes):
    """Recursively collect identifiers defined by an assignment target."""
    if node is None:
        return
    t = node.type
    if t == "identifier":
        defs.add(node_text(node, source))
    elif t in {"pattern_list", "tuple_pattern", "list_pattern", "with_item"}:
        for c in node.children:
            _collect_target_names(c, defs, source)
    elif t in {"list_splat", " starred_expression"} or t == "list_splat_pattern":
        for c in node.children:
            _collect_target_names(c, defs, source)
    elif t == "subscript":
        pass          # d[k] = v defines nothing; d and k are references
    elif t == "attribute":
        pass
    # else: ignore exotic targets


def analyze_undefined_names(result: ParseResult) -> list[Finding]:
    source = result.source
    root = result.tree.root_node
    module_defs: set[str] = set()
    module_def_lines: dict[str, int] = {}
    func_defs: dict[int, set] = {}          # id(function node) -> defs
    parents: dict = {}                      # scope parenting

    # ---------------- PASS 1: definitions ----------------
    def collect_in_function(fn: FunctionInfo):
        defs: set[str] = set()
        params = fn.node.child_by_field_name("parameters")
        if params is not None:
            for n, _ in walk(params):
                if n.type == "identifier":
                    defs.add(node_text(n, source))
        _collect_as_patterns(fn.node, defs, source)
        for n, _ in walk(fn.node):
            t = n.type
            if t in {"function_definition", "class_definition"} and n is not fn.node:
                name = n.child_by_field_name("name")
                if name is not None:
                    defs.add(node_text(name, source))
            elif t == "assignment":
                _collect_target_names(n.child_by_field_name("left"), defs, source)
            elif t == "for_statement" and n is not None:
                _collect_target_names(n.child_by_field_name("left"), defs, source)
            elif t == "with_item":
                alt = n.child_by_field_name("alternative")
                if alt is not None:
                    _collect_target_names(alt, defs, source)
            elif t == "except_clause":
                kids = n.children
                for i, c in enumerate(kids):
                    if node_text(c, source) == "as" and i + 1 < len(kids):
                        for cc, _ in walk(kids[i + 1]):
                            if cc.type == "identifier":
                                defs.add(node_text(cc, source))
            elif t == "global_statement" or t == "nonlocal_statement":
                for c in n.children:
                    if c.type == "identifier":
                        defs.add(node_text(c, source))
            elif t == "import_statement":
                for clause in n.children:
                    if clause.type == "dotted_name":
                        first = clause.children[0]
                        if first.type == "identifier":
                            defs.add(node_text(first, source))
                    elif clause.type == "aliased_import":
                        alias = clause.child_by_field_name("alias")
                        if alias is not None:
                            defs.add(node_text(alias, source))
            elif t == "import_from_statement":
                module_name = n.child_by_field_name("module_name")
                module_name_id = module_name.id if module_name is not None else None
                for c in n.children:
                    if c.type == "aliased_import":
                        alias = c.child_by_field_name("alias")
                        if alias is not None:
                            defs.add(node_text(alias, source))
                    elif c.type in {"dotted_name", "identifier"} and c.id != module_name_id:
                        # from X.Y import z  -> binds z; the module path itself
                        # (X.Y, matched by id above) defines nothing
                        defs.add(node_text(c, source))
            elif t == "for_in_clause":   # comprehension scope
                _collect_target_names(n.child_by_field_name("left"), defs, source)
        func_defs[fn.node.id] = defs

    def _target_names(node, source):
        out: list[str] = []
        if node is None:
            return out
        for n, _ in walk(node):
            if n.type == "identifier":
                out.append(node_text(n, source))
        return out

    # module-level definitions (walk root but not inside functions twice)
    functions = find_functions(result.tree, source)
    func_nodes = {f.node.id for f in functions}

    def is_inside_function(node) -> bool:
        cur = node.parent
        while cur is not None:
            if cur.id in func_nodes:
                return True
            cur = cur.parent
        return False

    for f in functions:
        collect_in_function(f)

    _collect_as_patterns(root, module_defs, source, module_def_lines)

    for n, _ in walk(root):
        if is_inside_function(n) and n.type not in DEF_STMTS:
            continue
        t = n.type
        if t in DEF_STMTS:
            name = n.child_by_field_name("name")
            if name is not None:
                module_defs.add(node_text(name, source))
                module_def_lines.setdefault(node_text(name, source), n.start_point[0] + 1)
        elif t == "assignment":
            names = _target_names(n.child_by_field_name("left"), source)
            for nm in names:
                module_defs.add(nm)
                module_def_lines.setdefault(nm, n.start_point[0] + 1)
        elif t == "for_statement":
            left = n.child_by_field_name("left")
            for nm in _target_names(left, source):
                module_defs.add(nm)
                module_def_lines.setdefault(nm, n.start_point[0] + 1)
        elif t == "import_statement":
            for clause in n.children:
                if clause.type == "dotted_name" and clause.children:
                    module_defs.add(node_text(clause.children[0], source))
                elif clause.type == "aliased_import":
                    alias = clause.child_by_field_name("alias")
                    if alias is not None:
                        module_defs.add(node_text(alias, source))
        elif t == "import_from_statement":
            module_name = n.child_by_field_name("module_name")
            module_name_id = module_name.id if module_name is not None else None
            for c in n.children:
                if c.type == "aliased_import":
                    alias = c.child_by_field_name("alias")
                    if alias is not None:
                        module_defs.add(node_text(alias, source))
                        module_def_lines.setdefault(node_text(alias, source), n.start_point[0] + 1)
                elif c.type in {"dotted_name", "identifier"} and c.id != module_name_id:
                    nm = node_text(c, source)
                    module_defs.add(nm)
                    module_def_lines.setdefault(nm, n.start_point[0] + 1)
        elif t == "with_item":
            alt = n.child_by_field_name("alternative")
            if alt is not None:
                for nm in _target_names(alt, source):
                    module_defs.add(nm)
                    module_def_lines.setdefault(nm, n.start_point[0] + 1)
        elif t in {"global_statement", "nonlocal_statement"}:
            for c in n.children:
                if c.type == "identifier":
                    module_defs.add(node_text(c, source))


    # ---------------- PASS 2: references ----------------
    findings: list[Finding] = []
    seen: set[tuple] = set()

    def owner_function(node):
        cur = node.parent
        while cur is not None:
            if cur.type == "function_definition":
                return cur
            cur = cur.parent
        return None

    def skip_reference(n) -> bool:
        p = n.parent
        if p is None:
            return True
        pt = p.type
        if pt in {"import_statement", "import_from_statement", "dotted_name",
                  "aliased_import", "keyword_argument", "attribute",
                  "global_statement", "nonlocal_statement", "as_pattern"}:
            # attribute: only the BASE is a reference (handled below)
            if pt == "attribute":
                return p.child_by_field_name("object") is not n
            return True
        if pt in DEF_STMTS and p.child_by_field_name("name") is n:
            return True
        if pt == "function_declarator" or pt == "lambda":
            params = p.child_by_field_name("parameters")
            if params is not None and n.parent is params:
                return True
        if pt == "parameters":
            return True
        if pt in {"default_parameter", "typed_parameter", "typed_default_parameter"}:
            # parameter name (first identifier child) is a def, annotations/defaults are refs
            return p.children and p.children[0] is n and n.type == "identifier"
        return False

    for n, _ in walk(root):
        if n.type != "identifier":
            continue
        if skip_reference(n):
            continue
        name = node_text(n, source)
        if name in BUILTINS or name.startswith("__"):
            continue
        line = n.start_point[0] + 1
        owner = owner_function(n)
        if owner is not None:
            visible = set(func_defs.get(owner.id, set()))
            cur = owner
            depth = 0
            while cur is not None and depth < 12:
                encl = None
                gcur = cur.parent
                while gcur is not None:
                    if gcur.type == "function_definition":
                        encl = gcur
                        break
                    gcur = gcur.parent
                if encl is None:
                    break
                visible |= func_defs.get(encl.id, set())
                cur = encl
                depth += 1
            visible |= module_defs
            if name not in visible:
                key = (name, line)
                if key not in seen:
                    seen.add(key)
                    findings.append(Finding(
                        "CG-C110", "correctness",
                        f"Undefined variable '{name}' — NameError when this code runs",
                        "high", line, line,
                        source_lines(result, line), "", 0.85))
        else:
            defined = name in module_defs and module_def_lines.get(name, 10**9) <= line
            if not defined:
                key = (name, line)
                if key not in seen:
                    seen.add(key)
                    findings.append(Finding(
                        "CG-C110", "correctness",
                        f"Undefined variable '{name}' — NameError when this code runs",
                        "high", line, line,
                        source_lines(result, line), "", 0.9))

    order = {"critical": 4, "high": 3, "medium": 2, "low": 1}
    findings.sort(key=lambda f: (f.line, -order[f.severity]))
    return findings


_SRC_LINES: dict = {"key": None, "lines": None}


def source_lines(result: ParseResult, line: int, end: int | None = None) -> str:
    key = id(result.source)
    if _SRC_LINES["key"] != key:
        _SRC_LINES["key"] = key
        _SRC_LINES["lines"] = result.source.decode("utf-8", errors="replace").splitlines()
    text = _SRC_LINES["lines"]
    return "\n".join(text[max(0, line - 1):min(len(text), end or line)])
