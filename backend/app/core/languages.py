"""
CodeGuardian AI - Multi-language support.

Each language gets a LanguagePack: Tree-sitter parser + node-type maps so the
generic feature extractor, hotspot detector and rule engine can operate on it.

Python additionally uses the full ML feature extractor (XGBoost model).
JS/C use the generic extractor + heuristic risk scoring - the same
architecture scales to new languages: register a pack, add a rule module.

Languages are auto-detected from the filename extension.
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from typing import Callable, Optional

import tree_sitter_c as tsc
import tree_sitter_typescript as tsts
import tree_sitter_cpp as tscpp
import tree_sitter_javascript as tsjs
import tree_sitter_python as tspython
from tree_sitter import Language, Parser

from .ast_parser import ParseResult, walk, node_text, _generic_syntax_errors


@dataclass
class LanguagePack:
    name: str
    display: str
    language: Language
    extensions: set[str]
    # node-type maps for generic analysis
    functions: set[str] = field(default_factory=set)
    classes: set[str] = field(default_factory=set)
    loops: set[str] = field(default_factory=set)
    branches: set[str] = field(default_factory=set)
    try_types: set[str] = field(default_factory=set)
    except_types: set[str] = field(default_factory=set)
    returns: set[str] = field(default_factory=set)
    calls: set[str] = field(default_factory=lambda: {"call"})
    comments: set[str] = field(default_factory=lambda: {"comment"})
    imports: set[str] = field(default_factory=set)
    strings: set[str] = field(default_factory=lambda: {"string"})
    integers: set[str] = field(default_factory=lambda: {"number", "integer"})
    booleans: set[str] = field(default_factory=set)
    pass_types: set[str] = field(default_factory=set)
    with_types: set[str] = field(default_factory=set)
    pass_kw: tuple = field(default_factory=tuple)
    ml_enabled: bool = False       # XGBoost model trained for this language
    rule_module: Optional[str] = None

    # thread-local, not a shared dict: tree-sitter's parser is NOT safe for
    # concurrent parse() calls on one instance, and a repo scan analyzes
    # several files at once in a bounded thread pool (github_scan.py) - every
    # thread needs its own Parser per language, not one shared singleton.
    _local: threading.local = field(default_factory=threading.local, repr=False, compare=False)

    @property
    def parser(self) -> Parser:
        if not hasattr(self._local, "parser"):
            self._local.parser = Parser(self.language)
        return self._local.parser

    def parse(self, source: str) -> ParseResult:
        src = source.encode("utf-8") if isinstance(source, str) else source
        tree = self.parser.parse(src)
        errors = _generic_syntax_errors(tree.root_node)
        error_lines = sorted({e["line"] for e in errors})
        return ParseResult(tree=tree, source=src, had_errors=bool(errors),
                           error_lines=error_lines, errors=errors)


PACKS: dict[str, LanguagePack] = {}

PACKS["python"] = LanguagePack(
    name="python", display="Python", language=Language(tspython.language()),
    extensions={".py", ".pyw"},
    functions={"function_definition"}, classes={"class_definition"},
    loops={"for_statement", "while_statement"},
    branches={"if_statement", "elif_clause", "conditional_expression"},
    try_types={"try_statement"}, except_types={"except_clause"},
    returns={"return_statement"}, imports={"import_statement", "import_from_statement"},
    strings={"string"}, integers={"integer"}, booleans={"true", "false", "none"},
    pass_types={"pass_statement"}, with_types={"with_statement"},
    pass_kw=("pass",),
    ml_enabled=True, rule_module="app.analysis.security_rules",
)

PACKS["javascript"] = LanguagePack(
    name="javascript", display="JavaScript", language=Language(tsjs.language()),
    extensions={".js", ".mjs", ".cjs", ".jsx"},
    functions={"function_declaration", "method_definition", "arrow_function", "function_expression", "generator_function_declaration"},
    classes={"class_declaration"},
    loops={"for_statement", "for_in_statement", "for_of_statement", "while_statement", "do_statement"},
    branches={"if_statement", "ternary_expression", "switch_case"},
    try_types={"try_statement"}, except_types={"catch_clause"},
    returns={"return_statement"}, imports={"import_statement", "import_clause"},
    strings={"string", "template_string"}, integers={"number"}, booleans={"true", "false", "null", "undefined"},
    pass_types={},
    calls={"call_expression"},
    rule_module="app.analysis.rules_js",
)

PACKS["c"] = LanguagePack(
    name="c", display="C", language=Language(tsc.language()),
    extensions={".c", ".h"},
    functions={"function_definition"}, classes={"struct_specifier"},
    loops={"for_statement", "while_statement", "do_statement"},
    branches={"if_statement", "conditional_expression", "case_statement"},
    try_types=set(), except_types=set(),
    returns={"return_statement"}, imports={"preproc_include"},
    strings={"string_literal", "system_lib_string"}, integers={"number_literal"}, booleans={"true", "false"},
    pass_types={},
    calls={"call_expression"},
    ml_enabled=True,   # trained model available (DiverseVul) - see app/ml/train_c.py
    rule_module="app.analysis.rules_c",
)


PACKS["typescript"] = LanguagePack(
    name="typescript", display="TypeScript", language=Language(tsts.language_typescript()),
    extensions={".ts", ".mts", ".cts"},
    functions={"function_declaration", "method_definition", "arrow_function", "function_expression",
               "generator_function_declaration", "function_signature"},
    classes={"class_declaration", "abstract_class_declaration", "interface_declaration"},
    loops={"for_statement", "for_in_statement", "for_of_statement", "while_statement", "do_statement"},
    branches={"if_statement", "ternary_expression", "switch_case"},
    try_types={"try_statement"}, except_types={"catch_clause"},
    returns={"return_statement"}, imports={"import_statement", "import_clause"},
    strings={"string", "template_string"}, integers={"number"}, booleans={"true", "false", "null", "undefined"},
    pass_types={},
    calls={"call_expression"},
    rule_module="app.analysis.rules_js",
)

PACKS["tsx"] = LanguagePack(
    name="tsx", display="TypeScript JSX", language=Language(tsts.language_tsx()),
    extensions={".tsx"},
    functions={"function_declaration", "method_definition", "arrow_function", "function_expression",
               "generator_function_declaration"},
    classes={"class_declaration", "abstract_class_declaration"},
    loops={"for_statement", "for_in_statement", "for_of_statement", "while_statement", "do_statement"},
    branches={"if_statement", "ternary_expression", "switch_case"},
    try_types={"try_statement"}, except_types={"catch_clause"},
    returns={"return_statement"}, imports={"import_statement", "import_clause"},
    strings={"string", "template_string"}, integers={"number"}, booleans={"true", "false", "null", "undefined"},
    pass_types={},
    calls={"call_expression"},
    rule_module="app.analysis.rules_js",
)


PACKS["cpp"] = LanguagePack(
    name="cpp", display="C++", language=Language(tscpp.language()),
    extensions={".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx", ".ipp"},
    functions={"function_definition", "function_declaration", "method_declaration"},
    classes={"class_specifier", "struct_specifier"},
    # "for_range_loop" (range-based `for (auto& x : v)`) is the REAL
    # tree-sitter-cpp node type - "range_based_for_statement" (the original
    # guess here) does not exist in this grammar and matched nothing, so
    # every range-based for loop was silently invisible to complexity/hotspot
    # counting. Confirmed empirically by parsing a real range-based for loop
    # and reading the node type off the tree, not guessed from the C# grammar
    # or similar-sounding tree-sitter projects.
    loops={"for_statement", "while_statement", "do_statement", "for_range_loop"},
    branches={"if_statement", "conditional_expression", "case_statement"},
    try_types={"try_statement"}, except_types={"catch_clause"},
    returns={"return_statement"}, imports={"preproc_include"},
    strings={"string_literal", "raw_string_literal"}, integers={"number_literal"},
    booleans={"true", "false"}, pass_types={},
    calls={"call_expression"},
    # rules_cpp.py runs every rules_c.py check PLUS C++-idiomatic ones
    # (new/delete mismatches, raw owning pointers, catch-by-value, iterator
    # invalidation) - see that module's docstring.
    rule_module="app.analysis.rules_cpp",
)


_CPP_CONTENT_HINTS = re.compile(
    r"\bclass\s+\w|\bnamespace\s+\w|\btemplate\s*<|\bpublic\s*:|\bprivate\s*:|"
    r"\bprotected\s*:|\busing\s+namespace\b|\bstd::|\bcatch\s*\(|\bnew\s+\w|"
    r"\boverride\b|\bconstexpr\b|#include\s*<(?:iostream|vector|string|map|memory)>"
)


def detect_language(filename: str, content: str | None = None) -> LanguagePack:
    fname = (filename or "").lower()
    # ".h" is genuinely ambiguous between C and C++ (C++ headers commonly use
    # it too) - a plain extension map can't tell them apart, so when the
    # caller has the source text, sniff for unambiguous C++-only syntax
    # (classes, namespaces, templates, std::, catch(), ...) before falling
    # back to the extension table, which treats a bare ".h" as C.
    if fname.endswith(".h") and content and _CPP_CONTENT_HINTS.search(content):
        return PACKS["cpp"]
    for pack in PACKS.values():
        if any(fname.endswith(ext) for ext in pack.extensions):
            return pack
    # heuristic on content for extension-less input
    return PACKS["python"]


# ------------------------------------------------------------------ generic analysis

def generic_metrics(result: ParseResult, pack: LanguagePack) -> dict:
    """Language-agnostic metrics used for non-Python files."""
    root = result.tree.root_node
    text = result.source.decode("utf-8", errors="replace")
    all_lines = text.splitlines()
    code_lines = sum(1 for l in all_lines if l.strip() and not l.strip().startswith(("//", "#", "*", "/*")))

    def count(types: set[str]) -> int:
        return sum(1 for n, _ in walk(root) if n.type in types)

    functions = [n for n, _ in walk(root) if n.type in pack.functions]
    n_nodes = sum(1 for n, _ in walk(root))
    max_depth = 0
    for _, d in walk(root):
        max_depth = max(max_depth, d)

    return {
        "lines": len(all_lines),
        "code_lines": code_lines,
        "num_functions": len(functions),
        "num_classes": count(pack.classes),
        "num_imports": count(pack.imports),
        "total_loops": count(pack.loops),
        "total_branches": count(pack.branches),
        "total_calls": count(pack.calls),
        "total_ast_nodes": n_nodes,
        "ast_max_depth": max_depth,
        "total_try_except": count(pack.try_types) + count(pack.except_types),
    }


def generic_hotspots(result: ParseResult, pack: LanguagePack) -> list[dict]:
    """Per-function structural risk using language-agnostic signals."""
    out = []
    root = result.tree.root_node

    for fn in (n for n, _ in walk(root) if n.type in pack.functions):
        # ---- name extraction that works across grammars
        name = None
        nn = fn.child_by_field_name("name")
        if nn is not None:
            name = node_text(nn, result.source)
        else:
            decl = fn.child_by_field_name("declarator")  # C: function_definition
            if decl is not None:
                inner = decl.child_by_field_name("declarator")
                target = inner if inner is not None else decl
                if target.type in {"identifier", "field_identifier", "property_identifier"}:
                    name = node_text(target, result.source)
                else:
                    name = node_text(decl, result.source).split("(")[0].replace("*", "").strip()
        if not name:  # JS: const f = () => {}
            p = fn.parent
            if p is not None and p.type == "variable_declarator":
                vn = p.child_by_field_name("name")
                if vn is not None:
                    name = node_text(vn, result.source)
        name = name or "<anonymous>"
        body = fn.child_by_field_name("body") or fn

        def ccount(types: set[str]) -> int:
            return sum(1 for n, _ in walk(body) if n.type in types)

        n_loops = ccount(pack.loops)
        n_branch = ccount(pack.branches)
        n_calls = ccount(pack.calls)
        depth = 0
        for _, d in walk(body):
            depth = max(depth, d)
        n_lines = fn.end_point[0] - fn.start_point[0] + 1
        complexity = 1 + n_loops + n_branch + ccount(pack.except_types)

        # transparent heuristic risk (no trained model for this language yet)
        prob = 0.05
        prob += 0.10 * min(complexity / 10.0, 1.0)
        prob += 0.08 * min(n_loops / 5.0, 1.0)
        prob += 0.06 * min(depth / 12.0, 1.0)
        prob += 0.06 * min(n_calls / 20.0, 1.0)
        prob = min(prob, 0.92)

        reasons = []
        if complexity >= 8:
            reasons.append(f"high complexity ({complexity})")
        if n_loops >= 2:
            reasons.append(f"{n_loops} loops")
        if depth >= 10:
            reasons.append(f"deep nesting ({depth})")
        if n_lines > 40:
            reasons.append(f"long function ({n_lines} lines)")
        if not reasons:
            reasons.append("structurally simple")

        out.append({
            "name": f"{name}()",
            "line": fn.start_point[0] + 1,
            "end_line": fn.end_point[0] + 1,
            "lines": n_lines,
            "params": 0,
            "complexity": complexity,
            "probability": round(prob, 3),
            "risk_level": "HIGH" if prob >= 0.6 else "MEDIUM" if prob >= 0.4 else "LOW",
            "reasons": reasons,
        })
    out.sort(key=lambda h: -h["probability"])
    return out
