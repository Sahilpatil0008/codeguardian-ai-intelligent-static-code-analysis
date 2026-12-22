"""
CodeGuardian AI - Explanation & fix recommendation generator.

An offline, deterministic "LLM-style" explanation engine: for every finding
it produces a natural-language explanation (what / why it matters / how to
fix) plus a concrete fixed code snippet, mimicking the output of an LLM
code-review assistant without any network dependency.

If a real LLM API key is configured later (app/explainer_llm.py stub), this
module serves as the guaranteed fallback.
"""
from __future__ import annotations

import hashlib
from typing import Optional

from ..analysis.security_rules import Finding


def _pick(options: list[str], seed: str) -> str:
    """Deterministically pick a sentence variant so output is stable per input."""
    h = int(hashlib.md5(seed.encode()).hexdigest(), 16)
    return options[h % len(options)]


# --------------------------------------------------------------- rule catalog

CATALOG: dict[str, dict] = {
    "CG-S101": {
        "what": "The code calls `{fn}()`, which executes an arbitrary string as live Python code.",
        "why": "Any value that flows into `{fn}()` — user input, config, API data — is executed with the full privileges of the program. This is one of the most exploited patterns in Python applications (RCE, Remote Code Execution).",
        "fix_code": "# Instead of: {snippet_clean}\n# Parse structured data safely:\nimport ast\nvalue = ast.literal_eval(user_input)   # only literals, never executes code",
        "refs": ["CWE-95: Eval Injection", "OWASP A03:2021 Injection"],
        "fix_summary": "Replace `{fn}()` with a safe parser (`ast.literal_eval`, `json.loads`) or an explicit mapping of allowed commands.",
    },
    "CG-S102": {
        "what": "`pickle.load()` deserializes raw byte data into live Python objects.",
        "why": "Pickle payloads can execute arbitrary code during deserialization. Loading a pickle from an untrusted source is equivalent to running malware with your program's permissions.",
        "fix_code": "# Instead of: pickle.loads(data)\nimport json\nvalue = json.loads(data)   # JSON is data, not code",
        "refs": ["CWE-502: Deserialization of Untrusted Data"],
        "fix_summary": "Use a data-only format such as JSON, or `hmac`-sign pickles and only unpickle data you produced yourself.",
    },
    "CG-S103": {
        "what": "A shell command is built and executed with a string interface.",
        "why": "When the command string incorporates external values, an attacker can inject extra shell commands (`; rm -rf /`, backticks, `$(...)`). `shell=True` additionally exposes the full shell grammar to the attacker.",
        "fix_code": "# Instead of: subprocess.run(cmd, shell=True)\nimport subprocess\nsubprocess.run([\"ls\", \"-l\", user_path], check=True)   # argv list, no shell",
        "refs": ["CWE-78: OS Command Injection", "OWASP A03:2021 Injection"],
        "fix_summary": "Pass the command as an argument list (`subprocess.run([...])`) with `shell=False`, and never interpolate external input into the command.",
    },
    "CG-S104": {
        "what": "A SQL statement is assembled with string interpolation before being executed.",
        "why": "F-strings, `%` formatting and concatenation paste values directly into SQL text. A crafted input like `' OR '1'='1` alters query semantics — this is a textbook SQL injection vector that can leak, modify or destroy the database.",
        "fix_code": "# Instead of: cursor.execute(f\"SELECT * FROM users WHERE name = '{name}'\")\ncursor.execute(\"SELECT * FROM users WHERE name = %s\", (name,))   # parameterized",
        "refs": ["CWE-89: SQL Injection", "OWASP A03:2021 Injection"],
        "fix_summary": "Use parameterized queries / prepared statements and pass values as query parameters, never as string fragments.",
    },
    "CG-S105": {
        "what": "`yaml.load()` is called without `SafeLoader`.",
        "why": "The default YAML loader can instantiate arbitrary Python objects, so a malicious YAML file can execute code the moment it is parsed.",
        "fix_code": "# Instead of: yaml.load(text)\nimport yaml\ndata = yaml.safe_load(text)   # or yaml.load(text, Loader=yaml.SafeLoader)",
        "refs": ["CWE-502: Deserialization of Untrusted Data"],
        "fix_summary": "Switch to `yaml.safe_load()` (or pass `Loader=yaml.SafeLoader`).",
    },
    "CG-S106": {
        "what": "A deprecated/weak hash function is used.",
        "why": "MD5 and SHA-1 are broken for collision resistance; for passwords they are trivially brute-forceable on modern GPUs. Stored credentials hashed with them are effectively unprotected.",
        "fix_code": "# Instead of: hashlib.md5(password.encode())\nimport hashlib\nh = hashlib.pbkdf2_hmac(\"sha256\", password.encode(), salt, 200_000)",
        "refs": ["CWE-327: Use of a Broken Crypto Algorithm"],
        "fix_summary": "Use SHA-256+ for integrity checks, and a memory-hard KDF (PBKDF2, bcrypt, scrypt, argon2) with salt for passwords.",
    },
    "CG-S107": {
        "what": "TLS certificate verification is explicitly disabled with `verify=False`.",
        "why": "This makes HTTPS connections trust any certificate, opening the door to man-in-the-middle attacks: an attacker between client and server can read and modify all 'encrypted' traffic.",
        "fix_code": "# Instead of: requests.get(url, verify=False)\nimport requests\nrequests.get(url, verify=True, timeout=10)   # or configure a custom CA bundle",
        "refs": ["CWE-295: Improper Certificate Validation"],
        "fix_summary": "Remove `verify=False`; for self-signed certs in dev, point `verify=` at a proper CA bundle instead.",
    },
    "CG-S108": {
        "what": "A credential-like literal (password / key / token) is hardcoded in source.",
        "why": "Secrets in code end up in version control, build artifacts and logs where they are nearly impossible to rotate. Anyone with read access to the repo effectively owns the credential.",
        "fix_code": "# Instead of: api_key = \"sk-live-9f3c2a...\"\nimport os\napi_key = os.environ[\"API_KEY\"]   # or a secrets manager (Vault, AWS SM)",
        "refs": ["CWE-798: Use of Hard-coded Credentials", "OWASP A07:2021"],
        "fix_summary": "Move the secret to an environment variable or a secrets manager and rotate the exposed value.",
    },
    "CG-B201": {
        "what": "An exception handler catches the error but silently discards it.",
        "why": "Swallowed exceptions hide real failures: the program continues in an inconsistent state, and production incidents become undebuggable because the evidence (traceback) is thrown away.",
        "fix_code": "# Instead of: except:  pass\nimport logging\ntry:\n    process(row)\nexcept ValueError as e:\n    logging.exception(\"failed to process row: %s\", row)   # visible + specific\n    raise",
        "refs": ["CWE-396: Catch NullPointerException"],
        "fix_summary": "Catch the narrowest exception type you can handle, log it, and re-raise unless there is a documented recovery path.",
    },
    "CG-B202": {
        "what": "A parameter default value is a mutable object (`[]` or `{}`).",
        "why": "Default arguments are evaluated once at function definition. Every call that mutates the default shares the *same* object, so state leaks between calls — a classic Python bug that produces ghost data appearing 'out of nowhere'.",
        "fix_code": "# Instead of: def add_item(item, items=[])\ndef add_item(item, items=None):\n    if items is None:\n        items = []      # fresh list per call\n    items.append(item)\n    return items",
        "refs": ["Python docs: Default Parameter Values"],
        "fix_summary": "Use `None` as the default and create the container inside the function body.",
    },
    "CG-Q301": {
        "what": "`None` is compared with `==` / `!=`.",
        "why": "`is` checks identity (what you want for the `None` singleton); `==` invokes `__eq__`, which custom classes can override to return misleading results.",
        "fix_code": "# Instead of: if result == None:\nif result is None:\n    ...",
        "refs": ["PEP 8: Programming Recommendations"],
        "fix_summary": "Use `x is None` / `x is not None`.",
    },
    "CG-B203": {
        "what": "A `while True:` loop has no `break`, `return` or `raise` on any path.",
        "why": "The loop can never terminate on its own. If the loop body has a bug, the process hangs at 100% CPU and must be killed externally.",
        "fix_code": "# Add an exit condition:\nwhile True:\n    chunk = read()\n    if not chunk:\n        break          # terminate when input is exhausted\n    handle(chunk)",
        "refs": ["CWE-835: Loop with Unreachable Exit Condition"],
        "fix_summary": "Add an explicit exit condition (`break`/`return`) or bound the loop with a condition.",
    },
    "CG-B204": {
        "what": "`open()` is called outside a `with` block.",
        "why": "If an exception fires before `close()` runs, the file descriptor leaks. Enough leaked descriptors and the process hits the OS limit and crashes with 'Too many open files'.",
        "fix_code": "# Instead of: f = open(path); data = f.read(); f.close()\nwith open(path) as f:      # closed deterministically, even on error\n    data = f.read()",
        "refs": ["CWE-404: Improper Resource Shutdown"],
        "fix_summary": "Wrap the file in a `with` statement so it closes even when exceptions occur.",
    },
    "CG-B205": {
        "what": "An HTTP request is sent without a `timeout`.",
        "why": "`requests` waits forever by default. One slow or dead upstream service will pile up hung threads/workers and can take the whole service down (cascading failure).",
        "fix_code": "# Instead of: requests.get(url)\nimport requests\nresp = requests.get(url, timeout=(3.05, 10))   # connect, read timeouts",
        "refs": ["CWE-1088: Sensitive Information in Resource Not Removed"],
        "fix_summary": "Always set an explicit `timeout=(connect, read)` on outbound calls and handle `requests.Timeout`.",
    },
    "CG-Q302": {
        "what": "This function is unusually long.",
        "why": "Long functions concentrate complexity, hide side effects and are statistically among the most defect-dense constructs in codebases (defect density correlates with function length).",
        "fix_code": "# Extract cohesive steps into helpers:\ndef process_order(order):\n    validate(order)\n    charge(order)\n    notify(order)",
        "refs": ["CWE-1073: Non-Independent Code Paths"],
        "fix_summary": "Extract logical steps into small named helpers; target < ~30 lines per function.",
    },
    "CG-Q303": {
        "what": "This function takes many parameters.",
        "why": "High parameter counts make call sites error-prone (transposed arguments type-check but compute garbage) and signal the function has too many responsibilities.",
        "fix_code": "# Group related params into a dataclass:\nfrom dataclasses import dataclass\n@dataclass\nclass Query:\n    text: str\n    page: int = 1\n    limit: int = 20",
        "refs": ["CWE-1073"],
        "fix_summary": "Group related parameters into a dataclass or config object.",
    },

    # ---------------- JavaScript ----------------
    "JS-S101": {
        "what": "`eval()` executes an arbitrary string as live JavaScript.",
        "why": "Any dynamic value reaching eval() runs with full page/Node privileges — the classic XSS/RCE primitive. Almost every real-world use has a safe replacement.",
        "fix_code": "// Instead of: eval(expr)\nconst fn = new Function('x', 'return ' + expr) // still unsafe!\n// Safe: parse JSON, or map allowed expressions explicitly\nconst value = JSON.parse(jsonText);",
        "refs": ["CWE-95: Eval Injection"],
        "fix_summary": "Replace eval() with JSON.parse, lookups in a whitelist, or an expression parser.",
    },
    "JS-S102": {
        "what": "`new Function(...)` compiles a string into executable code.",
        "why": "It is functionally eval(): injected strings become running code with full privileges.",
        "fix_code": "// Instead of: const f = new Function('a', 'return a + ' + userInput)\nconst adders = { up: a => a + 1, down: a => a - 1 };\nconst f = adders[mode];   // explicit, injectable-free",
        "refs": ["CWE-95"],
        "fix_summary": "Replace dynamic Function construction with an explicit map of allowed functions.",
    },
    "JS-S103": {
        "what": "A child_process function executes shell commands.",
        "why": "If any part of the command comes from user input, an attacker can chain additional shell commands (`;`, `&&`, backticks) — remote command execution on your server.",
        "fix_code": "// Instead of: exec(`convert ${file} out.png`)\nconst { execFile } = require('child_process');\nexecFile('convert', [file, 'out.png'], cb);   // argv array, no shell",
        "refs": ["CWE-78: OS Command Injection"],
        "fix_summary": "Use execFile/spawn with an argument array (no shell interpolation).",
    },
    "JS-S104": {
        "what": "setTimeout/setInterval receives a string argument.",
        "why": "String arguments are evaluated as code — an implicit eval() that resurrects every injection risk.",
        "fix_code": "// Instead of: setTimeout('refresh()', 1000)\nsetTimeout(refresh, 1000);   // pass the function itself",
        "refs": ["CWE-95"],
        "fix_summary": "Pass a function reference instead of a string of code.",
    },
    "JS-S105": {
        "what": "innerHTML is assigned dynamically-built content.",
        "why": "HTML injected this way executes embedded <script>/onerror payloads — stored and reflected XSS both originate here.",
        "fix_code": "// Instead of: el.innerHTML = `<b>${user}</b>`\nel.textContent = user;                 // plain text, always safe\n// or sanitize when HTML is truly needed:\nimport DOMPurify from 'dompurify';\nel.innerHTML = DOMPurify.sanitize(html);",
        "refs": ["CWE-79: Cross-site Scripting"],
        "fix_summary": "Use textContent for text; sanitize HTML with DOMPurify when markup is required.",
    },
    "JS-S106": {
        "what": "A `javascript:` URL is assigned to href.",
        "why": "javascript: URLs execute arbitrary script when clicked — a direct XSS vector attackers love in phishing links.",
        "fix_code": "// Instead of: a.href = 'javascript:run(' + id + ')'\na.addEventListener('click', () => run(id));",
        "refs": ["CWE-79"],
        "fix_summary": "Bind click handlers with addEventListener instead of javascript: URLs.",
    },
    "JS-Q201": {
        "what": "Loose equality (`==` / `!=`) is used.",
        "why": "JS type coercion makes `'' == 0`, `'0' == false`, `null == undefined` all true — source of countless subtle bugs and authentication bypasses (e.g. `'1e2' == 100`).",
        "fix_code": "// Instead of: if (userInput == expectedId)\nif (userInput === expectedId) { /* strict */ }",
        "refs": ["CWE-927"],
        "fix_summary": "Prefer strict equality === / !== everywhere; use == only for `x == null` null-or-undefined checks.",
    },
    "JS-S107": {
        "what": "A credential-like literal (API key / secret / token) is hardcoded in source.",
        "why": "Frontend bundles ship to every user's browser; Node repos end up in git history. Either way the credential is effectively public once committed.",
        "fix_code": "// Instead of: const API_KEY = \"sk_live_9f3c2a...\";\nconst API_KEY = process.env.API_KEY;   // server-side only",
        "refs": ["CWE-798: Hard-coded Credentials"],
        "fix_summary": "Load secrets from environment variables; never commit them.",
    },
    "JS-S108": {
        "what": "The code contacts an unencrypted http:// endpoint.",
        "why": "Plain-HTTP traffic is readable and modifiable by anyone on the network (MITM) — session tokens and API keys leak in cleartext.",
        "fix_code": "// Instead of: fetch('http://api.example.com/v1/data')\nfetch('https://api.example.com/v1/data');",
        "refs": ["CWE-319: Cleartext Transmission"],
        "fix_summary": "Use https:// endpoints and enforce it with CSP/upgrade-insecure-requests.",
    },

    # ---------------- C ----------------
    "C-S101": {
        "what": "`gets()` reads unbounded input into a fixed buffer.",
        "why": "There is no way to use gets() safely: any input longer than the buffer overwrites adjacent memory (stack smashing → code execution). It was removed from the C standard for this reason.",
        "fix_code": "/* Instead of: gets(buf); */\nchar buf[256];\nif (!fgets(buf, sizeof(buf), stdin)) { /* handle EOF */ }",
        "refs": ["CWE-242: Use of Inherently Dangerous Function"],
        "fix_summary": "Replace gets() with fgets(buf, sizeof(buf), stdin).",
    },
    "C-S102": {
        "what": "`strcpy()` copies a string without length limits.",
        "why": "If the source is longer than the destination, adjacent stack or heap memory is overwritten — the mechanism behind buffer-overflow exploits.",
        "fix_code": "/* Instead of: strcpy(dst, src); */\nstrncpy(dst, src, sizeof(dst) - 1);\ndst[sizeof(dst) - 1] = '\\0';",
        "refs": ["CWE-120: Buffer Copy without Checking Size"],
        "fix_summary": "Use strncpy/bestride with explicit bounds, or strlcpy/strlcat where available.",
    },
    "C-S103": {
        "what": "`strcat()` appends without bounds checking.",
        "why": "Each append can overflow the destination buffer; repeated concatenation makes the overflow nearly certain with untrusted input.",
        "fix_code": "/* Instead of: strcat(dst, src); */\nsize_t used = strlen(dst);\nif (sizeof(dst) - used > strlen(src))\n    strcpy(dst + used, src);   /* bounded */",
        "refs": ["CWE-120"],
        "fix_summary": "Track the used length and bound every append (or use strlcat).",
    },
    "C-S104": {
        "what": "`sprintf()` writes a formatted string into a fixed buffer with no size limit.",
        "why": "The output length is unbounded; format expansions or long inputs overflow the buffer — the classic stack-smashing vector.",
        "fix_code": "/* Instead of: sprintf(buf, \"%s=%d\", name, val); */\nsnprintf(buf, sizeof(buf), \"%s=%d\", name, val);",
        "refs": ["CWE-134: Format String / unbounded copy"],
        "fix_summary": "Always prefer snprintf() with the destination size.",
    },
    "C-S105": {
        "what": "`vsprintf()` writes variable arguments into a fixed buffer.",
        "why": "Same unbounded-write risk as sprintf(), plus variadic input you don't control.",
        "fix_code": "/* Instead of: vsprintf(buf, fmt, ap); */\nvsnprintf(buf, sizeof(buf), fmt, ap);",
        "refs": ["CWE-134"],
        "fix_summary": "Use vsnprintf() with the destination size.",
    },
    "C-S106": {
        "what": "`system()` runs a shell command built as a string.",
        "why": "Any external value inside the string lets an attacker chain commands — and the process environment (IFS, PATH) is attacker-influenceable in some contexts.",
        "fix_code": "/* Instead of: system(cmd); */\nexecl(\"/usr/bin/convert\", \"convert\", file, \"out.png\", (char *)NULL);  /* no shell */",
        "refs": ["CWE-78: OS Command Injection"],
        "fix_summary": "Use the exec* family with explicit argument lists instead of a shell.",
    },
    "C-S107": {
        "what": "`popen()` runs a shell command and pipes its output.",
        "why": "popen() always invokes a shell, so interpolated input is shell-injectable.",
        "fix_code": "/* Consider pipes + exec directly, or hard-code the command */\nFILE *f = popen(\"ls -1 /var/data\", \"r\");   /* fixed string, no interpolation */",
        "refs": ["CWE-78"],
        "fix_summary": "Never pass interpolated data to popen(); use fixed command strings or exec with pipes.",
    },
    "C-S108": {
        "what": "`scanf(\"%s\", ...)` reads unbounded input.",
        "why": "%s has no width limit — input longer than the buffer overflows it, exactly like gets().",
        "fix_code": "/* Instead of: scanf(\"%s\", name); */\nscanf(\"%255s\", name);   /* max 255 chars + NUL into char name[256] */",
        "refs": ["CWE-120"],
        "fix_summary": "Always specify a field width: %255s for a 256-byte buffer.",
    },
    "C-S109": {
        "what": "`rand()` is used in a security-sensitive context.",
        "why": "rand() outputs are predictable (small state, no CSPRNG). Tokens, session ids or salts from rand() are guessable in seconds.",
        "fix_code": "/* Instead of: int token = rand(); */\n#include <sys/random.h>\nunsigned int token;\ngetrandom(&token, sizeof(token), 0);   /* CSPRNG */",
        "refs": ["CWE-338: Weak PRNG"],
        "fix_summary": "Use getrandom()/arc4random_buf()/RAND_bytes for anything security-relevant.",
    },
    "C-B201": {
        "what": "This function allocates heap memory but has fewer frees than allocations on its paths.",
        "why": "Each unmatched allocation leaks memory. Long-running services exhaust the heap and crash — the classic memory leak the project abstract targets.",
        "fix_code": "/* Ensure every malloc has a matching free on ALL paths: */\nchar *p = malloc(n);\nif (!p) return -1;\nint rc = process(p);\nfree(p);\nreturn rc;",
        "refs": ["CWE-401: Memory Leak"],
        "fix_summary": "Free every allocation on all paths (including error branches), or use a cleanup-goto pattern.",
    },
    "C-B202": {
        "what": "A fixed-size stack buffer is used together with an unbounded copy operation.",
        "why": "Stack buffers plus strcpy/sprintf/gets/scanf(%s) is the textbook stack-smashing combination: overwriting the return pointer gives attackers code execution.",
        "fix_code": "/* Use bounded ops with the buffer size: */\nchar buf[64];\nsnprintf(buf, sizeof(buf), \"%s\", src);",
        "refs": ["CWE-121: Stack-based Buffer Overflow"],
        "fix_summary": "Pair every fixed buffer with size-bounded operations (snprintf, strncpy, fgets).",
    },
    "CG-C105": {
        "what": "`{snippet_clean}` converts `input()` straight into a number with no error handling.",
        "why": "`input()` always returns a string. Any non-numeric line (empty input, letters, extra whitespace-only text) makes `int()`/`float()` raise `ValueError`, crashing the program instead of asking the user again.",
        "fix_code": "try:\n    value = float(input(\"Enter a number: \"))\nexcept ValueError:\n    print(\"Please enter a valid number.\")\n    value = None",
        "refs": ["CWE-20: Improper Input Validation"],
        "fix_summary": "Wrap the conversion in try/except ValueError and re-prompt or fail gracefully instead of crashing.",
    },
    "CG-C106": {
        "what": "`{snippet_clean}` calls a `math` domain function on a value that is not known to be in its valid domain.",
        "why": "`math.sqrt()` raises `ValueError` for negative input and `math.log()` raises `ValueError` for zero or negative input - both are common when the argument comes from user input or an earlier calculation.",
        "fix_code": "if x >= 0:\n    result = math.sqrt(x)\nelse:\n    raise ValueError(\"sqrt() needs a non-negative number\")",
        "refs": ["CWE-20: Improper Input Validation"],
        "fix_summary": "Check the argument's sign before calling math.sqrt()/math.log(), or catch ValueError around the call.",
    },
    "CG-C110": {
        "what": "`{name}` is referenced here but is never assigned, imported, or passed as a parameter anywhere this function or module can see it.",
        "why": "This is not a \"might fail\" risk - running this line raises `NameError: name '{name}' is not defined` the first time this code path executes, every time.",
        "fix_code": "# Look for a name already in scope that was probably meant here\n# (a parameter, an earlier assignment, an import) - a typo'd\n# singular/plural or near-identical spelling is the most common cause.",
        "refs": ["CWE-457: Use of Uninitialized Variable"],
        "fix_summary": (
            "Define '{name}' before this line, or fix the typo against a name already in scope. "
            "CodeGuardian auto-fixes this only when exactly one safe candidate exists nearby - a "
            "near-identical spelling, or a singular/plural variant (e.g. row/rows) within edit "
            "distance 1-2 of '{name}', with no other equally-close name to confuse it with. When no "
            "single candidate is that confident, it leaves this for manual review rather than "
            "guessing which name you actually meant."
        ),
    },
    "CG-Q304": {
        "what": "This import is never referenced anywhere else in the file.",
        "why": "Unused imports add noise, slow down readers trying to understand real dependencies, and can mask a typo (importing the wrong name and never noticing).",
        "fix_code": "# Remove the unused import line entirely.",
        "refs": [],
        "fix_summary": "Delete the unused import.",
    },
    "CG-Q305": {
        "what": "This variable is assigned a value that is never read afterward.",
        "why": "A variable that is written but never read is either dead code left over from a refactor, or a sign the intended use (a later read, a return, a print) was accidentally dropped.",
        "fix_code": "# Either remove the assignment, or use the value:\n_ = compute()   # prefix with _ if the value is intentionally discarded",
        "refs": [],
        "fix_summary": "Remove the dead assignment, or use the value if it was meant to be read.",
    },
}

