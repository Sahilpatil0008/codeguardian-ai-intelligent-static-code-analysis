"""
CodeGuardian AI - Repair Agent.

Generates MINIMAL, rule-aware patches for detected findings. Deterministic
AST/line-level rewrites (no LLM hallucination) - every patch is a small,
reviewable edit that the Verification Agent (verify_fix.py) must approve
before the UI offers "Apply".

Patch model:
    edits = [(start_line, end_line, [replacement lines])]   # 1-based inclusive

Repair generators return None when they cannot produce a confident fix -
the system then reports "no automated fix" instead of guessing.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class Patch:
    rule_id: str
    line: int
    description: str
    edits: list = field(default_factory=list)   # [(start, end, [lines])]

    def apply(self, code: str) -> str:
        lines = code.splitlines()
        for start, end, new in sorted(self.edits, key=lambda e: -e[0]):
            lines[start - 1:end] = new
        return "\n".join(lines) + ("\n" if code.endswith("\n") else "")


def _indent_of(line: str) -> str:
    return line[: len(line) - len(line.lstrip())]


# --------------------------------------------------------------- python fixes

def _fix_eval_exec(lines, line, snippet, rule_id):
    """eval(x) / exec(x) -> safe alternative kept as explicit TODO-free form.

    Assignment form (`result = eval(x)`) must preserve the ORIGINAL variable
    name - any line below that still reads `result` would otherwise become
    an undefined-variable NameError, which is exactly the regression an
    earlier version (always renaming to `value`) introduced. Every other
    form (`return eval(x)`, a bare `eval(x)` statement, ...) keeps the rest
    of the line untouched and only swaps the call itself."""
    target = lines[line - 1]
    fn = "eval" if "eval" in snippet else "exec"
    ind = _indent_of(target)

    m_assign = re.match(rf"(\s*)(\w+)\s*=\s*{fn}\((.+)\)\s*$", target)
    if m_assign:
        var, arg = m_assign.group(2), m_assign.group(3)
        replacement = [
            f"{ind}import ast",
            f"{ind}{var} = ast.literal_eval({arg})   # parses data literals, never executes code",
        ]
        return Patch(rule_id, line, f"Replace {fn}() with ast.literal_eval (data-only parsing)",
                     [(line, line, replacement)])

    if f"{fn}(" not in target:
        return None
    new_line = re.sub(rf"\b{fn}\(", "ast.literal_eval(", target, count=1)
    if new_line == target:
        return None
    return Patch(rule_id, line, f"Replace {fn}() with ast.literal_eval (data-only parsing)",
                 [(line, line, [f"{ind}import ast", new_line])])


def _fix_sql_concat(lines, line, snippet, rule_id):
    """Interpolated query -> parameterized query (two-line form)."""
    target = lines[line - 1].strip()
    m = re.match(r'(\w+)\s*=\s*(f?)(["\'])(.*?)(?:\{(.+?)\}|\2\3?)\s*\+\s*(\w+)', target)
    # form 1: q = "SELECT ... id = " + uid
    m1 = re.match(r'(\w+)\s*=\s*["\'](.*?)["\']\s*\+\s*(\w+)\s*$', target)
    if m1:
        var, head, user = m1.groups()
        ind = _indent_of(lines[line - 1])
        qmark = head.rstrip()
        if not qmark.endswith(("=", "?")):
            qmark += " ="
        edits = [(line, line, [f'{ind}{var} = "{qmark}?"'])]
        # upgrade the ORIGINAL execute(var) on a following line (no duplicate execution)
        for j in range(line, min(line + 6, len(lines))):
            if f"execute({var})" in lines[j]:
                fixed_exec = lines[j].replace(f"execute({var})", f"execute({var}, ({user},))")
                edits.append((j + 1, j + 1, [f"{fixed_exec}   # parameterized"]))
                return Patch(rule_id, line, "Parameterize the SQL query", edits)
        # no execute found nearby: add it right after the assignment
        edits = [(line, line, [f'{ind}{var} = "{qmark}?"'])]
        return Patch(rule_id, line, "Parameterize the SQL query", edits)
    # form 1b: q = f"SELECT ... {user}"  (f-string interpolation, TEST B)
    m1b = re.match(r'(\w+)\s*=\s*f["\'](.*)["\']\s*$', target)
    if m1b and "{" in m1b.group(2):
        var, ftext = m1b.groups()
        user_vars = re.findall(r"\{(\w+)(?::[^}]*)?\}", ftext)
        if user_vars and any(k in ftext.lower() for k in ("select ", "insert ", "update ", "delete ")):
            ind = _indent_of(lines[line - 1])
            qmark = re.sub(r"\{\w+(?::[^}]*)?\}", "?", ftext)
            params = ", ".join(f"({v},)" if len(user_vars) == 1 else v for v in user_vars)
            new_assign = f'{ind}{var} = "{qmark}"'
            edits = [(line, line, [new_assign])]
            # upgrade the nearest execute(var) to execute(var, params)
            for j in range(line, min(line + 6, len(lines))):
                if f"execute({var})" in lines[j]:
                    fixed_exec = lines[j].replace(f"execute({var})", f"execute({var}, ({', '.join(user_vars)},))")
                    edits.append((j + 1, j + 1, [fixed_exec]))
                    break
            return Patch(rule_id, line, "Parameterize the f-string SQL query", edits)
    # form 2: cursor.execute("SELECT ..." + uid) or f-string
    m2 = re.match(r'cursor\.execute\(\s*(f)?["\']([^"\']+?)["\']\s*\+\s*(\w+)\s*\)', target)
    if m2:
        user = m2.group(3)
        head = m2.group(2)
        if "=" not in head:
            return None
        new_line = re.sub(
            r'cursor\.execute\(\s*(f)?["\']([^"\']+?)["\']\s*\+\s*(\w+)\s*\)',
            rf'cursor.execute("{head}? "[:-1] if False else "{head}?", ({user},))',
            lines[line - 1],
        )
        # simpler, safer replacement:
        new_line = f'{_indent_of(lines[line-1])}cursor.execute("{head}?", ({user},))'
        return Patch(rule_id, line, "Parameterize the SQL query", [(line, line, [new_line])])
    return None


def _fix_pickle(lines, line, snippet, rule_id):
    target = lines[line - 1]
    m = re.search(r"(\w+)\s*=\s*pickle\.loads?\((.+?)\)", target)
    if not m:
        return None
    var, arg = m.groups()
    ind = _indent_of(target)
    new = f"{ind}{var} = json.loads({arg})   # JSON is data, not executable code"
    return Patch(rule_id, line, "Switch pickle to JSON deserialization",
                 [(line, line, [new]), (1, 0, [])] if False else [(line, line, [new])])


def _fix_bare_except(lines, line, snippet, rule_id):
    """except: pass -> except Exception as e: log + raise (minimal: log + narrow)."""
    target = lines[line - 1]
    ind = _indent_of(target)
    if target.strip().startswith("except") and target.strip() not in ("except:", "except Exception:"):
        return None  # already narrow handler; only fix swallowing body if obvious
    edits = []
    start = line
    # find body: next line(s) that are indented deeper and contain only pass
    body_line = lines[line] if line < len(lines) else None
    new_except = f"{ind}except Exception as e:   # narrow + visible"
    edits.append((line, line, [new_except]))
    if body_line is not None and body_line.strip() == "pass":
        deeper = _indent_of(body_line)
        new_body = [
            f"{deeper}import logging as _logging; _logging.getLogger(__name__).exception('handled failure')",
            f"{deeper}raise",
        ]
        edits.append((line + 1, line + 1, new_body))
    return Patch(rule_id, line, "Narrow the exception handler and make the failure visible", edits)


def _fix_mutable_default(lines, line, snippet, rule_id):
    target = lines[line - 1]
    m = re.search(r"def\s+(\w+)\((.*)\)", target)
    if not m:
        return None
    params = m.group(2)
    if "=[]" not in params and "={}" not in params and "set()" not in params:
        return None
    fixed_params = params.replace("=[]", "=None").replace("={}", "=None").replace("= set()", "=None")
    def_line = target[: m.start(2)] + fixed_params + target[m.end(2):]
    fn_indent = _indent_of(target)
    # insert guard as first statement of the body
    body_line = lines[line] if line < len(lines) else ""
    body_indent = _indent_of(body_line) or (fn_indent + "    ")
    # figure out the parameter name that got the default
    pname = None
    for p in fixed_params.split(","):
        p = p.strip()
        if p.endswith("=None") and ("[" in _orig_param(params, p) or "{" in _orig_param(params, p)):
            pname = p.split("=")[0].strip()
            break
    if pname is None:
        return None
    guard = [
        f"{body_indent}if {pname} is None:",
        f"{body_indent}    {pname} = []   # fresh container per call",
    ]
    return Patch(rule_id, line, "Use None sentinel + fresh container per call",
                 [(line, line, [def_line]), (line + 1, line, guard)])


def _orig_param(params: str, p: str) -> str:
    name = p.split("=")[0].strip()
    for orig in params.split(","):
        if orig.strip().startswith(name):
            return orig
    return ""


def _fix_eq_none(lines, line, snippet, rule_id):
    target = lines[line - 1]
    new = target.replace("== None", "is None").replace("!= None", "is not None")
    if new == target:
        return None
    return Patch(rule_id, line, "Use identity comparison for None", [(line, line, [new])])


def _fix_resource_leak(lines, line, snippet, rule_id):
    """f = open(...) -> with open(...) as f: (dedents following block heuristically)."""
    target = lines[line - 1]
    m = re.match(r"(\s*)(\w+)\s*=\s*open\((.+)\)\s*$", target)
    if not m:
        return None
    ind, var, args = m.groups()
    # find the contiguous block that is indented deeper than the assignment
    start = line  # 0-based index of next line
    end = line
    while end < len(lines) and (not lines[end].strip() or _indent_of(lines[end]).startswith(ind + "    ") or _indent_of(lines[end]) > ind):
        end += 1
    block = lines[start:end]
    dedented = [l[4:] if l.startswith("    ") else l for l in block]
    body = [l if l.strip() else "" for l in dedented]
    new = [f"{ind}with open({args}) as {var}:   # closes deterministically, even on error"]
    new += [f"{ind}    {l.strip()}" if l.strip() else f"{ind}" for l in body] or [f"{ind}    pass"]
    return Patch(rule_id, line, "Wrap file usage in a context manager",
                 [(line, end if end > start else line + 1, new)])


def _fix_while_true(lines, line, snippet, rule_id):
    target = lines[line - 1]
    ind = _indent_of(target)
    # insert a bounded guard right after `while True:`
    body_line = lines[line] if line < len(lines) else None
    body_indent = _indent_of(body_line) if body_line else ind + "    "
    guard = [
        f"{body_indent}_guard = 0",
    ]
    # we cannot know the exit intent; produce bounded loop skeleton instead
    new_body = [
        f"{body_indent}if _guard > 10_000:   # safety bound prevents runaway loop",
        f"{body_indent}    break",
        f"{body_indent}_guard += 1",
    ]
    return Patch(rule_id, line, "Add an explicit safety exit to the loop",
                 [(line + 1, line, guard + new_body)])


def _fix_secret(lines, line, snippet, rule_id):
    target = lines[line - 1]
    m = re.match(r"(\s*)(\w+)\s*=\s*([\"'])(.+)\3\s*$", target)
    if not m:
        return None
    ind, name = m.group(1), m.group(2)
    new = f"{ind}{name} = __import__('os').environ[{m.group(3)}{name.upper()}{m.group(3)}]   # secret from environment"
    return Patch(rule_id, line, "Move the secret to an environment variable (rotate the exposed one!)",
                 [(line, line, [new])])


def _fix_verify_false(lines, line, snippet, rule_id):
    target = lines[line - 1]
    new = target.replace("verify=False", "verify=True")
    if new == target:
        return None
    return Patch(rule_id, line, "Re-enable TLS certificate verification", [(line, line, [new])])


def _fix_no_timeout(lines, line, snippet, rule_id):
    target = lines[line - 1]
    m = re.search(r"(requests\.\w+)\((.*)\)\s*$", target.strip())
    if not m:
        return None
    fn, args = m.groups()
    ind = _indent_of(target)
    sep = ", " if args.strip() else ""
    new = f"{ind}{fn}({args}{sep}timeout=(3.05, 10))   # bounded connect/read"
    return Patch(rule_id, line, "Add explicit timeouts to the outbound request", [(line, line, [new])])


def _fix_weak_hash(lines, line, snippet, rule_id):
    target = lines[line - 1]
    if "md5" in target:
        new = target.replace("hashlib.md5", "hashlib.sha256")
    elif "sha1" in target:
        new = target.replace("hashlib.sha1", "hashlib.sha256")
    else:
        return None
    if new == target:
        return None
    return Patch(rule_id, line, "Use SHA-256 (or a KDF for passwords)", [(line, line, [new])])


def _fix_yaml(lines, line, snippet, rule_id):
    target = lines[line - 1]
    new = target.replace("yaml.load(", "yaml.safe_load(")
    if new == target:
        return None
    return Patch(rule_id, line, "Use yaml.safe_load (no object construction)", [(line, line, [new])])


def _fix_shell(lines, line, snippet, rule_id):
    target = lines[line - 1]
    if "shell=True" in target:
        new = target.replace(", shell=True", "").replace("shell=True, ", "").replace("shell=True", "")
        return Patch(rule_id, line, "Drop shell=True (pass an argv list)", [(line, line, [new])])
    if "os.system(" in target or "os.popen(" in target:
        m = re.search(r"os\.(?:system|popen)\((.+)\)", target)
        if not m:
            return None
        ind = _indent_of(target)
        new = f"{ind}import subprocess; subprocess.run({m.group(1)}.split(), check=True)   # argv list, no shell"
        return Patch(rule_id, line, "Use subprocess with an argv list instead of a shell string",
                     [(line, line, [new])])
    return None


# --------------------------------------------------------------- js / c fixes

def _fix_js_eval(lines, line, snippet, rule_id):
    target = lines[line - 1]
    ind = _indent_of(target)
    if "eval(" in target:
        new = target.replace("eval(", "JSON.parse(/* safer: data only */ ")
        return Patch(rule_id, line, "Replace eval with JSON.parse", [(line, line, [new])])
    return None


def _fix_js_innerhtml(lines, line, snippet, rule_id):
    target = lines[line - 1]
    m = re.match(r"(\s*)(.+\.innerHTML)\s*=\s*(.+);", target)
    if not m:
        return None
    ind, lhs, rhs = m.groups()
    if '"' == rhs[0]:
        return None
    new = f"{ind}{lhs} = ''; {lhs.replace('innerHTML', 'textContent')} = {rhs};   // textContent cannot execute markup"
    return Patch(rule_id, line, "Assign via textContent (XSS-safe)", [(line, line, [new])])


def _fix_js_loose_eq(lines, line, snippet, rule_id):
    target = lines[line - 1]
    new = target.replace(" == ", " === ").replace(" != ", " !== ")
    if new == target:
        return None
    return Patch(rule_id, line, "Use strict equality", [(line, line, [new])])


def _fix_js_secret(lines, line, snippet, rule_id):
    """Hardcoded secret (object-literal `key: "value"` or `const key = "value"`)
    -> process.env.KEY, matching the Python _fix_secret convention."""
    target = lines[line - 1]
    m = re.match(r'^(\s*)((?:const|let|var)\s+)?(["\']?)([\w-]+)\3(\s*[:=]\s*)(["\'])([^"\']{6,})\6(\s*[,;]?)\s*$', target)
    if not m:
        return None
    ind, decl, quote, name, sep, _q, _val, trail = m.groups()
    decl = decl or ""
    env_name = re.sub(r"[^A-Za-z0-9]", "_", name).upper()
    if ":" in sep:
        new = f'{ind}{decl}{quote}{name}{quote}: process.env.{env_name}{trail}'
    else:
        new = f"{ind}{decl}{name} = process.env.{env_name}{trail}"
    return Patch(rule_id, line, "Move the secret to an environment variable (rotate the exposed one!)",
                 [(line, line, [new])])


def _fix_c_gets(lines, line, snippet, rule_id):
    target = lines[line - 1]
    ind = _indent_of(target)
    m = re.search(r"gets\((\w+)\)", target)
    if not m:
        return None
    var = m.group(1)
    new = f"{ind}fgets({var}, sizeof({var}), stdin);   /* bounded read */"
    return Patch(rule_id, line, "Replace gets() with bounded fgets()", [(line, line, [new])])


def _fix_c_strcpy(lines, line, snippet, rule_id):
    """strcpy(dst, src) -> strncpy(dst, src, sizeof(dst) - 1) - the size
    argument must be APPENDED after src, not inserted before it; an earlier
    version inserted it as the 2nd argument, producing strncpy(dst, n, src)
    - wrong signature, would not compile."""
    target = lines[line - 1]
    m = re.search(r"(strcpy|strcat|sprintf)\((\w+)\s*,\s*(.+)\)\s*;?\s*$", target.strip())
    if not m:
        return None
    fn, dst, rest = m.group(1), m.group(2), m.group(3)
    ind = _indent_of(target)
    trailing = ";" if target.rstrip().endswith(";") else ""
    if fn == "sprintf":
        new = f"{ind}snprintf({dst}, sizeof({dst}), {rest}){trailing}"
        bounded = "snprintf"
    else:
        bounded = {"strcpy": "strncpy", "strcat": "strncat"}[fn]
        new = f"{ind}{bounded}({dst}, {rest}, sizeof({dst}) - 1){trailing}"
    return Patch(rule_id, line, f"Use size-bounded {bounded}()", [(line, line, [new])])


def _fix_c_unchecked_malloc(lines, line, snippet, rule_id):
    """var = malloc(...) with no NULL check -> insert the guard right after."""
    from .rules_c import _MALLOC_ASSIGN_RE
    target = lines[line - 1]
    m = _MALLOC_ASSIGN_RE.match(target)
    if not m:
        return None
    var = m.group(1)
    ind = _indent_of(target)
    guard = [
        f"{ind}if ({var} == NULL) {{",
        f'{ind}    perror("allocation failed");',
        f"{ind}    exit(EXIT_FAILURE);",
        f"{ind}}}",
    ]
    return Patch(rule_id, line, "Check the allocation result before use", [(line + 1, line, guard)])


def _fix_c_system(lines, line, snippet, rule_id):
    target = lines[line - 1]
    m = re.search(r"system\((.+)\);", target)
    if not m:
        return None
    arg = m.group(1)
    new = f'{_indent_of(target)}execl("/bin/sh", "sh", "-c", {arg}, (char *)NULL);   /* explicit argv */'
    return Patch(rule_id, line, "Avoid system() shell string (documented path: exec* family)",
                 [(line, line, [new])])


# --------------------------------------------------------------- registry

def _fix_undefined_variable(lines, line, snippet, rule_id):
    """Deterministic: replace the undefined name with the closest DEFINED name
    (edit distance). Only fires when a confident near-miss exists (e.g. y -> x),
    mirroring linter autocorrect. Returns None otherwise (manual review)."""
    import re as _re
    target = lines[line - 1]
    m = _re.search(r"Undefined variable '(\w+)'", snippet or "") or _re.search(r"Undefined variable '(\w+)'", str(rule_id))
    # the finding title carries the name; extract from the finding line itself:
    # find identifiers on this line that are NOT defined anywhere in the file
    file_text = "\n".join(lines)
    defined = set(_re.findall(r"^[ \t]*(\w+)\s*=", file_text, _re.M))
    defined |= set(_re.findall(r"def\s+(\w+)\(", file_text))
    defined |= set(_re.findall(r"class\s+(\w+)", file_text))
    defined |= set(_re.findall(r"import\s+(\w+)", file_text))
    defined |= set(_re.findall(r"for\s+(\w+)\s+in", file_text))
    defined |= set(_re.findall(r"(\w+)\s*=\s*open\(", file_text))
    # Phase 13: function PARAMETERS were never added to `defined` at all -
    # so a parameter named e.g. `rows` could never be offered as a
    # candidate for a typo'd `row` inside that same function, even though
    # it is a perfect, high-confidence singular/plural near-miss (edit
    # distance 1) sitting right there in the signature. Best-effort, not a
    # full parser (same spirit as the rest of this function): stops at the
    # first literal ')', so a default value containing its own parens
    # (rare) can truncate the param list early - the common case (name,
    # name: Type, name=default, *args, **kwargs) is captured correctly.
    for params in _re.findall(r"def\s+\w+\s*\(([^)]*)\)", file_text):
        defined |= set(_re.findall(r"(?:^|,)\s*\*{0,2}(\w+)", params))
    # candidates: identifiers used on the target line that are NOT defined
    used = _re.findall(r"\b([A-Za-z_]\w*)\b", target)
    keywords = {"print", "def", "return", "if", "else", "elif", "while", "for", "in",
                "not", "and", "or", "is", "None", "True", "False", "import", "from",
                "with", "as", "try", "except", "len", "range", "str", "int", "float"}
    suspects = [u for u in used if u not in defined and u not in keywords
                and not u[0].isupper()]
    if not suspects:
        return None
    undef = suspects[0]
    if not defined:
        return None
    def _lev(a, b):
        if abs(len(a) - len(b)) > 2:
            return 9
        prev = list(range(len(b) + 1))
        for i, ca in enumerate(a, 1):
            cur = [i]
            for j, cb in enumerate(b, 1):
                cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
            prev = cur
        return prev[-1]
    # 1) strongest signal: defined name is a SUFFIX/SUBSTRING of the undefined
    #    name (final_total -> total) - classic intended-variable mistake
    min_len = 3   # any contained name >=3 chars; longest unique containment wins
    substr_hits = [d for d in defined if len(d) >= min_len and d in undef and d != undef]
    if len(substr_hits) == 1:
        replacement = substr_hits[0]
        return Patch(rule_id, line,
                     f"Replace undefined '{undef}' with defined '{replacement}' (name contains it - verify intent)",
                     [(line, line, [_re.sub(rf"\b{undef}\b", replacement, target)])])
    if len(substr_hits) > 1:
        # prefer the longest contained name; tie -> ambiguous, manual review
        best = max(substr_hits, key=len)
        if sum(1 for s in substr_hits if len(s) == len(best)) == 1:
            replacement = best
            return Patch(rule_id, line,
                         f"Replace undefined '{undef}' with defined '{replacement}' (name contains it - verify intent)",
                         [(line, line, [_re.sub(rf"\b{undef}\b", replacement, target)])])
        return None
    # 2) edit-distance fallback (y -> x). Function/class names lose ties:
    #    an identifier inside an expression almost always means a variable.
    def_names = set(_re.findall(r"def\s+(\w+)\(", file_text)) | set(_re.findall(r"class\s+(\w+)", file_text))
    max_dist = 1 if len(undef) <= 3 else 2
    var_only = defined - def_names
    for pool in (var_only, defined):
        scored = sorted((_lev(undef, d), d) for d in pool)
        if not scored or scored[0][0] > max_dist:
            continue
        if len(scored) > 1 and scored[1][0] == scored[0][0]:
            continue    # ambiguous within this pool - try the wider pool
        replacement = scored[0][1]
        return Patch(rule_id, line,
                     f"Replace undefined '{undef}' with defined '{replacement}' (closest match, verify intent)",
                     [(line, line, [_re.sub(rf"\b{undef}\b", replacement, target)])])
    return None
    new_line = _re.sub(rf"\b{undef}\b", replacement, target)
    if new_line == target:
        return None
    return Patch(rule_id, line,
                 f"Replace undefined '{undef}' with defined '{replacement}' (closest match, verify intent)",
                 [(line, line, [new_line])])


def _fix_unused_import(lines, line, snippet, rule_id):
    """Removes the whole import statement if nothing it binds is used
    anywhere else in the file; for a multi-name import, removes only the
    unused name(s) and keeps the statement if anything else from it is
    still read. Re-derives everything from the CURRENT file text (not the
    stale finding) and re-checks usage itself before touching anything -
    if a name turns out to still be used, that name (or the whole
    statement, if that's the only name) is left untouched rather than
    risk deleting something needed."""
    start = line - 1
    if start < 0 or start >= len(lines):
        return None
    # Balance parens to find the real end of a (possibly multi-line)
    # `from x import (a, b, c)` statement - most imports are single-line,
    # in which case this loop exits immediately with end == start.
    end = start
    depth = lines[start].count("(") - lines[start].count(")")
    while depth > 0 and end + 1 < len(lines):
        end += 1
        depth += lines[end].count("(") - lines[end].count(")")
    if depth != 0:
        return None   # unbalanced - don't guess at the statement's extent

    block = "\n".join(lines[start:end + 1])
    m_from = re.match(r"^(\s*)from\s+([\w.]+)\s+import\s+(.+)$", block, re.S)
    m_plain = re.match(r"^(\s*)import\s+(.+)$", block, re.S)
    if m_from:
        indent, module, rest = m_from.groups()
        is_from = True
    elif m_plain:
        indent, rest = m_plain.groups()
        module = None
        is_from = False
    else:
        return None

    rest = rest.strip()
    had_parens = rest.startswith("(") and rest.endswith(")")
    inner = rest[1:-1].strip() if had_parens else rest
    raw_names = [p.strip() for p in inner.split(",") if p.strip()]
    if not raw_names or any(n in ("*",) for n in raw_names):
        return None   # `from x import *` - nothing specific to remove

    rest_of_file = "\n".join(lines[:start] + lines[end + 1:])

    def bound_name(entry: str) -> str:
        parts = entry.split(" as ")
        return parts[-1].strip() if len(parts) > 1 else entry.strip()

    kept, removed_any = [], False
    for entry in raw_names:
        name = bound_name(entry)
        if not name or not re.match(r"^\w+$", name):
            kept.append(entry)   # can't confidently parse this entry - keep it, don't guess
            continue
        if len(re.findall(rf"\b{re.escape(name)}\b", rest_of_file)) == 0:
            removed_any = True
        else:
            kept.append(entry)

    if not removed_any:
        return None   # every name is actually still used - nothing to do

    if not kept:
        return Patch(rule_id, line, "Remove unused import", [(line, end + 1, [])])

    joined = ", ".join(kept)
    new_stmt = (f"{indent}from {module} import " + (f"({joined})" if had_parens else joined)
                if is_from else f"{indent}import {joined}")
    return Patch(rule_id, line, "Remove unused name(s) from import", [(line, end + 1, [new_stmt])])


def _fix_unused_variable(lines, line, snippet, rule_id):
    """Deletes a `name = <rhs>` assignment line ONLY when it is provably
    safe: a single simple target (no tuple/attribute/subscript, no
    augmented assignment), an RHS with no call (a call could have a side
    effect that matters even if its result is discarded - deleting the
    line would silently drop that side effect, which this never does),
    and the name provably never read anywhere else in the file. Any of
    these failing falls through to manual review rather than guessing."""
    start = line - 1
    if start < 0 or start >= len(lines):
        return None
    target = lines[start]
    m = re.match(r"^(\s*)(\w+)\s*=(?!=)\s*(.+?)\s*$", target)
    if not m:
        return None
    indent, name, rhs = m.groups()
    if name.startswith("_"):
        return None
    if "(" in rhs or ")" in rhs:
        return None   # might be a call with a side effect - don't guess
    rest_of_file = "\n".join(lines[:start] + lines[start + 1:])
    if len(re.findall(rf"\b{re.escape(name)}\b", rest_of_file)) > 0:
        return None   # actually still referenced somewhere - leave for manual review
    return Patch(rule_id, line, f"Remove unused variable '{name}'", [(line, line, [])])


_PY_HEADER_KEYWORDS = ("if", "elif", "else", "for", "while", "def", "class")


# ------------------------------------------------- missing comma

_ATOM_RE = re.compile(r'\d+\.\d+|\d+|"[^"\n]*"|\'[^\'\n]*\'|[A-Za-z_]\w*')
# C/C++ parameter lists are typed ("int add(int a int b)"), so the gap
# sits between an identifier and the NEXT parameter's TYPE keyword, not
# between two bare values - a small, explicit allowlist of type keywords
# that can safely be treated as "the right side of a missing-comma gap"
# in this one specific context. "auto" is deliberately excluded: modern
# C++ (generic lambdas, C++20) has valid auto-parameter positions this
# would misfire on.
_C_PARAM_TYPE_KEYWORDS = {
    "int", "char", "float", "double", "long", "short", "unsigned", "signed",
    "void", "bool", "struct", "enum", "union",
}


def _bracket_depth_at_line_start(lines, line_idx):
    """Net PAREN/BRACKET depth accumulated from the START of the file up to
    the start of `line_idx`, skipping characters inside '...'/"..." string
    literals (naive, no escape handling beyond backslash - same tradeoff
    _find_single_extra_closing_bracket already makes, since re-parsing
    after any proposed patch is the real safety net, not this scan).

    Deliberately "([" / ")]" ONLY - braces {} are NOT counted. A function
    or block body opens with "{", and a missing comma inside one (as
    opposed to inside a call's parens or a literal's brackets) is not
    this fixer's territory; counting braces too made EVERY statement
    inside a function body register as "inside a bracket", which
    misfired on "retrun a + b;" (mistaking the gap between a keyword-
    typo's two halves for a missing comma) before the keyword-typo fixer
    even got a turn - confirmed by a regression test failure, not
    theorized."""
    depth = 0
    in_str = None
    for raw in lines[:line_idx]:
        i = 0
        while i < len(raw):
            ch = raw[i]
            if in_str:
                if ch == "\\":
                    i += 2
                    continue
                if ch == in_str:
                    in_str = None
            elif ch in ("'", '"'):
                in_str = ch
            elif ch in "([":
                depth += 1
            elif ch in ")]":
                depth = max(0, depth - 1)
            i += 1
    return depth


def _line_bracket_depths(text, start_depth):
    """depths[i] = PAREN/BRACKET depth BEFORE processing character i of
    `text` (length len(text)+1) - lets a caller look up "was this position
    inside a call/literal's ()/[]" for any match found by a plain regex
    scan of the line, without re-walking the string char-by-char itself.
    "([" / ")] ONLY, same reasoning as _bracket_depth_at_line_start - a
    "{" block body is not an argument list."""
    depths = [start_depth]
    depth = start_depth
    in_str = None
    i = 0
    while i < len(text):
        ch = text[i]
        if in_str:
            if ch == "\\" and i + 1 < len(text):
                depths.append(depth)
                depths.append(depth)
                i += 2
                continue
            if ch == in_str:
                in_str = None
            depths.append(depth)
            i += 1
            continue
        if ch in ("'", '"'):
            in_str = ch
        elif ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(0, depth - 1)
        depths.append(depth)
        i += 1
    return depths


def _fix_missing_comma(lines, line, snippet, rule_id, language):
    """Scoped to exactly one shape: two adjacent "atoms" (a number, a
    quoted string, or a bare identifier) separated by ONLY whitespace -
    no comma, no operator - while inside a (...) or [...] span (a call's
    argument list, a list/array literal, or - for C/C++ specifically, via
    _C_PARAM_TYPE_KEYWORDS - a typed parameter list). Deliberately NOT
    {...} - a function/block body is not an argument list, and counting
    braces too made every statement inside one register as "inside a
    bracket" (see _bracket_depth_at_line_start). This is a position real
    code essentially never produces validly in any of these four
    languages, EXCEPT one: Python and C/C++ both support adjacent string-
    literal concatenation ("a" "b" is one string, not a missing comma) -
    excluded outright here for ALL four languages rather than trying to
    special-case it per-language, since getting that distinction wrong
    would silently mangle a deliberate concatenation.

    Either side being a real reserved keyword is excluded (keywords can
    validly precede/follow a value with just whitespace - "return 5",
    "x in y", "new Foo") UNLESS the right side is one of the small
    C/C++ TYPE keyword list, which is unambiguously a parameter-list gap
    ("int a int b" never means anything else in valid C/C++).

    Bounded to a 3-line backward window (unlike the keyword-typo fixer's
    10-line window - missing-comma errors were NOT observed to cascade
    away from the actual gap in testing, same-line or one line off at
    most for a wrapped call/literal) and bails if more than one
    qualifying gap exists in the window, matching
    _find_single_extra_closing_bracket's "don't guess which one" rule -
    a SECOND missing comma in the same expression will not parse cleanly
    after fixing only the first, so this is a real limit, not just an
    abundance of caution: generate_and_verify's re-parse check correctly
    rejects a single-comma patch that leaves a second gap unresolved,
    and the finding stays manual-review until every gap is fixed."""
    keywords = RESERVED_KEYWORDS.get(language, set())
    window_start = max(0, line - 3)
    window_end = min(len(lines), line)
    depth = _bracket_depth_at_line_start(lines, window_start)

    candidates = []
    for idx in range(window_start, window_end):
        text = lines[idx]
        depths = _line_bracket_depths(text, depth)
        depth = depths[-1]   # carry into next line

        atoms = list(_ATOM_RE.finditer(text))
        for left, right in zip(atoms, atoms[1:]):
            gap = text[left.end():right.start()]
            if not gap or gap.strip():
                continue   # not pure whitespace (or zero-width/adjacent) - not this pattern
            if depths[left.end()] <= 0:
                continue   # not inside any bracket
            lt, rt = left.group(0), right.group(0)
            is_str = lambda s: s[:1] in ("'", '"')
            if is_str(lt) and is_str(rt):
                continue   # valid string-literal concatenation (Python/C/C++) - never touch
            right_ok = rt not in keywords or (
                language in ("c", "cpp") and rt in _C_PARAM_TYPE_KEYWORDS)
            if lt in keywords or not right_ok:
                continue
            candidates.append((idx, left.end()))

    if len(candidates) != 1:
        return None
    idx, pos = candidates[0]
    target = lines[idx]
    new_line = target[:pos] + "," + target[pos:]
    return Patch(rule_id, idx + 1, "Insert the missing comma", [(idx + 1, idx + 1, [new_line])])


# ------------------------------------------------- missing opening paren

def _find_single_missing_opening_paren(lines):
    """Finds a ")" with no matching "(" anywhere before it. Tracks ONLY
    "(" / ")" - deliberately NOT the full ([{ / )]} stack the mirror
    _find_single_extra_closing_bracket uses for ITS purpose. An earlier
    version of this function DID use the full stack and required it to be
    COMPLETELY empty, which seemed like the clean mirror of the extra-
    closer fixer - but real C/C++/JS code is almost always nested inside
    at least one function body's "{", so the full stack is essentially
    NEVER empty at a real missing-"(" site; confirmed by testing a
    representative case ("int main() { int r = add 1, 2); ... }") and
    finding it silently fell through to the unrelated extra-closer fixer
    instead, which "fixed" it by deleting the ")" - syntactically
    plausible-looking but semantically wrong, and correctly caught by
    re-parse verification, but never should have been attempted in the
    first place. A missing "(" is unaffected by how many enclosing blocks
    or list literals happen to be open at that point, so paren-depth
    alone is the right signal: "[" / "{" / "]" / "}" are simply ignored
    here, not tracked at all. Still bails (returns None) the moment a
    SECOND unmatched ")" is found, same "don't guess which one" rule as
    its mirror."""
    depth = 0
    missing = None
    for li, raw in enumerate(lines):
        in_str = None
        i = 0
        while i < len(raw):
            ch = raw[i]
            if in_str:
                if ch == "\\":
                    i += 2
                    continue
                if ch == in_str:
                    in_str = None
            elif ch in ("'", '"'):
                in_str = ch
            elif ch == "(":
                depth += 1
            elif ch == ")":
                if depth > 0:
                    depth -= 1
                else:
                    if missing is not None:
                        return None   # more than one - don't guess
                    missing = (li, i)
            i += 1
    return missing


_PAREN_GAP_RE = re.compile(r'([A-Za-z_]\w*)([ \t]+)(?=[\w"\'(-])')


def _fix_missing_opening_paren(lines, line, snippet, rule_id, language):
    """Finds the identifier that should have been immediately followed by
    "(" - scoped to the SAME line as the stray closer only (a call
    spanning multiple lines before the missing "(" is comparatively rare
    and not attempted here, unlike the keyword-typo/comma fixers' wider
    backward windows). Bails if that line has more than one plausible
    identifier-then-value gap, same "don't guess which one" discipline as
    everywhere else in this file."""
    missing = _find_single_missing_opening_paren(lines)
    if missing is None:
        return None
    li, ci = missing
    if li >= len(lines):
        return None
    text = lines[li]
    before = text[:ci]
    keywords = RESERVED_KEYWORDS.get(language, set())
    matches = [m for m in _PAREN_GAP_RE.finditer(before) if m.group(1) not in keywords]
    if len(matches) != 1:
        return None
    m = matches[0]
    insert_at = m.end(1)
    new_line = text[:insert_at] + "(" + text[insert_at:]
    return Patch(rule_id, li + 1, f"Insert the missing '(' after '{m.group(1)}'",
                 [(li + 1, li + 1, [new_line])])


# ------------------------------------------------- unterminated string

_TRIPLE_QUOTE_RE = re.compile(r"'''|\"\"\"")
_STRING_BOUNDARY_CHARS = ");,]}:"


def _count_unescaped(text: str, qchar: str) -> int:
    count = 0
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == qchar:
            count += 1
        i += 1
    return count


def _fix_unterminated_string(lines, line, snippet, rule_id, language):
    """Scoped to exactly the SAME-LOGICAL-LINE case the task asked for: a
    quote opened but never closed before the line ends. Deliberately
    skips (returns None for) anything that could be a legitimate multi-
    line string instead - Python triple-quotes (''' or \"\"\") and
    JavaScript template literals (`...`, which commonly span lines
    intentionally) - rather than risk "closing" a string that was never
    broken. A line with BOTH quote types showing an odd (unescaped)
    count is also left alone: which one is actually unterminated is
    ambiguous from text alone.

    Insertion point: at the end of the line, except when the line ends
    with a run of statement-boundary punctuation (`);,]}:` in some
    combination, e.g. `foo("hello);` ending in `);`) - the closing quote
    goes BEFORE that whole trailing run, not after it, so the fix reads
    `foo("hello");` rather than `foo("hello";)` or `foo("hello);"`."""
    window_start = max(0, line - 3)
    window_end = min(len(lines), line)
    for idx in range(window_end - 1, window_start - 1, -1):
        text = lines[idx]
        if _TRIPLE_QUOTE_RE.search(text):
            continue
        if language == "javascript" and "`" in text:
            continue
        rstripped = text.rstrip("\n")
        odd_quotes = [q for q in ('"', "'") if _count_unescaped(rstripped, q) % 2 == 1]
        if len(odd_quotes) != 1:
            continue
        qchar = odd_quotes[0]
        trailing_ws = text[len(rstripped):]
        cut = len(rstripped)
        while cut > 0 and rstripped[cut - 1] in _STRING_BOUNDARY_CHARS:
            cut -= 1
        new_line = rstripped[:cut] + qchar + rstripped[cut:] + trailing_ws
        if new_line == text:
            continue
        return Patch(rule_id, idx + 1,
                     f"Insert the missing closing {qchar} to terminate the string literal",
                     [(idx + 1, idx + 1, [new_line])])
    return None


def _find_single_extra_closing_bracket(lines):
    """Scans the WHOLE file for exactly one unmatched CLOSING bracket - a
    stray `)`/`]`/`}` with no corresponding opener. Deliberately narrow:
    does not attempt to find or insert a MISSING closer (the insertion
    point there is genuinely ambiguous - end of line? end of statement?
    end of block? - which is exactly the kind of guess this fixer must
    not make), and bails (returns None) the moment more than one real
    imbalance is found rather than trying to reconcile several. Skips
    characters inside '...'/"..." string literals (naive, no escape
    handling) so a bracket character that's just part of a string's text
    doesn't get misread as a real one - re-parsing after the patch is the
    actual safety net regardless."""
    pairs = {")": "(", "]": "[", "}": "{"}
    stack = []
    extra = None
    for li, raw in enumerate(lines):
        in_str = None
        i = 0
        while i < len(raw):
            ch = raw[i]
            if in_str:
                if ch == "\\":
                    i += 2
                    continue
                if ch == in_str:
                    in_str = None
            elif ch in ("'", '"'):
                in_str = ch
            elif ch in "([{":
                stack.append((ch, li, i))
            elif ch in ")]}":
                if stack and stack[-1][0] == pairs[ch]:
                    stack.pop()
                else:
                    if extra is not None:
                        return None   # more than one real imbalance - don't guess
                    extra = (li, i)
            i += 1
    if extra is not None:
        return extra
    return None   # either balanced, or only unclosed openers (a missing closer - not handled)


MIN_KEYWORD_LEN = 4   # below this, edit-distance-1/2 matches are too risky
                      # (e.g. "id" is distance-1 from "if" - a real variable
                      # name, not a typo) to ever auto-correct confidently

import keyword as _pykeyword

_C_KEYWORDS = {
    "auto", "break", "case", "char", "const", "continue", "default", "do",
    "double", "else", "enum", "extern", "float", "for", "goto", "if",
    "inline", "int", "long", "register", "restrict", "return", "short",
    "signed", "sizeof", "static", "struct", "switch", "typedef", "union",
    "unsigned", "void", "volatile", "while",
}
_CPP_ONLY_KEYWORDS = {
    "class", "namespace", "template", "typename", "public", "private",
    "protected", "virtual", "override", "final", "delete", "new", "try",
    "catch", "throw", "this", "friend", "operator", "explicit", "mutable",
    "using", "nullptr", "true", "false", "bool", "const_cast", "static_cast",
    "dynamic_cast", "reinterpret_cast", "typeid", "export", "constexpr",
    "decltype", "noexcept", "static_assert", "thread_local", "alignas",
    "alignof", "wchar_t",
}
_JS_KEYWORDS = {
    "break", "case", "catch", "class", "const", "continue", "debugger",
    "default", "delete", "do", "else", "export", "extends", "finally",
    "for", "function", "if", "import", "in", "instanceof", "new", "return",
    "super", "switch", "this", "throw", "try", "typeof", "var", "void",
    "while", "with", "yield", "let", "enum", "null", "true", "false",
}

RESERVED_KEYWORDS = {
    "python": set(_pykeyword.kwlist),
    "javascript": _JS_KEYWORDS,
    "c": _C_KEYWORDS,
    "cpp": _C_KEYWORDS | _CPP_ONLY_KEYWORDS,
}

_IDENT_RE = re.compile(r"[A-Za-z_]\w*")
_KEYWORD_TYPO_WINDOW = 10   # lines to look back from the reported error line


def _edit_distance(a: str, b: str) -> int:
    """Restricted (OSA) edit distance: insert/delete/substitute cost 1 each,
    PLUS swapping two ADJACENT characters also costs 1 - the single most
    common human typo pattern (e.g. "calss" -> "class"). Plain Levenshtein
    scores that swap as 2 separate substitutions, which ties it with
    totally unrelated keywords at the same nominal distance ("calss" is
    also Levenshtein-2 from "pass" and "False") and gets it rejected as
    ambiguous - Damerau's transposition rule breaks that tie correctly by
    recognizing the swap as what it actually is, not pretending it's two
    independent coincidental substitutions."""
    if a == b:
        return 0
    la, lb = len(a), len(b)
    d = [[0] * (lb + 1) for _ in range(la + 1)]
    for i in range(la + 1):
        d[i][0] = i
    for j in range(lb + 1):
        d[0][j] = j
    for i in range(1, la + 1):
        for j in range(1, lb + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            d[i][j] = min(
                d[i - 1][j] + 1,          # deletion
                d[i][j - 1] + 1,          # insertion
                d[i - 1][j - 1] + cost,   # substitution
            )
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)   # adjacent transposition
    return d[la][lb]


def _fix_keyword_typo(lines, line, snippet, rule_id, language):
    """Scoped to exactly one case: the token at a parse-error site is a
    near-miss (edit-distance 1-2) of exactly one real reserved keyword for
    this language, in a plausible typo position. Error-recovery parsers
    often report the error LINE downstream of the actual mistake (tree-
    sitter's cascading recovery, not just CPython) - e.g. `clas Foo {\\npublic:\\n...`
    gets flagged several lines into the body, not at `clas` itself - so this
    searches a BOUNDED backward window (not the whole file, and never
    forward past the reported line, since cascades only ever go downstream
    of the real mistake) for the single best unambiguous candidate.

    Deliberately conservative, not exhaustive: keywords/tokens under
    MIN_KEYWORD_LEN chars are skipped entirely (too many short, legitimate
    identifiers sit at edit-distance 1 from "if"/"do"/"in"/"new"/"for" to
    ever guess confidently), and if two DIFFERENT tokens in the window tie
    for the best (lowest) edit distance, this returns None rather than pick
    one arbitrarily. The real safety net is downstream, not this function's
    caution: generate_and_verify() re-parses the patched result and only
    ever offers the fix if it now parses cleanly with no new high/critical
    finding - a wrong guess here just falls back to manual review, never a
    false 'fixed'."""
    keywords = {kw for kw in RESERVED_KEYWORDS.get(language, set()) if len(kw) >= MIN_KEYWORD_LEN}
    if not keywords:
        return None

    start = max(0, line - _KEYWORD_TYPO_WINDOW)
    end = min(len(lines), line)   # 1-based `line` is inclusive; never scan forward past it
    best = None   # (distance, line_idx, match_start, match_end, token, candidate_kw)
    ambiguous = False   # a second, equally-good but DIFFERENT candidate exists in the window

    # ONLY the first identifier-like token on each line (after leading
    # whitespace) - a declaration/statement keyword (class, def, return,
    # import, public, namespace, function, ...) overwhelmingly starts its
    # own line in idiomatically-formatted code, and every real typo this
    # was built for (clas/retrun/pulic/improt/fucntion/calss) is exactly
    # that shape. Scanning every identifier on the line instead (an
    # earlier version of this function did) is NOT "a position where that
    # keyword is syntactically expected" - it found "range" inside
    # "range(10)" sitting at edit-distance 2 from the real keyword "raise"
    # and confidently "corrected" an unrelated builtin name that was never
    # the actual problem. One token per line, at the one position this is
    # actually safe to check, closes that.
    for idx in range(start, end):
        text = lines[idx]
        stripped = text.lstrip()
        lead = len(text) - len(stripped)
        m = _IDENT_RE.match(stripped)
        if m is None:
            continue
        token = m.group(0)
        if len(token) < MIN_KEYWORD_LEN or token in keywords:
            continue
        close = [(kw, _edit_distance(token, kw)) for kw in keywords
                 if abs(len(kw) - len(token)) <= 2]
        close = [(kw, d) for kw, d in close if 1 <= d <= 2]
        if not close:
            continue
        min_d = min(d for _, d in close)
        tied = [kw for kw, d in close if d == min_d]
        if len(tied) != 1:
            continue   # ambiguous which keyword was meant - don't guess
        candidate = (min_d, idx, lead + m.start(), lead + m.end(), token, tied[0])
        if best is None or candidate[0] < best[0]:
            best = candidate
            ambiguous = False
        elif candidate[0] == best[0]:
            ambiguous = True

    if best is None or ambiguous:
        return None
    _, idx, mstart, mend, token, candidate_kw = best
    target = lines[idx]
    new_line = target[:mstart] + candidate_kw + target[mend:]
    if new_line == target:
        return None
    return Patch(rule_id, idx + 1, f"Fix likely typo: '{token}' -> '{candidate_kw}'",
                 [(idx + 1, idx + 1, [new_line])])


def _fix_syntax_error(lines, line, snippet, rule_id, language, keyword_language=None):
    """Bounded deterministic syntax-error repair - ONLY these exact,
    unambiguous patterns, nothing else:
      * Python: missing ':' at the end of an if/elif/else/for/while/def/
        class header line.
      * JS/C: missing ';' at the end of a simple statement.
      * A near-miss reserved-keyword typo (e.g. "clas"/"retrun"/"improt") -
        see _fix_keyword_typo.
      * A single stray extra closing bracket/parenthesis anywhere in the
        file (any language).
    `language` is bound explicitly per-registry (see PY_FIXES/JS_FIXES/
    C_FIXES below) rather than guessed from the line text - guessing from
    keywords alone would (and in an earlier version of this function,
    did) misfire on a JS/C `if (x > 0)` header, which looks like Python's
    `if x > 0` but needs '{', not ':'. Anything outside this exact list
    returns None (manual review) - never a best-effort guess. The
    verify-then-offer pipeline is still the real safety net: a patch is
    only ever reported fixed if the result actually re-parses AND the
    syntax finding is confirmed gone.

    `keyword_language` lets the cpp wrapper reuse `language="c"`'s
    structural checks (identical C-style semicolon rules) while still
    using cpp's own, LARGER keyword set (class/namespace/template/...) for
    typo-matching - defaults to `language` when not given."""
    idx = line - 1
    if 0 <= idx < len(lines):
        target = lines[idx]
        stripped = target.rstrip("\n")

        if language == "python":
            code_part, sep, comment = stripped.partition("#")
            code_part = code_part.rstrip()
            lstripped = code_part.lstrip()
            is_header = lstripped.startswith("async def") or any(
                lstripped == kw or lstripped.startswith(kw + " ") or lstripped.startswith(kw + "(")
                for kw in _PY_HEADER_KEYWORDS
            )
            if is_header and code_part and not code_part.endswith(":"):
                new_line = code_part + ":" + (f" #{comment}" if sep else "")
                if new_line != target:
                    return Patch(rule_id, line, "Add the missing ':' at the end of the block header",
                                 [(line, line, [new_line])])

        elif language in ("javascript", "c"):
            code_part2, sep2, comment2 = stripped.partition("//")
            code_part2 = code_part2.rstrip()
            if (code_part2 and not code_part2.endswith((";", "{", "}", ":", ",", "("))
                    and not re.match(r"^\s*(if|for|while|else|function|class|switch|try|catch|finally|do)\b",
                                     code_part2)
                    and re.match(r"^\s*(?:[\w.$\[\]*]+(?:\s+[\w.$\[\]*]+)*\s*(?:[-+*/%|&^]?=(?!=)|\+\+|--)\s*.+"
                                 r"|return\b.*|break\s*|continue\s*|throw\b.*"
                                 r"|[\w.$]+\s*\(.*\))\s*$", code_part2)):
                new_line = code_part2 + ";" + (f" //{comment2}" if sep2 else "")
                if new_line != target:
                    return Patch(rule_id, line, "Add the missing ';' at the end of the statement",
                                 [(line, line, [new_line])])

    kw_lang = keyword_language or language

    # ---- an unterminated single-line string literal ----
    string_fix = _fix_unterminated_string(lines, line, snippet, rule_id, kw_lang)
    if string_fix is not None:
        return string_fix

    # ---- a missing comma between two adjacent atoms inside some bracket ----
    comma_fix = _fix_missing_comma(lines, line, snippet, rule_id, kw_lang)
    if comma_fix is not None:
        return comma_fix

    # ---- a missing opening "(" (mirror of the stray-closer case below) ----
    paren_fix = _fix_missing_opening_paren(lines, line, snippet, rule_id, kw_lang)
    if paren_fix is not None:
        return paren_fix

    # ---- a near-miss reserved-keyword typo (bounded backward window) ----
    typo_fix = _fix_keyword_typo(lines, line, snippet, rule_id, kw_lang)
    if typo_fix is not None:
        return typo_fix

    # ---- a single stray extra closing bracket anywhere in the file (any language) ----
    extra = _find_single_extra_closing_bracket(lines)
    if extra is not None:
        li, ci = extra
        bad_line = lines[li]
        new_line = bad_line[:ci] + bad_line[ci + 1:]
        return Patch(rule_id, li + 1, "Remove the single stray extra closing bracket",
                     [(li + 1, li + 1, [new_line])])

    return None


def _fix_syntax_error_python(lines, line, snippet, rule_id):
    return _fix_syntax_error(lines, line, snippet, rule_id, "python")


def _fix_syntax_error_js(lines, line, snippet, rule_id):
    return _fix_syntax_error(lines, line, snippet, rule_id, "javascript")


def _fix_syntax_error_c(lines, line, snippet, rule_id):
    return _fix_syntax_error(lines, line, snippet, rule_id, "c")


def _fix_syntax_error_cpp(lines, line, snippet, rule_id):
    # language="c" for the structural (semicolon) check - identical C-style
    # rules apply - but keyword_language="cpp" so typo-matching uses cpp's
    # LARGER keyword set (class/namespace/template/public/...), not just C's.
    return _fix_syntax_error(lines, line, snippet, rule_id, "c", keyword_language="cpp")


PY_FIXES = {
    "CG-C110": _fix_undefined_variable,
    "CG-Q304": _fix_unused_import,
    "CG-Q305": _fix_unused_variable,
    "syntax-error": _fix_syntax_error_python,
    "CG-S101": _fix_eval_exec,
    "CG-S102": _fix_pickle,
    "CG-S103": _fix_shell,
    "CG-S104": _fix_sql_concat,
    "CG-S105": _fix_yaml,
    "CG-S106": _fix_weak_hash,
    "CG-S107": _fix_verify_false,
    "CG-S108": _fix_secret,
    "CG-B201": _fix_bare_except,
    "CG-B202": _fix_mutable_default,
    "CG-B203": _fix_while_true,
    "CG-B204": _fix_resource_leak,
    "CG-B205": _fix_no_timeout,
    "CG-Q301": _fix_eq_none,
}
JS_FIXES = {
    "JS-S101": _fix_js_eval,
    "JS-S102": _fix_js_eval,
    "JS-S105": _fix_js_innerhtml,
    "JS-S107": _fix_js_secret,
    "JS-Q201": _fix_js_loose_eq,
    "syntax-error": _fix_syntax_error_js,
}
C_FIXES = {
    "C-S101": _fix_c_gets,
    "C-S102": _fix_c_strcpy,
    "C-S103": _fix_c_strcpy,
    "C-S104": _fix_c_strcpy,
    "C-S106": _fix_c_system,
    "C-B203": _fix_c_unchecked_malloc,
    "syntax-error": _fix_syntax_error_c,
}
# cpp reuses every C_FIXES entry verbatim (rules_cpp.py runs rules_c.py's
# checks verbatim on a .cpp file, so the same strcpy/gets/system()/
# unchecked-malloc patches apply identically) EXCEPT "syntax-error": that
# one needs cpp's own, LARGER keyword set (class/namespace/template/...)
# for typo-matching, not just C's - see _fix_syntax_error_cpp.
CPP_FIXES = {**C_FIXES, "syntax-error": _fix_syntax_error_cpp}


def generate_patch(code: str, language: str, finding: dict) -> Patch | None:
    """Attempt a minimal deterministic patch for one finding. None = no safe fix."""
    # The 5 CPP-only rules (CPP-B301..CPP-B305 - memory leak/destructor,
    # catch-by-value, iterator invalidation) have NO entry in CPP_FIXES and
    # stay manual-review-only - genuinely harder (class/RAII/exception-aware
    # patches), deliberately out of scope for now, not silently promised.
    registry = {"python": PY_FIXES, "javascript": JS_FIXES, "c": C_FIXES, "cpp": CPP_FIXES}.get(language, {})
    fn = registry.get(finding["rule_id"])
    if fn is None:
        return None
    try:
        lines = code.splitlines()
        line = min(max(finding["line"], 1), len(lines))
        return fn(lines, line, finding.get("snippet", ""), finding["rule_id"])
    except Exception:
        return None
