"""
CodeGuardian AI - C-specific AST feature extraction.

A separate, smaller feature set from feature_extractor.py's Python-only 45
features (C has no exceptions, decorators, comprehensions, etc., and has
memory/pointer idioms Python doesn't). Built on the SAME node-type maps as
`PACKS["c"]` (app/core/languages.py) so training (on standalone DiverseVul
function snippets) and inference (on a function node pulled out of a full
file's AST) extract identical features from identical node types.

Used by:
  * app/ml/train_c.py          - training on DiverseVul function strings
  * app/analysis/pipeline.py   - inference on C files (via ml/predictor.py's
                                  per-language routing)
"""
from __future__ import annotations

from typing import Callable

from tree_sitter import Node

from .ast_parser import ParseResult, walk, node_text, call_name
from .languages import PACKS

_C = PACKS["c"]

BOOL_OPS = {"&&", "||"}
COMPARE_OPS = {"==", "!=", "<", ">", "<=", ">="}
ASSIGN_TYPES = {"assignment_expression"}
POINTER_TYPES = {"pointer_expression"}
SUBSCRIPT_TYPES = {"subscript_expression"}
CAST_TYPES = {"cast_expression"}
GOTO_TYPES = {"goto_statement"}
SIZEOF_NAMES = {"sizeof"}

UNSAFE_CALLS = {
    "strcpy", "strcat", "sprintf", "vsprintf", "gets", "scanf",
    "memcpy", "memmove", "strncpy", "strncat", "alloca",
}
MEMORY_CALLS = {"malloc", "calloc", "realloc", "free"}

FEATURE_ORDER = [
    "n_lines", "n_params", "complexity", "n_branches", "n_loops", "n_returns",
    "n_calls", "n_bool_ops", "n_compares", "n_assignments", "n_strings",
    "n_literals", "n_pointer_derefs", "n_subscript", "n_casts", "n_goto",
    "n_sizeof", "unsafe_calls", "memory_calls", "max_nesting",
    "graph_nodes", "graph_leaves", "graph_max_fanout", "graph_avg_fanout",
    "identifiers", "avg_ident_len", "snake_case_ratio", "short_idents",
]


def _find_first(node: Node, types: set[str]) -> Node | None:
    for n, _ in walk(node):
        if n.type in types:
            return n
    return None


def _count_params(fn_node: Node) -> int:
    declarator = fn_node.child_by_field_name("declarator")
    if declarator is None:
        return 0
    params = None
    for n, _ in walk(declarator):
        if n.type == "parameter_list":
            params = n
            break
    if params is None:
        return 0
    return sum(1 for c in params.children if c.type == "parameter_declaration")


def extract_c_function_features(fn_node: Node, source: bytes, pack=_C) -> dict:
    """Feature vector for one `function_definition` node - single walk.

    `pack` defaults to C's own node-type sets (branches/loops/returns) so
    every existing call site (training on DiverseVul C snippets, C inference)
    is unaffected. Pass PACKS["cpp"] to extract from a REAL C++ function
    instead - the generic counters below (call_expression, binary_expression,
    assignment_expression, cast_expression, ...) use node type names that are
    identical in both grammars, but C's branches/loops/returns sets lack
    `for_range_loop` and the try/catch node types, so without this a C++
    function's complexity/n_branches/n_loops/n_returns would silently
    undercount range-based for loops."""
    n_bool_ops = n_compares = n_assignments = n_casts = n_goto = n_sizeof = 0
    unsafe_calls = memory_calls = 0
    ident_lengths: list[int] = []
    ident_under = 0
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

        if t == "identifier" or t == "field_identifier":
            name = node_text(current, source)
            ident_lengths.append(len(name))
            if "_" in name:
                ident_under += 1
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
        elif t in CAST_TYPES:
            n_casts += 1
        elif t in GOTO_TYPES:
            n_goto += 1
        elif t == "call_expression":
            cname = call_name(current, source)
            base = cname.rsplit(".", 1)[-1] if cname else ""
            if base in SIZEOF_NAMES:
                n_sizeof += 1
            if base in UNSAFE_CALLS:
                unsafe_calls += 1
            if base in MEMORY_CALLS:
                memory_calls += 1
        elif t == "sizeof_expression":
            n_sizeof += 1

        for child in reversed(kids):
            stack.append((child, depth + 1))

    def c(*types) -> int:
        return sum(counts.get(t, 0) for t in types)

    n_idents = len(ident_lengths)
    n_branches = c(*pack.branches)
    n_loops = c(*pack.loops)
    complexity = 1 + n_branches + n_loops + n_bool_ops

    return {
        "n_lines": fn_node.end_point[0] - fn_node.start_point[0] + 1,
        "n_params": _count_params(fn_node),
        "complexity": complexity,
        "n_branches": n_branches,
        "n_loops": n_loops,
        "n_returns": c(*pack.returns),
        "n_calls": c("call_expression"),
        "n_bool_ops": n_bool_ops,
        "n_compares": n_compares,
        "n_assignments": n_assignments,
        "n_strings": c(*pack.strings),
        "n_literals": c(*pack.integers, *pack.booleans, *pack.strings),
        "n_pointer_derefs": c(*POINTER_TYPES),
        "n_subscript": c(*SUBSCRIPT_TYPES),
        "n_casts": n_casts,
        "n_goto": n_goto,
        "n_sizeof": n_sizeof,
        "unsafe_calls": unsafe_calls,
        "memory_calls": memory_calls,
        "max_nesting": max_depth,
        "graph_nodes": graph_nodes,
        "graph_leaves": graph_leaves,
        "graph_max_fanout": max_fanout,
        "graph_avg_fanout": round(degree_sum / graph_nodes, 3) if graph_nodes else 0.0,
        "identifiers": n_idents,
        "avg_ident_len": round(sum(ident_lengths) / n_idents, 2) if n_idents else 0.0,
        "snake_case_ratio": round(ident_under / n_idents, 3) if n_idents else 0.0,
        "short_idents": ident_short,
    }


