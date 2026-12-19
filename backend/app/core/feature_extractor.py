"""
CodeGuardian AI - AST feature extraction.

Extracts structural + complexity features from the Tree-sitter AST.
These features feed the XGBoost bug-prediction model and the dashboard.

Two granularities:
  * function-level features  -> per-function bug probability (hotspots)
  * file-level features      -> overall bug probability / metrics cards

A set of "graph features" (branching factor, degree stats, leaf ratio) are
derived by treating the AST as a directed graph - the same signals a Graph
Neural Network would aggregate over message passing, distilled into scalar
statistics so inference stays fast and dependency-light.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Optional

from tree_sitter import Node, Tree

from .ast_parser import ParseResult, FunctionInfo, walk, node_text, call_name, find_functions

# ---------------------------------------------------------------- node groups

BRANCH_TYPES = {"if_statement", "elif_clause", "conditional_expression"}
LOOP_TYPES = {"for_statement", "while_statement"}
TRY_TYPES = {"try_statement"}
EXCEPT_TYPES = {"except_clause"}
FUNC_DEF_TYPES = {"function_definition", "lambda"}
IMPORT_TYPES = {"import_statement", "import_from_statement"}
COMMENT_TYPES = {"comment"}
BOOL_OP_TYPES = {"boolean_operator"}
COMPARE_TYPES = {"comparison_operator"}
STRING_TYPES = {"string"}
LITERAL_TYPES = {"integer", "float", "string", "none", "true", "false"}
CONTAINER_TYPES = {"list", "dictionary", "set", "tuple"}
AUGASSIGN_TYPES = {"augmented_assignment"}
RETURN_TYPES = {"return_statement"}
RAISE_TYPES = {"raise_statement"}
ASSERT_TYPES = {"assert_statement"}
DEL_TYPES = {"delete_statement"}
GLOBAL_TYPES = {"global_statement", "nonlocal_statement"}
PASS_TYPES = {"pass_statement"}
WITH_TYPES = {"with_statement"}
LAMBDA_TYPES = {"lambda"}
COMPREHENSION_TYPES = {"list_comprehension", "dict_comprehension", "set_comprehension", "generator_expression"}
AWAIT_TYPES = {"await"}
ATTRIBUTE_TYPES = {"attribute"}
SUBSCRIPT_TYPES = {"subscript"}
YIELD_TYPES = {"yield"}
LOG_CALL_PARTS = {"warning", "error", "info", "debug", "exception", "critical"}

MAGIC_NUMBER_EXEMPT = {"0", "1", "2", "-1", "100"}


# ---------------------------------------------------------------- collection

def _count_nodes(node: Node, types: set[str]) -> int:
    return sum(1 for n, _ in walk(node) if n.type in types)


def _max_depth(node: Node) -> int:
    depth = 0
    for _, d in walk(node):
        depth = max(depth, d)
    return depth


def _degree_stats(root: Node) -> dict:
    """Treat the AST fragment as a graph; return topology statistics."""
    total = internal = leaves = 0
    degree_sum = degree_max = 0
    for n, _ in walk(root):
        child_count = len(n.children)
        total += 1
        degree_sum += child_count
        degree_max = max(degree_max, child_count)
        if child_count == 0:
            leaves += 1
        else:
            internal += 1
    return {
        "graph_nodes": total,
        "graph_internal": internal,
        "graph_leaves": leaves,
        "graph_max_fanout": degree_max,
        "graph_avg_fanout": round(degree_sum / total, 3) if total else 0.0,
        "graph_leaf_ratio": round(leaves / total, 3) if total else 0.0,
    }


def _identifier_stats(root: Node, source: bytes) -> dict:
    lengths: list[int] = []
    underscores = 0
    short_names = 0
    for n, _ in walk(root):
        if n.type == "identifier":
            name = node_text(n, source)
            lengths.append(len(name))
            if "_" in name:
                underscores += 1
            if len(name) <= 2:
                short_names += 1
    count = len(lengths)
    return {
        "identifiers": count,
        "avg_ident_len": round(sum(lengths) / count, 2) if count else 0.0,
        "snake_case_ratio": round(underscores / count, 3) if count else 0.0,
        "short_idents": short_names,
    }


def _cyclomatic_complexity(fn_node: Node) -> int:
    """Extended McCabe: 1 + decisions. Operates on AST node counts."""
    complexity = 1
    for n, _ in walk(fn_node):
        t = n.type
        if t in BRANCH_TYPES or t in LOOP_TYPES or t in EXCEPT_TYPES:
            complexity += 1
        elif t in BOOL_OP_TYPES:
            complexity += 1
        elif t == "case_clause":
            complexity += 1
    return complexity


def _naked_calls(fn_node: Node, source: bytes, names: set[str], dotted: bool = False) -> int:
    """Count calls whose (dotted) name intersects `names`.

    dotted=True matches the last segment, e.g. logger.warning -> 'warning'.
    """
    hits = 0
    for n, _ in walk(fn_node):
        if n.type == "call":
            name = call_name(n, source)
            if dotted:
                if name.rsplit(".", 1)[-1] in names:
                    hits += 1
            elif name in names:
                hits += 1
    return hits


def extract_function_features(fn: FunctionInfo, source: bytes) -> dict:
    """Feature vector for a single function - SINGLE PASS over its subtree
    (large-file performance: one walk instead of ~28)."""
    node = fn.node
    counts: dict[str, int] = {}
    ident_lengths: list[int] = []
    ident_under = 0
    ident_short = 0
    magic_numbers = 0
    graph_nodes = graph_leaves = 0
    degree_sum = 0
    max_fanout = 0
    max_depth = 0
    call_count = 0
    has_mutable_default = 0

    params = node.child_by_field_name("parameters")
    if params is not None:
        for child, _ in walk(params):
            if child.type in {"default_parameter", "typed_default_parameter"}:
                text = node_text(child, source)
                if "=" in text and ("[]" in text or "{}" in text or "set()" in text):
                    has_mutable_default = 1

    stack = [(node, 0)]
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
        if t == "identifier":
            name = node_text(current, source)
            ident_lengths.append(len(name))
            if "_" in name:
                ident_under += 1
            if len(name) <= 2:
                ident_short += 1
        elif t == "integer":
            if node_text(current, source) not in MAGIC_NUMBER_EXEMPT:
                magic_numbers += 1
        elif t == "call":
            call_count += 1
            cname = call_name(current, source)
            base = cname.rsplit(".", 1)[-1]
            if cname in {"eval", "exec", "compile"}:
                counts["_eval_exec"] = counts.get("_eval_exec", 0) + 1
            if base in {"system", "popen", "run", "Popen", "call", "check_output"}:
                counts["_shell"] = counts.get("_shell", 0) + 1
            if base in LOG_CALL_PARTS:
                counts["_logging"] = counts.get("_logging", 0) + 1
        for child in reversed(kids):
            stack.append((child, depth + 1))

    def c(*types) -> int:
        return sum(counts.get(t, 0) for t in types)

    n_idents = len(ident_lengths)
    complexity = 1 + c(*BRANCH_TYPES, *LOOP_TYPES, *EXCEPT_TYPES, *BOOL_OP_TYPES) + counts.get("case_clause", 0)
    graph_internal = graph_nodes - graph_leaves
    return {
        "n_lines": node.end_point[0] - node.start_point[0] + 1,
        "n_params": fn.params,
        "n_decorators": fn.decorators,
        "complexity": complexity,
        "n_branches": c(*BRANCH_TYPES),
        "n_loops": c(*LOOP_TYPES),
        "n_try": c(*TRY_TYPES),
        "n_except": c(*EXCEPT_TYPES),
        "n_returns": c(*RETURN_TYPES),
        "n_raises": c(*RAISE_TYPES),
        "n_asserts": c(*ASSERT_TYPES),
        "n_calls": call_count,
        "n_bool_ops": c(*BOOL_OP_TYPES),
        "n_compares": c(*COMPARE_TYPES),
        "n_strings": c(*STRING_TYPES),
        "n_literals": c(*LITERAL_TYPES),
        "n_containers": c(*CONTAINER_TYPES),
        "n_aug_assign": c(*AUGASSIGN_TYPES),
        "n_imports": c(*IMPORT_TYPES),
        "n_del": c(*DEL_TYPES),
        "n_global": c(*GLOBAL_TYPES),
        "n_pass": c(*PASS_TYPES),
        "n_with": c(*WITH_TYPES),
        "n_lambda": c(*LAMBDA_TYPES),
        "n_comprehensions": c(*COMPREHENSION_TYPES),
        "n_await": c(*AWAIT_TYPES),
        "n_yield": c(*YIELD_TYPES),
        "n_attributes": c(*ATTRIBUTE_TYPES),
        "n_subscript": c(*SUBSCRIPT_TYPES),
        "n_logging": counts.get("_logging", 0),
        "magic_numbers": magic_numbers,
        "max_nesting": max_depth,
        "has_mutable_default": has_mutable_default,
        "eval_exec_calls": counts.get("_eval_exec", 0),
        "shell_calls": counts.get("_shell", 0),
        "graph_nodes": graph_nodes,
        "graph_internal": graph_internal,
        "graph_leaves": graph_leaves,
        "graph_max_fanout": max_fanout,
        "graph_avg_fanout": round(degree_sum / graph_nodes, 3) if graph_nodes else 0.0,
        "graph_leaf_ratio": round(graph_leaves / graph_nodes, 3) if graph_nodes else 0.0,
        "identifiers": n_idents,
        "avg_ident_len": round(sum(ident_lengths) / n_idents, 2) if n_idents else 0.0,
        "snake_case_ratio": round(ident_under / n_idents, 3) if n_idents else 0.0,
        "short_idents": ident_short,
    }


def extract_file_features(result: ParseResult, fn_features: list[dict] | None = None) -> dict:
    """Feature vector + metrics for an entire file."""
    root = result.tree.root_node
    source = result.source
    text = source.decode("utf-8", errors="replace")
    all_lines = text.splitlines()
    code_lines = sum(1 for l in all_lines if l.strip() and not l.strip().startswith("#"))

    functions = find_functions(result.tree, source)
    fn_features = fn_features if fn_features is not None else [extract_function_features(fn, source) for fn in functions]
    complexities = [f["complexity"] for f in fn_features] or [0]
    fn_lines = [f["n_lines"] for f in fn_features] or [0]

    comment_count = _count_nodes(root, COMMENT_TYPES)
    graph = _degree_stats(root)
    idents = _identifier_stats(root, source)

    metrics = {
        "lines": len(all_lines),
        "code_lines": code_lines,
        "comment_lines": comment_count,
        "comment_ratio": round(comment_count / max(code_lines, 1), 3),
        "num_functions": len(functions),
        "num_classes": _count_nodes(root, {"class_definition"}),
        "num_imports": _count_nodes(root, IMPORT_TYPES),
        "total_ast_nodes": graph["graph_nodes"],
        "ast_max_depth": graph["graph_nodes"] and _max_depth(root),
        "avg_complexity": round(sum(complexities) / len(complexities), 2),
        "max_complexity": max(complexities),
        "avg_function_length": round(sum(fn_lines) / len(fn_lines), 1) if fn_lines else 0.0,
        "max_function_length": max(fn_lines),
        "total_loops": sum(f["n_loops"] for f in fn_features),
        "total_try_except": sum(f["n_try"] for f in fn_features),
        **{f"file_{k}": v for k, v in graph.items()},
        **{f"file_{k}": v for k, v in idents.items()},
    }
    return metrics


#: Canonical, code-defined feature order for the Python model (45 features,
#: alphabetically sorted keys of `extract_function_features`'s own return
#: dict). This is the single source of truth training and inference both
#: build their vectors from - `tests/test_model_registry.py` fails the
#: build if a shipped `feature_order.json` ever drifts from this list.
FEATURE_ORDER = sorted({
    "n_lines", "n_params", "n_decorators", "complexity", "n_branches", "n_loops",
    "n_try", "n_except", "n_returns", "n_raises", "n_asserts", "n_calls",
    "n_bool_ops", "n_compares", "n_strings", "n_literals", "n_containers",
    "n_aug_assign", "n_imports", "n_del", "n_global", "n_pass", "n_with",
    "n_lambda", "n_comprehensions", "n_await", "n_yield", "n_attributes",
    "n_subscript", "n_logging", "magic_numbers", "max_nesting",
    "has_mutable_default", "eval_exec_calls", "shell_calls", "graph_nodes",
    "graph_internal", "graph_leaves", "graph_max_fanout", "graph_avg_fanout",
    "graph_leaf_ratio", "identifiers", "avg_ident_len", "snake_case_ratio",
    "short_idents",
})


def features_to_vector(features: dict, order: list[str]) -> list[float]:
    """Map a feature dict to a fixed-order numeric vector for the model."""
    return [float(features.get(k, 0)) for k in order]
