"""
CodeGuardian AI - JavaScript-specific AST feature extraction (Phase 7b).

Mirrors feature_extractor_c.py's approach: a dedicated, smaller feature set
built on PACKS["javascript"]'s own node-type maps (app/core/languages.py),
rather than reusing feature_extractor.py's Python-grammar-specific node
types (function_definition, elif_clause, except_clause, ... none of which
exist in the JS grammar). Training (standalone CVEfixes function strings)
and any future inference path extract identical features from identical
node types, same guarantee the Python/C parity tests already lock in.

Used by: app/ml/train_cvefixes.py (training only, for now - predictor.py
is not wired to call this at request time until Phase 7b's numbers are
reviewed and the registry's "javascript.active" is deliberately flipped).
"""
from __future__ import annotations

from tree_sitter import Node

from .ast_parser import walk, node_text, call_name
from .languages import PACKS

_JS = PACKS["javascript"]

BOOL_OPS = {"&&", "||"}
COMPARE_OPS = {"==", "!=", "===", "!==", "<", ">", "<=", ">="}
ASSIGN_TYPES = {"assignment_expression", "augmented_assignment_expression"}

FEATURE_ORDER = [
    "n_lines", "n_params", "complexity", "n_branches", "n_loops", "n_returns",
    "n_calls", "n_bool_ops", "n_compares", "n_assignments", "n_strings",
    "n_template_strings", "n_literals", "n_try_catch", "n_arrow_functions",
    "max_nesting", "graph_nodes", "graph_leaves", "graph_max_fanout",
    "graph_avg_fanout", "identifiers", "avg_ident_len", "camel_case_ratio",
    "short_idents",
]


def _find_first(node: Node, types: set[str]) -> Node | None:
    for n, _ in walk(node):
        if n.type in types:
            return n
    return None


def _count_params(fn_node: Node) -> int:
    params = fn_node.child_by_field_name("parameters")
    if params is not None:
        return sum(1 for c in params.children if c.type not in ("(", ")", ","))
    single = fn_node.child_by_field_name("parameter")   # bare `x => ...`
    return 1 if single is not None else 0


def extract_js_function_features(fn_node: Node, source: bytes) -> dict:
    """Feature vector for one JS function node (function_declaration,
    method_definition, arrow_function, function_expression or
    generator_function_declaration) - single walk, same style as
    extract_c_function_features."""
    n_bool_ops = n_compares = n_assignments = n_try_catch = n_arrow = 0
    ident_lengths: list[int] = []
    ident_camel = 0
    ident_short = 0
    graph_nodes = graph_leaves = 0
    degree_sum = 0
    max_fanout = 0
    max_depth = 0
    counts: dict[str, int] = {}

    stack = [(fn_node, 0)]
    while stack:
        current, depth = stack.pop()
        t = current.type
        counts[t] = counts.get(t, 0) + 1
        kids = current.children
        n_kids = len(kids)
        graph_nodes += 1
        degree_sum += n_kids
        if n_kids > max_fanout:
            max_fanout = n_kids
        if n_kids == 0:
            graph_leaves += 1
        if depth > max_depth:
            max_depth = depth

        if t == "identifier" or t == "property_identifier" or t == "shorthand_property_identifier":
            name = node_text(current, source)
            ident_lengths.append(len(name))
            if len(name) > 1 and name[0].islower() and any(c.isupper() for c in name[1:]):
                ident_camel += 1
            if len(name) <= 2:
                ident_short += 1
        elif t == "binary_expression":
            op = current.child_by_field_name("operator")
            op_text = node_text(op, source) if op is not None else ""
            if op_text in BOOL_OPS:
                n_bool_ops += 1
            elif op_text in COMPARE_OPS:
                n_compares += 1
        elif t in ASSIGN_TYPES:
            n_assignments += 1
        elif t == "catch_clause":
            n_try_catch += 1
        elif t == "arrow_function" and current is not fn_node:
            n_arrow += 1

        for child in reversed(kids):
            stack.append((child, depth + 1))

    def c(*types) -> int:
        return sum(counts.get(t, 0) for t in types)

    n_idents = len(ident_lengths)
    n_branches = c(*_JS.branches)
    n_loops = c(*_JS.loops)
    complexity = 1 + n_branches + n_loops + n_bool_ops

    return {
        "n_lines": fn_node.end_point[0] - fn_node.start_point[0] + 1,
        "n_params": _count_params(fn_node),
        "complexity": complexity,
        "n_branches": n_branches,
        "n_loops": n_loops,
        "n_returns": c(*_JS.returns),
        "n_calls": c(*_JS.calls),
        "n_bool_ops": n_bool_ops,
        "n_compares": n_compares,
        "n_assignments": n_assignments,
        "n_strings": c(*_JS.strings),
        "n_template_strings": c("template_string"),
        "n_literals": c(*_JS.strings, *_JS.integers, *_JS.booleans),
        "n_try_catch": n_try_catch,
        "n_arrow_functions": n_arrow,
        "max_nesting": max_depth,
        "graph_nodes": graph_nodes,
        "graph_leaves": graph_leaves,
        "graph_max_fanout": max_fanout,
        "graph_avg_fanout": round(degree_sum / graph_nodes, 3) if graph_nodes else 0.0,
        "identifiers": n_idents,
        "avg_ident_len": round(sum(ident_lengths) / n_idents, 2) if n_idents else 0.0,
        "camel_case_ratio": round(ident_camel / n_idents, 3) if n_idents else 0.0,
        "short_idents": ident_short,
    }


def parse_snippet_function(func_text: str) -> tuple[Node, bytes] | None:
    """Parse a STANDALONE function string (as CVEfixes rows are) and return
    its outermost function node + the source bytes it was parsed from.
    Returns None if no recognised JS function node is found.

    CVEfixes method_change rows for class methods are extracted straight
    from the class body's source span, e.g. `foo(a, b) { ... }` with no
    leading `function`/`=>` - valid as a class member but not as a
    standalone top-level statement, so a plain parse of that text alone
    finds no function node. Retrying inside a throwaway `class` wrapper
    recovers exactly that case; a snippet that still has no function node
    after that genuinely isn't one (returns None, same as the C extractor's
    "no function_definition found" case - the caller drops the row).
    Exposed separately from extract_js_features_from_snippet so callers
    (train_cvefixes.py) that also need taint_features.extract_js_taint_features
    on the SAME node don't have to re-parse the snippet twice."""
    source = func_text.encode("utf-8", errors="replace")
    tree = _JS.parser.parse(source)
    fn_node = _find_first(tree.root_node, _JS.functions)
    if fn_node is not None:
        return fn_node, source

    wrapped = ("class __CodeGuardianWrapper__ {\n" + func_text + "\n}").encode("utf-8", errors="replace")
    tree = _JS.parser.parse(wrapped)
    fn_node = _find_first(tree.root_node, _JS.functions)
    if fn_node is None:
        return None
    return fn_node, wrapped


def extract_js_features_from_snippet(func_text: str) -> dict | None:
    """Convenience wrapper: parse_snippet_function + extract_js_function_features."""
    found = parse_snippet_function(func_text)
    if found is None:
        return None
    fn_node, source = found
    return extract_js_function_features(fn_node, source)
