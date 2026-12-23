"""
CodeGuardian AI - C++-specific security & bug rules (AST-based).

Runs every rules_c.py check first (the C-style unsafe-call/buffer/leak/goto
checks fire exactly the same way on C-style code sitting inside a .cpp file -
nothing from C's coverage is lost just because a file is classified as C++),
then adds four checks for C++-idiomatic bugs that have no C equivalent:

  * CPP-B301 / CPP-B302 - new/delete and new[]/delete[] mismatches
  * CPP-B303             - a class owns a raw pointer (assigned via `new`)
                            with no destructor to release it (RAII violation)
  * CPP-B304             - catching an exception by value instead of by
                            (const) reference - slicing + an extra copy
  * CPP-B305             - mutating a container inside the range-based for
                            loop that is iterating over it (iterator
                            invalidation)

Node shapes below (new_expression/new_declarator, delete_expression,
destructor_name, field_expression's "argument"/"field" fields, for_range_loop's
"right"/"body" fields, catch_clause's "parameters" field) were confirmed by
parsing real snippets with tree-sitter-cpp directly and reading the resulting
tree, not guessed from documentation - tree-sitter grammars drift between
versions and node names are easy to get wrong silently (see languages.py's
loops-set fix in the same phase, which this file's test suite also guards
against regressing).
"""
from __future__ import annotations

import re

from ..core.ast_parser import ParseResult, walk, node_text
from ..core.languages import LanguagePack
from . import rules_c
from .security_rules import Finding

_ORDER = {"critical": 4, "high": 3, "medium": 2, "low": 1}

_MUTATORS = {"erase", "insert", "push_back", "emplace_back", "pop_back",
             "push_front", "pop_front", "clear", "resize"}

_ARRAY_DELETE_RE = re.compile(r"delete\s*\[\s*\]")


def _line(n) -> int:
    return n.start_point[0] + 1


def _end(n) -> int:
    return n.end_point[0] + 1


def _snippet(result: ParseResult, line: int, end_line: int) -> str:
    text = result.source.decode("utf-8", errors="replace").splitlines()
    return "\n".join(text[max(0, line - 1):min(len(text), end_line)])


def run_rules(result: ParseResult, pack: LanguagePack | None = None) -> list[Finding]:
    out: list[Finding] = list(rules_c.run_rules(result, pack))
    root = result.tree.root_node
    out.extend(_check_new_delete(result, root))
    out.extend(_check_owning_pointer_members(result, root))
    out.extend(_check_catch_by_value(result, root))
    out.extend(_check_iterator_invalidation(result, root))
    out.sort(key=lambda f: (f.line, -_ORDER[f.severity]))
    return out


# ---------------------------------------------------------------- new/delete

def _is_array_new(new_node) -> bool:
    return any(c.type == "new_declarator" for c in new_node.children)


def _check_new_delete(result: ParseResult, root) -> list[Finding]:
    """Two independent signals, both function-scoped (same honesty level as
    rules_c.py's malloc/free leak count - a count, not a flow analysis):
    (1) more new/new[] than delete/delete[] in one function -> likely leak;
    (2) a specific variable assigned via `new T[...]` later passed to a plain
    `delete` (not `delete[]`) -> undefined behavior, matched by name so it
    doesn't fire on unrelated pointers in the same function."""
    out = []
    for fn in (n for n, _ in walk(root) if n.type == "function_definition"):
        news, dels = [], []
        for n, _ in walk(fn):
            if n.type == "new_expression":
                news.append(n)
            elif n.type == "delete_expression":
                dels.append(n)
        if not news:
            continue
        if len(news) > len(dels):
            first = news[0]
            out.append(Finding(
                "CPP-B301", "bug",
                f"{len(news)} new/new[] call(s) but only {len(dels)} delete/delete[] "
                f"in this function - likely memory leak",
                "high", _line(first), _end(first),
                _snippet(result, _line(first), _end(first)), "CWE-401", 0.65))

        fn_text = node_text(fn, result.source)
        array_new_vars = set(re.findall(r"(\w+)\s*=\s*new\s+[\w:<>, ]+\[", fn_text))
        for d in dels:
            d_text = node_text(d, result.source)
            if _ARRAY_DELETE_RE.search(d_text):
                continue
            m = re.match(r"delete\s+(\w+)", d_text)
            if m and m.group(1) in array_new_vars:
                out.append(Finding(
                    "CPP-B302", "bug",
                    f"'{m.group(1)}' was allocated with new[] but released with plain delete "
                    f"(not delete[]) - undefined behavior",
                    "high", _line(d), _end(d),
                    _snippet(result, _line(d), _end(d)), "CWE-762", 0.75))
    return out