GENERIC = {
    "what": "CodeGuardian AI flagged this construct as risky based on AST structure and learned bug patterns.",
    "why": "This pattern historically correlates with defects in similar code.",
    "fix_code": "# Review this code manually.",
    "refs": [],
    "fix_summary": "Review and simplify the construct.",
}


def explain_finding(finding: Finding, code: str = "") -> dict:
    """Produce the LLM-style explanation payload for one finding."""
    entry = CATALOG.get(finding.rule_id, GENERIC)
    import re as _re
    _m = _re.search(r"([A-Za-z_][\w.]*)\s*\(", finding.snippet or "")
    fn = _m.group(1).split(".")[-1] if _m else "this call"
    snippet_clean = finding.snippet.strip().splitlines()[0] if finding.snippet.strip() else ""
    _name_m = _re.search(r"Undefined variable '(\w+)'", finding.title or "")
    undef_name = _name_m.group(1) if _name_m else "this name"

    def _fill(text: str) -> str:
        if "{fn}" in text or "{snippet_clean}" in text or "{name}" in text:
            return text.format(fn=fn, snippet_clean=snippet_clean, name=undef_name)
        return text

    what = _fill(entry["what"])

    lead = _pick(
        [
            "This is a high-signal issue.",
            "Here is what CodeGuardian found.",
            "This deserves immediate attention.",
        ],
        finding.rule_id + str(finding.line),
    )
    why = _fill(entry["why"])
    explanation = f"{lead} {what} {why}"
    if finding.confidence < 0.9:
        explanation += " (Confidence is below 0.9 — verify before acting.)"

    return {
        "explanation": explanation,
        "why": why,
        "fix_summary": _fill(entry["fix_summary"]),
        "fix_code": _fill(entry["fix_code"]),
        "references": entry["refs"],
    }


