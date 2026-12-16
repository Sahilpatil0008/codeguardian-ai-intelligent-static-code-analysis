"""
CodeGuardian AI - JavaScript / Node.js security & bug rules (AST-based).
"""
from __future__ import annotations

from ..core.ast_parser import ParseResult, walk, node_text, call_name
from ..core.languages import LanguagePack
from .security_rules import Finding, SECRET_PATTERNS
import re

JSON_KEY_SECRET = SECRET_PATTERNS[0]


def _line(n) -> int:
    return n.start_point[0] + 1


def _end(n) -> int:
    return n.end_point[0] + 1


def _snippet(result: ParseResult, line: int, end_line: int) -> str:
    text = result.source.decode("utf-8", errors="replace").splitlines()
    return "\n".join(text[max(0, line - 1):min(len(text), end_line)])


def run_rules(result: ParseResult, pack: LanguagePack | None = None) -> list[Finding]:
    out: list[Finding] = []
    src = result.source
    call_types = pack.calls if pack else {"call_expression"}

    for n, _ in walk(result.tree.root_node):
        t = n.type
        if t in call_types:
            name = call_name(n, result.source)
            base = name.rsplit(".", 1)[-1]
            if name == "eval" or base == "eval":
                out.append(Finding("JS-S101", "security", "Use of eval() in JavaScript", "critical",
                                   _line(n), _end(n), _snippet(result, _line(n), _end(n)), "CWE-95", 0.97))
            elif name == "Function":
                out.append(Finding("JS-S102", "security", "Dynamic code construction via new Function()", "critical",
                                   _line(n), _end(n), _snippet(result, _line(n), _end(n)), "CWE-95", 0.92))
            elif name in {"exec", "execSync", "spawn", "spawnSync"} and "child_process" in result.source.decode("utf-8", "replace"):
                out.append(Finding("JS-S103", "security", "child_process command execution - shell injection risk", "high",
                                   _line(n), _end(n), _snippet(result, _line(n), _end(n)), "CWE-78", 0.88))
            elif name in {"setTimeout", "setInterval"}:
                args = n.child_by_field_name("arguments")
                if args is not None and node_text(args, result.source).lstrip("( ").startswith(("'", '"')):
                    out.append(Finding("JS-S104", "security", "setTimeout/setInterval with string argument (implicit eval)", "high",
                                       _line(n), _end(n), _snippet(result, _line(n), _end(n)), "CWE-95", 0.9))

        elif t == "new_expression":
            ctor = n.child_by_field_name("constructor")
            if ctor is not None and node_text(ctor, result.source) == "Function":
                out.append(Finding("JS-S102", "security", "Dynamic code construction via new Function()", "critical",
                                   _line(n), _end(n), _snippet(result, _line(n), _end(n)), "CWE-95", 0.92))

        elif t == "assignment_expression":
            left = n.child_by_field_name("left")
            right = n.child_by_field_name("right")
            if left is not None and right is not None:
                ltxt = node_text(left, result.source)
                rtext = node_text(right, result.source)
                # static = a single plain string literal / template without ${}
                is_static_string = (
                    right.type == "string"
                    or (right.type == "template_string" and "${" not in rtext)
                )
                if (ltxt.endswith("innerHTML") or ltxt.endswith("outerHTML")) and not is_static_string:
                    out.append(Finding("JS-S105", "security", "XSS risk: innerHTML assigned dynamic content", "high",
                                       _line(n), _end(n), _snippet(result, _line(n), _end(n)), "CWE-79", 0.87))
                if ltxt.endswith("href") and rtext.lstrip("\"'").startswith("javascript:"):
                    out.append(Finding("JS-S106", "security", "javascript: URL assignment", "high",
                                       _line(n), _end(n), _snippet(result, _line(n), _end(n)), "CWE-79", 0.9))

        elif t == "binary_expression" and node_text(n, result.source).strip() and (" == " in node_text(n, result.source) or " != " in node_text(n, result.source)):
            op = [c for c in n.children if not c.is_named]
            if op and node_text(op[0], result.source) in {"==", "!="}:
                out.append(Finding("JS-Q201", "quality", "Loose equality (== / !=) - type coercion bugs", "low",
                                   _line(n), _end(n), _snippet(result, _line(n), _end(n)), "CWE-927", 0.85))

    # hardcoded secrets (line regex)
    text = src.decode("utf-8", errors="replace")
    for i, line in enumerate(text.splitlines(), start=1):
        if JSON_KEY_SECRET.search(line) or re.search(r"""(?i)\b[\w-]*(apikey|api_key|secret|password|token)[\w-]*\s*[:=]\s*["'][^"']{8,}["']""", line):
            out.append(Finding("JS-S107", "security", "Hardcoded secret detected", "high", i, i, line.strip(), "CWE-798", 0.9))

    # non-TLS http:// endpoints
    for i, line in enumerate(text.splitlines(), start=1):
        if "http://" in line and "localhost" not in line and "127.0.0.1" not in line and not line.strip().startswith(("//", "#")):
            out.append(Finding("JS-S108", "security", "Unencrypted http:// endpoint", "medium", i, i, line.strip(), "CWE-319", 0.8))
            break

    order = {"critical": 4, "high": 3, "medium": 2, "low": 1}
    out.sort(key=lambda f: (f.line, -order[f.severity]))
    return out