# --------------------------------------------------------- owning pointers

def _check_owning_pointer_members(result: ParseResult, root) -> list[Finding]:
    out = []
    for cls in (n for n, _ in walk(root) if n.type in {"class_specifier", "struct_specifier"}):
        name_node = cls.child_by_field_name("name")
        cls_name = node_text(name_node, result.source) if name_node else "<anonymous>"
        body = cls.child_by_field_name("body")
        if body is None:
            continue

        pointer_members = set()
        for fd in body.children:
            if fd.type != "field_declaration":
                continue
            decl = fd.child_by_field_name("declarator")
            if decl is None or decl.type != "pointer_declarator":
                continue
            inner = decl.child_by_field_name("declarator")
            if inner is not None and inner.type == "field_identifier":
                pointer_members.add(node_text(inner, result.source))
        if not pointer_members:
            continue

        has_destructor = any(c.type == "destructor_name" for c, _ in walk(body))
        body_text = node_text(body, result.source)
        assigned_via_new = {
            m for m in pointer_members
            if re.search(rf"\b{re.escape(m)}\s*=\s*new\b", body_text)
        }
        if assigned_via_new and not has_destructor:
            out.append(Finding(
                "CPP-B303", "bug",
                f"Class '{cls_name}' owns raw pointer member(s) "
                f"({', '.join(sorted(assigned_via_new))}) assigned via 'new' but has no "
                f"destructor to release them - prefer std::unique_ptr/std::shared_ptr (RAII), "
                f"or add a destructor that deletes them",
                "high", _line(cls), _line(cls),
                _snippet(result, _line(cls), _line(cls)), "CWE-401", 0.6))
    return out


# ----------------------------------------------------------- catch by value

def _check_catch_by_value(result: ParseResult, root) -> list[Finding]:
    out = []
    for n, _ in walk(root):
        if n.type != "catch_clause":
            continue
        params = n.child_by_field_name("parameters")
        if params is None:
            continue
        pdecl = next((c for c in params.children if c.type == "parameter_declaration"), None)
        if pdecl is None:
            continue  # catch(...) has no parameter_declaration child
        declarator = pdecl.child_by_field_name("declarator")
        by_ref_or_ptr = declarator is not None and declarator.type in {
            "reference_declarator", "pointer_declarator"}
        if by_ref_or_ptr:
            continue
        type_node = pdecl.child_by_field_name("type")
        type_text = node_text(type_node, result.source) if type_node else ""
        if not type_text or type_text in {"void", "..."}:
            continue
        out.append(Finding(
            "CPP-B304", "bug",
            f"Exception caught by value ('{node_text(pdecl, result.source)}') - "
            f"catch by const reference (e.g. 'const {type_text}&') to avoid slicing "
            f"derived exceptions and an unnecessary copy",
            "medium", _line(n), _end(n),
            _snippet(result, _line(n), _end(n)), "CWE-398", 0.6))
    return out


# ------------------------------------------------- iterator invalidation

def _check_iterator_invalidation(result: ParseResult, root) -> list[Finding]:
    out = []
    for loop in (n for n, _ in walk(root) if n.type == "for_range_loop"):
        right = loop.child_by_field_name("right")
        body = loop.child_by_field_name("body")
        if right is None or body is None:
            continue
        container = node_text(right, result.source).strip()
        if not container.isidentifier():
            continue
        for call in (n for n, _ in walk(body) if n.type == "call_expression"):
            fn = call.child_by_field_name("function")
            if fn is None or fn.type != "field_expression":
                continue
            obj = fn.child_by_field_name("argument")
            method = fn.child_by_field_name("field")
            if obj is None or method is None:
                continue
            method_name = node_text(method, result.source)
            if node_text(obj, result.source).strip() == container and method_name in _MUTATORS:
                out.append(Finding(
                    "CPP-B305", "bug",
                    f"'{container}.{method_name}()' mutates the container while a "
                    f"range-based for is iterating over it - invalidates iterators mid-loop",
                    "high", _line(call), _end(call),
                    _snippet(result, _line(call), _end(call)), "CWE-672", 0.65))
    return out
