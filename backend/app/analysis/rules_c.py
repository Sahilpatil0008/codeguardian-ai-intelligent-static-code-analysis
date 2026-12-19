"""
CodeGuardian AI - C security & bug rules (AST-based).

Memory-safety focus matching the project abstract: memory leaks, buffer
overflows, null-pointer risks and command injection.
"""
from __future__ import annotations

import re

from ..core.ast_parser import ParseResult, walk, node_text, call_name
from ..core.languages import LanguagePack
from .security_rules import Finding


def _line(n) -> int:
    return n.start_point[0] + 1


def _end(n) -> int:
    return n.end_point[0] + 1


def _snippet(result: ParseResult, line: int, end_line: int) -> str:
    text = result.source.decode("utf-8", errors="replace").splitlines()
    return "\n".join(text[max(0, line - 1):min(len(text), end_line)])


DANGER_CALLS = {
    "gets": ("C-S101", "critical", "gets() has no bounds - unbounded buffer overflow", "CWE-242", 0.99),
    "strcpy": ("C-S102", "high", "strcpy() copies without bounds checking", "CWE-120", 0.9),
    "strcat": ("C-S103", "high", "strcat() appends without bounds checking", "CWE-120", 0.9),
    "sprintf": ("C-S104", "high", "sprintf() into fixed buffer - overflow risk", "CWE-134", 0.88),
    "vsprintf": ("C-S105", "high", "vsprintf() into fixed buffer - overflow risk", "CWE-134", 0.88),
    "system": ("C-S106", "high", "system() command injection risk", "CWE-78", 0.9),
    "popen": ("C-S107", "high", "popen() command injection risk", "CWE-78", 0.88),
    "scanf": ("C-S108", "high", "scanf(%s) reads unbounded input", "CWE-120", 0.85),
    "rand": ("C-S109", "low", "rand() is not cryptographically secure", "CWE-338", 0.8),
}

ALLOC_TYPES = {"malloc", "calloc", "realloc", "strdup"}
FREE_TYPES = {"free"}

# `type *var = malloc(...)` or plain `var = malloc(...)` (calloc/realloc too)
_MALLOC_ASSIGN_RE = re.compile(r"^\s*(?:[\w\s]*\*\s*|[\w\s]*\s)?(\w+)\s*=\s*(?:malloc|calloc|realloc)\s*\(")


def run_rules(result: ParseResult, pack: LanguagePack | None = None) -> list[Finding]:
    out: list[Finding] = []
    root = result.tree.root_node
    text = result.source.decode("utf-8", errors="replace")
    call_types = pack.calls if pack else {"call_expression"}

    for n, _ in walk(root):
        if n.type not in call_types:
            continue
        name = call_name(n, result.source)
        if name in DANGER_CALLS:
            rid, sev, title, cwe, conf = DANGER_CALLS[name]
            if name == "scanf":
                args = n.child_by_field_name("arguments")
                argtext = node_text(args, result.source) if args is not None else ""
                if "%s" not in argtext:
                    continue
            if name == "rand":
                # only flag when used in security-ish context
                line_text = text.splitlines()[_line(n) - 1] if _line(n) <= len(text.splitlines()) else ""
                if not any(k in text.lower() for k in ("token", "key", "seed", "session", "password", "random_password")):
                    continue
            out.append(Finding(rid, "security", title, sev, _line(n), _end(n),
                               _snippet(result, _line(n), _end(n)), cwe, conf))

    # memory leaks: allocation without free within the same function
    for fn in (n for n, _ in walk(root) if n.type == "function_definition"):
        allocs = frees = 0
        for m, _ in walk(fn):
            if m.type in call_types:
                name = call_name(m, result.source)
                if name in ALLOC_TYPES:
                    allocs += 1
                elif name in FREE_TYPES:
                    frees += 1
        if allocs > frees:
            decl = fn.child_by_field_name("declarator")
            fname = node_text(decl, result.source).split("(")[0].replace("*", "").strip() if decl is not None else "<fn>"
            out.append(Finding(
                "C-B201", "bug",
                f"Memory leak: {allocs} allocation(s) but {frees} free(s) in {fname}()",
                "high", fn.start_point[0] + 1, fn.end_point[0] + 1,
                _snippet(result, fn.start_point[0] + 1, fn.start_point[0] + 1), "CWE-401", 0.75))

    # fixed-size stack buffer near strcpy/sprintf (double whammy)
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if "char " in line and "[" in line and "]" in line and "=" not in line.split("[")[0]:
            window = "\n".join(lines[i:i + 8])
            if "strcpy(" in window or "sprintf(" in window or "gets(" in window or "scanf(" in window:
                out.append(Finding(
                    "C-B202", "bug",
                    "Fixed-size stack buffer used with unbounded copy",
                    "high", i + 1, i + 1, line.strip(), "CWE-121", 0.7))
                break

    # unchecked malloc/calloc/realloc return value - a following allocation
    # failure silently NULL-derefs instead of being handled. Text-windowed
    # like the buffer check above (not full AST) - the allocation statement
    # and its guard are always on adjacent lines in practice, and this keeps
    # the check simple and fast even on a very large file.
    for i, line in enumerate(lines):
        m = _MALLOC_ASSIGN_RE.match(line)
        if not m:
            continue
        var = m.group(1)
        window = "\n".join(lines[i + 1:i + 4])
        guarded = bool(re.search(rf"\b{re.escape(var)}\s*(==|!=)\s*NULL", window) or
                       re.search(rf"\bif\s*\(\s*!\s*{re.escape(var)}\b", window) or
                       re.search(rf"\bassert\s*\(\s*{re.escape(var)}\b", window))
        if not guarded:
            out.append(Finding(
                "C-B203", "bug",
                f"Unchecked return value of allocation into '{var}' - a NULL result is never tested",
                "medium", i + 1, i + 1, line.strip(), "CWE-252", 0.7))

    order = {"critical": 4, "high": 3, "medium": 2, "low": 1}
    out.sort(key=lambda f: (f.line, -order[f.severity]))
    return out
