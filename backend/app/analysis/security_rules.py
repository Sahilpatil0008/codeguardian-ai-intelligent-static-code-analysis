"""
CodeGuardian AI - Security & bug rule engine.

Detects concrete vulnerability/bug patterns by walking the Tree-sitter AST.
Each finding carries severity, CWE mapping, and a pointer into the rule
catalog where the LLM-style explanation / fix templates live.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from tree_sitter import Node, Tree

from ..core.ast_parser import ParseResult, walk, node_text, call_name, find_functions, FunctionInfo

SEVERITY_ORDER = {"critical": 4, "high": 3, "medium": 2, "low": 1}


@dataclass
class Finding:
    rule_id: str
    type: str            # security | bug | quality
    title: str
    severity: str        # critical | high | medium | low
    line: int
    end_line: int
    snippet: str
    cwe: str
    confidence: float


SECRET_PATTERNS = [
    re.compile(r"""(?i)\b[\w-]*(password|passwd|secret|api_?key|auth_?token|access_?key|private_?key|credentials)[\w-]*\s*=\s*["'][^"']{6,}["']"""),
]
WEAK_HASHES = {"md5", "sha1"}


def _line_of(node: Node) -> int:
    return node.start_point[0] + 1


def _end_line_of(node: Node) -> int:
    return node.end_point[0] + 1


def _snippet_for(result: ParseResult, line: int, end_line: int) -> str:
    text = result.source.decode("utf-8", errors="replace").splitlines()
    lo = max(0, line - 1)
    hi = min(len(text), end_line)
    return "\n".join(text[lo:hi])


def run_rules(result: ParseResult, pack=None) -> list[Finding]:
    """Run every rule; returns findings sorted by line."""
    findings: list[Finding] = []
    for rule in RULES:
        findings.extend(rule(result))
    findings.sort(key=lambda f: (f.line, -SEVERITY_ORDER[f.severity]))
    return findings


# ------------------------------------------------------------------ rules

def _rule_eval_exec(result: ParseResult) -> list[Finding]:
    out = []
    for n, _ in walk(result.tree.root_node):
        if n.type == "call":
            name = call_name(n, result.source)
            if name in {"eval", "exec", "compile"}:
                out.append(Finding(
                    rule_id="CG-S101", type="security",
                    title=f"Use of dangerous function {name}()",
                    severity="critical", line=_line_of(n), end_line=_end_line_of(n),
                    snippet=_snippet_for(result, _line_of(n), _end_line_of(n)),
                    cwe="CWE-95", confidence=0.97,
                ))
    return out


def _rule_pickle(result: ParseResult) -> list[Finding]:
    out = []
    for n, _ in walk(result.tree.root_node):
        if n.type == "call":
            name = call_name(n, result.source)
            if name in {"pickle.load", "pickle.loads", "cPickle.loads", "_pickle.loads", "pickle.load"}:
                out.append(Finding(
                    rule_id="CG-S102", type="security",
                    title="Unsafe deserialization with pickle",
                    severity="high", line=_line_of(n), end_line=_end_line_of(n),
                    snippet=_snippet_for(result, _line_of(n), _end_line_of(n)),
                    cwe="CWE-502", confidence=0.93,
                ))
    return out


def _rule_shell(result: ParseResult) -> list[Finding]:
    out = []
    for n, _ in walk(result.tree.root_node):
        if n.type == "call" and call_name(n, result.source) in {
            "os.system", "os.popen", "subprocess.call", "subprocess.run",
            "subprocess.Popen", "subprocess.check_output", "subprocess.check_call",
        }:
            # check for shell=True argument
            args = n.child_by_field_name("arguments")
            shell_true = False
            if args is not None:
                shell_true = "shell=True" in node_text(args, result.source)
            if call_name(n, result.source) in {"os.system", "os.popen"} or shell_true:
                out.append(Finding(
                    rule_id="CG-S103", type="security",
                    title="Shell command injection risk" + (" (shell=True)" if shell_true else ""),
                    severity="high", line=_line_of(n), end_line=_end_line_of(n),
                    snippet=_snippet_for(result, _line_of(n), _end_line_of(n)),
                    cwe="CWE-78", confidence=0.9,
                ))
    return out


def _rule_sql(result: ParseResult) -> list[Finding]:
    out = []
    # 1) direct interpolation inside execute(...) arguments
    # 2) taint-lite: variable assigned from an interpolated string, then
    #    passed to execute() on a later line
    #
    # tainted_vars maps a variable NAME to every line it was tainted-assigned
    # on, not just the last one - a flat whole-file/whole-chunk walk (no
    # scope tracking) means two unrelated functions can both use the same
    # generic local name (e.g. "query", "sql"), and a dict keyed by name
    # alone would let the LAST assignment silently clobber every earlier
    # one, collapsing every later execute(query)'s reported line onto
    # whichever assignment happened to be seen last - a real bug that only
    # became visible at scale (many same-named vars) but reproduces on a
    # file as small as two functions that both call their variable "query".
    tainted_vars: dict[str, list[int]] = {}   # var name -> all assignment lines, in order
    for n, _ in walk(result.tree.root_node):
        if n.type != "assignment":
            continue
        left = n.child_by_field_name("left")
        right = n.child_by_field_name("right")
        if left is None or right is None or left.type != "identifier":
            continue
        rtext = node_text(right, result.source)
        is_interp = (
            rtext.startswith(("f\"", "f'"))
            or ".format(" in rtext
            or "%" in rtext
            or (right.type == "binary_operator" and "+" in rtext)
        )
        if is_interp and ("select " in rtext.lower() or "insert " in rtext.lower()
                          or "update " in rtext.lower() or "delete " in rtext.lower()
                          or '"' in rtext or "'" in rtext):
            tainted_vars.setdefault(node_text(left, result.source), []).append(left.start_point[0] + 1)

    # TEST-E class: SQL string built from external input (input()/request) even
    # when no execute() call is present in the snippet - flagged at reduced
    # severity. One finding per distinct tainted variable NAME (first
    # assignment), not one for the whole file - otherwise two different
    # dangerous variables in the same file would silently report only one.
    if tainted_vars:
        text_all = result.source.decode("utf-8", "replace")
        has_external_input = "input(" in text_all or "request." in text_all
        has_execute = any(
            call_name(n, result.source).rsplit(".", 1)[-1] in {"execute", "executemany", "executescript"}
            for n, _ in walk(result.tree.root_node) if n.type == "call")
        if has_external_input and not has_execute:
            for var, taint_lines in tainted_vars.items():
                taint_line = taint_lines[0]
                out.append(Finding(
                    rule_id="CG-S104", type="security",
                    title="SQL query string built from external input without parameterization",
                    severity="high", line=taint_line, end_line=taint_line,
                    snippet=_snippet_for(result, taint_line, taint_line),
                    cwe="CWE-89", confidence=0.7))

    for n, _ in walk(result.tree.root_node):
        if n.type == "call":
            name = call_name(n, result.source)
            if name.rsplit(".", 1)[-1] in {"execute", "executemany", "executescript"}:
                args = n.child_by_field_name("arguments")
                if args is None:
                    continue
                text = node_text(args, result.source)
                suspicious = (
                    "f\"" in text or "f'" in text
                    or "%" in text
                    or ".format(" in text
                    or ("+" in text and '"' in text)
                )
                # taint-lite: an execute(<tainted_var>) reference - bind THIS
                # call to the NEAREST preceding assignment of that name (by
                # line), not just any/the-last entry for that name, so two
                # calls that happen to share a variable name each point at
                # their own real assignment instead of collapsing onto one.
                if not suspicious:
                    call_line = _line_of(n)
                    for var, taint_lines in tainted_vars.items():
                        # word-boundary match, not plain substring - "query_1"
                        # is a substring of "query_10"/"query_11"/..., which
                        # would otherwise falsely match a sibling function's
                        # unrelated same-prefix variable name.
                        if re.search(rf"\b{re.escape(var)}\b", text):
                            preceding = [l for l in taint_lines if l <= call_line]
                            taint_line = max(preceding) if preceding else taint_lines[0]
                            suspicious = True
                            out.append(Finding(
                                rule_id="CG-S104", type="security",
                                title="Possible SQL injection via string interpolation",
                                severity="critical", line=taint_line, end_line=call_line,
                                snippet=_snippet_for(result, taint_line, taint_line),
                                cwe="CWE-89", confidence=0.85,
                            ))
                            break
                    if suspicious:
                        continue
                if suspicious:
                    out.append(Finding(
                        rule_id="CG-S104", type="security",
                        title="Possible SQL injection via string interpolation",
                        severity="critical", line=_line_of(n), end_line=_end_line_of(n),
                        snippet=_snippet_for(result, _line_of(n), _end_line_of(n)),
                        cwe="CWE-89", confidence=0.88,
                    ))
    return out


def _rule_yaml(result: ParseResult) -> list[Finding]:
    out = []
    for n, _ in walk(result.tree.root_node):
        if n.type == "call" and call_name(n, result.source) in {"yaml.load"}:
            args = n.child_by_field_name("arguments")
            safe = args is not None and ("SafeLoader" in node_text(args, result.source) or "safe_load" in node_text(args, result.source))
            if not safe:
                out.append(Finding(
                    rule_id="CG-S105", type="security",
                    title="Unsafe yaml.load() without SafeLoader",
                    severity="high", line=_line_of(n), end_line=_end_line_of(n),
                    snippet=_snippet_for(result, _line_of(n), _end_line_of(n)),
                    cwe="CWE-502", confidence=0.92,
                ))
    return out


def _rule_weak_hash(result: ParseResult) -> list[Finding]:
    out = []
    for n, _ in walk(result.tree.root_node):
        if n.type == "call":
            name = call_name(n, result.source)
            base = name.rsplit(".", 1)[-1]
            if base in WEAK_HASHES and ("hashlib" in name or base in {"md5", "sha1"}):
                out.append(Finding(
                    rule_id="CG-S106", type="security",
                    title=f"Weak hash algorithm ({base})",
                    severity="medium", line=_line_of(n), end_line=_end_line_of(n),
                    snippet=_snippet_for(result, _line_of(n), _end_line_of(n)),
                    cwe="CWE-327", confidence=0.85,
                ))
    return out


def _rule_verify_false(result: ParseResult) -> list[Finding]:
    out = []
    for n, _ in walk(result.tree.root_node):
        text = node_text(n, result.source)
        if n.type == "keyword_argument" and "verify" in text and "False" in text:
            out.append(Finding(
                rule_id="CG-S107", type="security",
                title="TLS certificate verification disabled (verify=False)",
                severity="high", line=_line_of(n), end_line=_end_line_of(n),
                snippet=_snippet_for(result, _line_of(n), _end_line_of(n)),
                cwe="CWE-295", confidence=0.95,
            ))
    return out


def _rule_secrets(result: ParseResult) -> list[Finding]:
    out = []
    text = result.source.decode("utf-8", errors="replace")
    for i, line in enumerate(text.splitlines(), start=1):
        for pattern in SECRET_PATTERNS:
            if pattern.search(line):
                out.append(Finding(
                    rule_id="CG-S108", type="security",
                    title="Hardcoded secret detected",
                    severity="high", line=i, end_line=i,
                    snippet=line.strip(),
                    cwe="CWE-798", confidence=0.9,
                ))
                break
    return out


def _rule_bare_except(result: ParseResult) -> list[Finding]:
    out = []
    for n, _ in walk(result.tree.root_node):
        if n.type == "except_clause":
            # handler = first named child that is not the body block
            # (anonymous tokens like the `except` keyword don't count)
            body = None
            has_handler = False
            for c in n.children:
                if not c.is_named:
                    continue
                if c.type == "block":
                    body = c
                else:
                    has_handler = True
            body_text = node_text(body, result.source).strip() if body is not None else ""
            swallow = body_text in {"pass", ""} or body_text.startswith("pass\n")
            if not has_handler or swallow:
                out.append(Finding(
                    rule_id="CG-B201", type="bug",
                    title="Exception swallowed" + ("" if has_handler else " (bare except)"),
                    severity="high" if not has_handler else ("medium" if swallow else "low"),
                    line=_line_of(n), end_line=_end_line_of(n),
                    snippet=_snippet_for(result, _line_of(n), _end_line_of(n)),
                    cwe="CWE-396", confidence=0.86,
                ))
    return out


def _rule_mutable_default(result: ParseResult) -> list[Finding]:
    out = []
    for fn in find_functions(result.tree, result.source):
        params = fn.node.child_by_field_name("parameters")
        if params is None:
            continue
        for child in params.children:
            if child.type in {"default_parameter", "typed_default_parameter"}:
                text = node_text(child, result.source)
                if "[]" in text or "{}" in text or "set()" in text:
                    out.append(Finding(
                        rule_id="CG-B202", type="bug",
                        title=f"Mutable default argument in {fn.name}()",
                        severity="medium", line=_line_of(child), end_line=_end_line_of(child),
                        snippet=_snippet_for(result, _line_of(child), _end_line_of(child)),
                        cwe="CWE-927", confidence=0.95,
                    ))
    return out


def _rule_eq_none(result: ParseResult) -> list[Finding]:
    out = []
    for n, _ in walk(result.tree.root_node):
        if n.type == "comparison_operator":
            ops = [c for c in n.children if not c.is_named]
            has_eq = any(node_text(o, result.source) in {"==", "!="} for o in ops)
            has_none = any(c.type == "none" for c in n.children)
            if has_eq and has_none:
                out.append(Finding(
                    rule_id="CG-Q301", type="quality",
                    title="Comparison to None with == instead of `is`",
                    severity="low", line=_line_of(n), end_line=_end_line_of(n),
                    snippet=_snippet_for(result, _line_of(n), _end_line_of(n)),
                    cwe="CWE-927", confidence=0.9,
                ))
    return out


def _rule_while_true(result: ParseResult) -> list[Finding]:
    out = []
    for n, _ in walk(result.tree.root_node):
        if n.type == "while_statement" and node_text(n.children[1] if len(n.children) > 1 else n, result.source).strip() == "True":
            body = node_text(n, result.source)
            if "break" not in body and "return" not in body and "raise" not in body:
                out.append(Finding(
                    rule_id="CG-B203", type="bug",
                    title="Infinite loop: `while True:` with no exit",
                    severity="high", line=_line_of(n), end_line=_end_line_of(n),
                    snippet=_snippet_for(result, _line_of(n), min(_line_of(n) + 2, _end_line_of(n))),
                    cwe="CWE-835", confidence=0.85,
                ))
    return out


def _rule_resource_leak(result: ParseResult) -> list[Finding]:
    out = []
    for n, _ in walk(result.tree.root_node):
        if n.type == "call" and call_name(n, result.source) == "open":
            # walk upward: is this open() inside a `with` statement?
            cur: Optional[Node] = n
            inside_with = False
            while cur is not None:
                if cur.type == "with_statement":
                    inside_with = True
                    break
                cur = cur.parent
            if not inside_with:
                out.append(Finding(
                    rule_id="CG-B204", type="bug",
                    title="File opened without context manager (resource leak risk)",
                    severity="medium", line=_line_of(n), end_line=_end_line_of(n),
                    snippet=_snippet_for(result, _line_of(n), _end_line_of(n)),
                    cwe="CWE-404", confidence=0.8,
                ))
    return out


def _rule_no_timeout(result: ParseResult) -> list[Finding]:
    out = []
    for n, _ in walk(result.tree.root_node):
        if n.type == "call" and call_name(n, result.source) in {"requests.get", "requests.post", "requests.put", "requests.delete", "requests.request"}:
            args = n.child_by_field_name("arguments")
            argtext = node_text(args, result.source) if args is not None else ""
            if "timeout" not in argtext:
                out.append(Finding(
                    rule_id="CG-B205", type="bug",
                    title="HTTP request without timeout can hang forever",
                    severity="medium", line=_line_of(n), end_line=_end_line_of(n),
                    snippet=_snippet_for(result, _line_of(n), _end_line_of(n)),
                    cwe="CWE-1088", confidence=0.9,
                ))
    return out


def _rule_long_function(result: ParseResult) -> list[Finding]:
    out = []
    for fn in find_functions(result.tree, result.source):
        n_lines = fn.end_line - fn.start_line + 1
        if n_lines > 40:
            out.append(Finding(
                rule_id="CG-Q302", type="quality",
                title=f"Function {fn.name}() is too long ({n_lines} lines)",
                severity="low", line=fn.start_line, end_line=fn.end_line,
                snippet=_snippet_for(result, fn.start_line, fn.start_line),
                cwe="CWE-1073", confidence=1.0,
            ))
    return out


def _rule_too_many_params(result: ParseResult) -> list[Finding]:
    out = []
    for fn in find_functions(result.tree, result.source):
        if fn.params > 6:
            out.append(Finding(
                rule_id="CG-Q303", type="quality",
                title=f"Function {fn.name}() has {fn.params} parameters",
                severity="low", line=fn.start_line, end_line=fn.start_line,
                snippet=_snippet_for(result, fn.start_line, fn.start_line),
                cwe="CWE-1073", confidence=1.0,
            ))
    return out


def _rule_path_traversal(result: ParseResult) -> list[Finding]:
    """open()/os.path.join with '..' segments or with input-derived names joined
    to a base path - CWE-22. Conservative: requires a literal '..' or
    f-string/open(base + var) concatenation."""
    out = []
    for n, _ in walk(result.tree.root_node):
        t = n.type
        txt = node_text(n, result.source)
        if t == "call" and call_name(n, result.source) == "open":
            if "../" in txt or ".." + chr(92) in txt:
                out.append(Finding(
                    rule_id="CG-S109", type="security",
                    title="Path traversal: parent-directory segment in path",
                    severity="high", line=_line_of(n), end_line=_end_line_of(n),
                    snippet=_snippet_for(result, _line_of(n), _end_line_of(n)),
                    cwe="CWE-22", confidence=0.9))
        if t == "binary_operator" and txt.lstrip().startswith('"') and " + " in txt:
            left = node_text(n.children[0], result.source) if n.children else ""
            if any(seg in left for seg in ("/tmp", "/var", "/home", "/data", "C:\\")) and txt.count("+") >= 1:
                cur = n.parent
                used_in_open = False
                for _ in range(3):
                    if cur is None:
                        break
                    if "open(" in node_text(cur, result.source):
                        used_in_open = True
                        break
                    cur = cur.parent
                if used_in_open:
                    out.append(Finding(
                        rule_id="CG-S109", type="security",
                        title="Path built by concatenation with external name - path traversal risk",
                        severity="medium", line=_line_of(n), end_line=_end_line_of(n),
                        snippet=_snippet_for(result, _line_of(n), _end_line_of(n)),
                        cwe="CWE-22", confidence=0.65))
    return out


def _rule_ssrf(result: ParseResult) -> list[Finding]:
    """requests/httpx to a URL taken from a function parameter (not a literal)
    - CWE-918 SSRF. Conservative: only when the URL expression is exactly a
    bare identifier that is a parameter of the enclosing function."""
    out = []
    for fn in find_functions(result.tree, result.source):
        params = fn.node.child_by_field_name("parameters")
        pnames = set()
        if params is not None:
            for c, _ in walk(params):
                if c.type == "identifier":
                    pnames.add(node_text(c, result.source))
        for n, _ in walk(fn.node):
            if n.type != "call":
                continue
            name = call_name(n, result.source)
            if name.rsplit(".", 1)[-1] not in {"get", "post", "put", "delete", "request", "head"}:
                continue
            if not name.startswith(("requests", "httpx", "urllib")):
                continue
            args = n.child_by_field_name("arguments")
            if args is None:
                continue
            first = args.named_children[0] if args.named_children else None
            if first is not None and first.type == "identifier" and node_text(first, result.source) in pnames:
                out.append(Finding(
                    rule_id="CG-S110", type="security",
                    title="SSRF risk: outbound request to caller-controlled URL",
                    severity="medium", line=_line_of(n), end_line=_end_line_of(n),
                    snippet=_snippet_for(result, _line_of(n), _end_line_of(n)),
                    cwe="CWE-918", confidence=0.7))
    return out


RULES = [
    _rule_eval_exec,
    _rule_pickle,
    _rule_shell,
    _rule_sql,
    _rule_yaml,
    _rule_weak_hash,
    _rule_verify_false,
    _rule_secrets,
    _rule_bare_except,
    _rule_mutable_default,
    _rule_eq_none,
    _rule_while_true,
    _rule_resource_leak,
    _rule_no_timeout,
    _rule_long_function,
    _rule_too_many_params,
    _rule_path_traversal,
    _rule_ssrf,
]
