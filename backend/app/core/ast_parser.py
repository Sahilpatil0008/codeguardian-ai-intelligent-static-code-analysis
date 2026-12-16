"""
CodeGuardian AI - Tree-sitter based AST parser.

Converts Python source code into a Tree-sitter Abstract Syntax Tree and
provides convenient walk/query helpers used by the feature extractor and
the security rule engine.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Iterator, Optional

import tree_sitter_python as tspython
from tree_sitter import Language, Node, Parser, Tree

PY_LANGUAGE = Language(tspython.language())

# tree-sitter's C library is NOT thread-safe for concurrent parse() calls on
# ONE Parser instance - the GitHub repo-scan path (github_scan.py) analyzes
# several files at once in a bounded thread pool, so every parser (and every
# memo cache below) must be per-thread, not a shared module-level singleton.
_LOCAL = threading.local()


def _parser() -> Parser:
    if not hasattr(_LOCAL, "py_parser"):
        _LOCAL.py_parser = Parser(PY_LANGUAGE)
    return _LOCAL.py_parser


FUNCTION_TYPES = {"function_definition"}
CLASS_TYPES = {"class_definition"}


@dataclass
class FunctionInfo:
    """A function (or method) extracted from the AST."""

    name: str
    node: Node
    start_line: int          # 1-based
    end_line: int            # 1-based, inclusive
    params: int
    decorators: int = 0
    is_method: bool = False
    parent_class: Optional[str] = None


@dataclass
class ParseResult:
    tree: Tree
    source: bytes
    had_errors: bool = False
    error_lines: list[int] = field(default_factory=list)


def parse_code(source: str) -> ParseResult:
    """Parse Python source into a Tree-sitter AST."""
    src = source.encode("utf-8") if isinstance(source, str) else source
    tree = _parser().parse(src)
    errors: list[int] = []

    def _collect_errors(node: Node) -> None:
        if node.type == "ERROR" or node.is_missing:
            errors.append(node.start_point[0] + 1)
        for child in node.children:
            _collect_errors(child)

    _collect_errors(tree.root_node)
    return ParseResult(tree=tree, source=src, had_errors=bool(errors), error_lines=sorted(set(errors)))


def walk(node: Node, max_depth: int = 200) -> Iterator[tuple[Node, int]]:
    """Depth-first traversal yielding (node, depth) pairs.

    Memoized per root node: rules/features/scope all walk the same trees, and
    Python-level iteration is the large-file bottleneck - materialize once.
    The cache lives on `_LOCAL` (thread-local): a repo scan analyzes several
    files concurrently in a bounded thread pool, and a plain module-level
    dict here would let one thread's cache entry get clobbered by another's
    between the `is None` check and the write - not just a cache miss, but a
    real race since `node.id` values are only unique within one parse."""
    memo = getattr(_LOCAL, "walk_memo", None)
    if memo is None:
        memo = _LOCAL.walk_memo = {}
    key = node.id
    cached = memo.get(key)
    if cached is None:
        out: list[tuple[Node, int]] = []
        stack: list[tuple[Node, int]] = [(node, 0)]
        while stack:
            current, depth = stack.pop()
            out.append((current, depth))
            if depth < max_depth:
                for child in reversed(current.children):
                    stack.append((child, depth + 1))
        # single-entry cache per subtree keeps memory bounded
        if len(out) > 2000:
            memo.clear()
            memo[key] = out
        cached = out
    yield from cached


def node_text(node: Node, source: bytes) -> str:
    return source[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


def call_name(node: Node, source: bytes) -> str:
    """Return the dotted name of a call node, e.g. `os.path.join` or `eval`.
    Works across grammars (python `call`, js/c `call_expression`) since both
    expose a `function` field."""
    fn = node.child_by_field_name("function")
    if fn is None:
        return ""
    return node_text(fn, source)


def find_functions(tree: Tree, source: bytes) -> list[FunctionInfo]:
    """(memoized per tree, thread-local - rules call this repeatedly while
    analyzing ONE file; a shared module-level single-slot cache here would
    let a concurrent repo scan serve thread A the functions list thread B
    just computed for a DIFFERENT file - not just a cache miss, a wrong
    answer, since `(tree.root_node.id, id(source))` can coincidentally
    collide once CPython reuses a freed object's id())."""
    memo = getattr(_LOCAL, "ff_memo", None)
    if memo is None:
        memo = _LOCAL.ff_memo = {"key": None, "value": None}
    memo_key = (tree.root_node.id, id(source))
    if memo["key"] == memo_key:
        return memo["value"]
    """Extract all function/method definitions with metadata."""

    def _params_count(fn_node: Node) -> int:
        params = fn_node.child_by_field_name("parameters")
        if params is None:
            return 0
        count = 0
        for child in params.children:
            if child.type in {
                "identifier", "default_parameter", "typed_parameter",
                "typed_default_parameter", "list_pattern", "tuple_pattern",
                "dictionary_pattern", "list_splat_pattern", "dictionary_splat_pattern",
            }:
                count += 1
        return count

    def _decorators(fn_node: Node) -> int:
        n = 0
        sib = fn_node.prev_named_sibling
        while sib is not None and sib.type == "decorator":
            n += 1
            sib = sib.prev_named_sibling
        return n

    functions: list[FunctionInfo] = []
    class_stack: list[str] = []

    def _visit(node: Node) -> None:
        if node.type == "class_definition":
            name_node = node.child_by_field_name("name")
            class_stack.append(node_text(name_node, source) if name_node else "<class>")
            for child in node.children:
                _visit(child)
            class_stack.pop()
            return
        if node.type == "function_definition":
            name_node = node.child_by_field_name("name")
            functions.append(
                FunctionInfo(
                    name=node_text(name_node, source) if name_node else "<anonymous>",
                    node=node,
                    start_line=node.start_point[0] + 1,
                    end_line=node.end_point[0] + 1,
                    params=_params_count(node),
                    decorators=_decorators(node),
                    is_method=bool(class_stack),
                    parent_class=class_stack[-1] if class_stack else None,
                )
            )
        for child in node.children:
            _visit(child)

    _visit(tree.root_node)
    memo["key"] = memo_key
    memo["value"] = functions
    return functions


def function_source(fn: FunctionInfo, source: bytes) -> str:
    """Return the source slice of a function."""
    start = fn.node.start_byte
    end = fn.node.end_byte
    return source[start:end].decode("utf-8", errors="replace")