def _function_name(fn: Node, source: bytes) -> str:
    """Name extraction across the C grammar's two function-declarator shapes
    (plain `name(...)` and pointer-returning `*name(...)`)."""
    decl = fn.child_by_field_name("declarator")
    if decl is None:
        return "<anonymous>"
    inner = decl.child_by_field_name("declarator")
    target = inner if inner is not None else decl
    if target.type in {"identifier", "field_identifier"}:
        return node_text(target, source)
    return node_text(decl, source).split("(")[0].replace("*", "").strip() or "<anonymous>"


def c_hotspots(result: ParseResult, predict_fn: Callable[[dict], float]) -> list[dict]:
    """Per-function hotspots for C using the REAL trained model (`predict_fn`,
    normally Predictor.predict_c_function) - the ml-routed counterpart to
    `core.languages.generic_hotspots`'s heuristic. Caller (pipeline.py) only
    takes this path when a C model is actually loaded; falls back to
    generic_hotspots otherwise, so a missing model file never breaks C
    analysis."""
    out = []
    root = result.tree.root_node
    for fn in (n for n, _ in walk(root) if n.type == "function_definition"):
        name = _function_name(fn, result.source)
        feats = extract_c_function_features(fn, result.source)
        prob = predict_fn(feats)
        n_lines = fn.end_point[0] - fn.start_point[0] + 1

        reasons = []
        if feats["unsafe_calls"]:
            reasons.append(f"{feats['unsafe_calls']} call(s) to unsafe C function(s) (strcpy/gets/sprintf/...)")
        if feats["complexity"] >= 8:
            reasons.append(f"high complexity ({feats['complexity']})")
        if feats["n_loops"] >= 2:
            reasons.append(f"{feats['n_loops']} loops")
        if feats["max_nesting"] >= 10:
            reasons.append(f"deep nesting ({feats['max_nesting']} levels)")
        if feats["memory_calls"]:
            reasons.append(f"{feats['memory_calls']} manual memory management call(s)")
        if feats["n_pointer_derefs"] >= 3:
            reasons.append(f"{feats['n_pointer_derefs']} pointer dereferences")
        if not reasons:
            reasons.append("structurally simple, low signal")

        out.append({
            "name": f"{name}()",
            "line": fn.start_point[0] + 1,
            "end_line": fn.end_point[0] + 1,
            "lines": n_lines,
            "params": feats["n_params"],
            "complexity": feats["complexity"],
            "probability": round(prob, 3),
            "risk_level": "HIGH" if prob >= 0.6 else "MEDIUM" if prob >= 0.4 else "LOW",
            "reasons": reasons,
        })
    out.sort(key=lambda h: -h["probability"])
    return out


def extract_c_features_from_snippet(func_text: str) -> dict | None:
    """Parse a STANDALONE function string (as DiverseVul rows are) and
    extract features from its function_definition node. Returns None if no
    function_definition is found (shouldn't happen post-prepare_diversevul's
    filter, but defensive for direct callers)."""
    source = func_text.encode("utf-8", errors="replace")
    parser = _C.parser
    tree = parser.parse(source)
    fn_node = _find_first(tree.root_node, {"function_definition"})
    if fn_node is None:
        return None
    return extract_c_function_features(fn_node, source)