def overall_summary(report: dict) -> list[str]:
    """4-question review: WHAT IS WRONG / WHY IT MATTERS / WHERE / WHAT TO DO.
    Short, actionable, no repeated stats."""
    c = report["summary"]["counts"]
    total = c["total"]
    m = report.get("metrics", {})
    fs = report["findings"]
    hot = report.get("hotspots") or []

    if total == 0:
        return [
            f"WHAT — No security or correctness issues were detected by the enabled rules across "
            f"{m.get('code_lines', 0)} lines. Predicted defect probability: {report['summary']['bug_probability']:.0%}.",
            f"STRENGTHS — complexity is moderate (max {m.get('max_complexity', '?')}), no injection-shaped "
            f"constructs matched, control flow is simple."
            if (m.get("max_complexity", 0) or 0) <= 8 else
            "NOW WHAT — Structure is non-trivial; review the hotspots below.",
            "NEXT STEP — This does not prove the absence of bugs. Add tests for edge cases "
            "(empty inputs, boundary values, failure paths) and re-run after every change.",
        ]

    parts = [f"{c[k]} {k}" for k in ("critical", "high", "medium", "low") if c.get(k)]
    top = fs[0]
    where = top.get("where") or f"line {top['line']}"
    paras = [
        f"WHAT IS WRONG — {total} finding(s): {', '.join(parts)}. The highest-risk problem is "
        f"{top['title']} in {where} ({top.get('cwe') or top['rule_id']}).",
        f"WHY IT MATTERS — {top.get('why') or top['explanation'].split('. ', 1)[0]}",
    ]
    if len(fs) > 1:
        paras.append("ALSO — " + "; ".join(
            f"{f['title']} ({f.get('where') or f'line ' + str(f['line'])})" for f in fs[1:3]) + ".")
    if hot:
        h = hot[0]
        paras.append(f"HIGHEST-RISK FUNCTION — `{h['name']}` at line {h['line']}: predicted defect "
                     f"probability {h['probability']:.0%} (complexity {h['complexity']}, {h['lines']} lines). "
                     "This is a structural signal, not proof of a bug.")
    actions = [f"{i+1}. " + ("Replace unsafe construction in " + (f.get("where") or f"line {f['line']}") + " — " + f["fix_summary"])
               for i, f in enumerate(fs[:3])]
    paras.append("WHAT TO DO — " + " ".join(actions) + " Apply each fix via ⚡ Generate Fix (verified), then re-analyze to confirm the score improvement.")
    return paras


def _short_verb(f):
    return f["title"].replace("Possible ", "").replace("Use of dangerous function ", "use of ").rstrip(".")
