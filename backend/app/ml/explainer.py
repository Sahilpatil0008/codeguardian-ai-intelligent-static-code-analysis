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
        "what": "This code takes a piece of text and runs it directly as a Python program — whatever that text says to do, Python does, even if the text came from outside the program (user input, a file, a network request).",
        "why": "If an attacker can influence any part of that text, they can make your program do anything they want — read files, delete data, or take over the whole server. This is one of the most common ways real applications get hacked.",
        "fix_code": "# Instead of: {snippet_clean}\n# Parse structured data safely:\nimport ast\nvalue = ast.literal_eval(user_input)   # only literals, never executes code",
        "refs": ["CWE-95: Eval Injection", "OWASP A03:2021 Injection"],
        "fix_summary": "Replace `{fn}()` with a safe parser (`ast.literal_eval`, `json.loads`) or an explicit mapping of allowed commands.",
    },
    "CG-S102": {
        "what": "This code loads saved data with `pickle`, which can rebuild entire running Python objects from it — not just plain values, but objects that can run code the moment they're loaded.",
        "why": "If that saved data came from outside your program (a file, a network request, something a user uploaded), an attacker can craft a file that runs their own code the instant it loads — the same risk as running a program you don't trust.",
        "fix_code": "# Instead of: pickle.loads(data)\nimport json\nvalue = json.loads(data)   # JSON is data, not code",
        "refs": ["CWE-502: Deserialization of Untrusted Data"],
        "fix_summary": "Use a data-only format such as JSON, or `hmac`-sign pickles and only unpickle data you produced yourself.",
    },
    "CG-S103": {
        "what": "This code builds a command for the operating system by gluing pieces of text together, then runs it through a shell.",
        "why": "If any of those pieces come from outside input, an attacker can sneak in extra commands (like deleting files or stealing data) — the shell runs whatever text it's given, not just what you intended.",
        "fix_code": "# Instead of: subprocess.run(cmd, shell=True)\nimport subprocess\nsubprocess.run([\"ls\", \"-l\", user_path], check=True)   # argv list, no shell",
        "refs": ["CWE-78: OS Command Injection", "OWASP A03:2021 Injection"],
        "fix_summary": "Pass the command as an argument list (`subprocess.run([...])`) with `shell=False`, and never interpolate external input into the command.",
    },
    "CG-S104": {
        "what": "This code builds a database query by pasting values straight into the query text, instead of handing them over separately.",
        "why": "A user can type something like `' OR '1'='1` into a form, which changes what the query actually does — this can let them see other people's data, bypass a login check, or even wipe the database. This bug class is called SQL injection, and it's one of the oldest and most common ways applications get broken into.",
        "fix_code": "# Instead of: cursor.execute(f\"SELECT * FROM users WHERE name = '{name}'\")\ncursor.execute(\"SELECT * FROM users WHERE name = %s\", (name,))   # parameterized",
        "refs": ["CWE-89: SQL Injection", "OWASP A03:2021 Injection"],
        "fix_summary": "Use parameterized queries / prepared statements and pass values as query parameters, never as string fragments.",
    },
    "CG-S105": {
        "what": "This code reads a YAML file (a text format for structured data, similar to JSON) using a loader that can also rebuild live Python objects, not just plain values.",
        "why": "A YAML file written by someone else could be crafted to run code the moment it's read — just opening the file could be enough to compromise your program.",
        "fix_code": "# Instead of: yaml.load(text)\nimport yaml\ndata = yaml.safe_load(text)   # or yaml.load(text, Loader=yaml.SafeLoader)",
        "refs": ["CWE-502: Deserialization of Untrusted Data"],
        "fix_summary": "Switch to `yaml.safe_load()` (or pass `Loader=yaml.SafeLoader`).",
    },
    "CG-S106": {
        "what": "This code scrambles data (often a password) using a hashing method that is now considered broken.",
        "why": "Attackers have fast, well-known techniques to reverse or guess values hashed this way — passwords hashed with it can often be cracked in seconds to minutes on ordinary hardware. Anything protected only by this hash is effectively not protected.",
        "fix_code": "# Instead of: hashlib.md5(password.encode())\nimport hashlib\nh = hashlib.pbkdf2_hmac(\"sha256\", password.encode(), salt, 200_000)",
        "refs": ["CWE-327: Use of a Broken Crypto Algorithm"],
        "fix_summary": "Use SHA-256+ for integrity checks, and a memory-hard KDF (PBKDF2, bcrypt, scrypt, argon2) with salt for passwords.",
    },
    "CG-S107": {
        "what": "This code talks to a website over a secure (HTTPS) connection but explicitly turns off the check that confirms the other side really is who it claims to be.",
        "why": "Without that check, anyone positioned between your program and the server (same WiFi, a compromised router) can intercept the \"secure\" traffic, read it, and even change it, while your program has no way to notice. This is called a man-in-the-middle attack.",
        "fix_code": "# Instead of: requests.get(url, verify=False)\nimport requests\nrequests.get(url, verify=True, timeout=10)   # or configure a custom CA bundle",
        "refs": ["CWE-295: Improper Certificate Validation"],
        "fix_summary": "Remove `verify=False`; for self-signed certs in dev, point `verify=` at a proper CA bundle instead.",
    },
    "CG-S108": {
        "what": "A password, API key, or other secret value is typed directly into the source code instead of being kept separately.",
        "why": "Anything written into the code ends up saved in version control (like Git), in backups, and in build logs — and it stays there even after you \"remove\" it later, since old history is still readable. Anyone who can read the code can read the secret.",
        "fix_code": "# Instead of: api_key = \"sk-live-9f3c2a...\"\nimport os\napi_key = os.environ[\"API_KEY\"]   # or a secrets manager (Vault, AWS SM)",
        "refs": ["CWE-798: Use of Hard-coded Credentials", "OWASP A07:2021"],
        "fix_summary": "Move the secret to an environment variable or a secrets manager and rotate the exposed value.",
    },
    "CG-B201": {
        "what": "This code catches an error but then does nothing with it — the error just disappears.",
        "why": "When something actually goes wrong, you won't know. The program keeps running in a broken state, and by the time anyone notices the symptoms, the real cause (the original error message) has already been thrown away — making the bug much harder to track down later.",
        "fix_code": "# Instead of: except:  pass\nimport logging\ntry:\n    process(row)\nexcept ValueError as e:\n    logging.exception(\"failed to process row: %s\", row)   # visible + specific\n    raise",
        "refs": ["CWE-396: Catch NullPointerException"],
        "fix_summary": "Catch the narrowest exception type you can handle, log it, and re-raise unless there is a documented recovery path.",
    },
    "CG-B202": {
        "what": "This function uses a list or dictionary (`[]` or `{}`) as the default value for one of its parameters.",
        "why": "Python only creates that default value ONCE, the first time the function is defined — not freshly on every call. So every call that doesn't pass its own value ends up sharing and modifying the exact same list/dictionary, and old data can mysteriously \"leak\" into calls that never put it there. This is one of the most well-known surprises in Python.",
        "fix_code": "# Instead of: def add_item(item, items=[])\ndef add_item(item, items=None):\n    if items is None:\n        items = []      # fresh list per call\n    items.append(item)\n    return items",
        "refs": ["Python docs: Default Parameter Values"],
        "fix_summary": "Use `None` as the default and create the container inside the function body.",
    },
    "CG-Q301": {
        "what": "This code checks for `None` using `==` instead of `is`.",
        "why": "`is` checks \"is this literally the same object\" — which is what you want for `None`, since there's only ever one. `==` instead asks the object to compare itself, and a custom class can override that comparison to return a misleading answer for what should be a simple check.",
        "fix_code": "# Instead of: if result == None:\nif result is None:\n    ...",
        "refs": ["PEP 8: Programming Recommendations"],
        "fix_summary": "Use `x is None` / `x is not None`.",
    },
    "CG-B203": {
        "what": "This loop says \"repeat forever\" (`while True`) but there is no `break`, `return`, or error anywhere that would ever stop it.",
        "why": "If anything inside the loop doesn't behave exactly as expected, the program never moves past this point — it just keeps running and using up CPU until someone forcibly kills the process.",
        "fix_code": "# Add an exit condition:\nwhile True:\n    chunk = read()\n    if not chunk:\n        break          # terminate when input is exhausted\n    handle(chunk)",
        "refs": ["CWE-835: Loop with Unreachable Exit Condition"],
        "fix_summary": "Add an explicit exit condition (`break`/`return`) or bound the loop with a condition.",
    },
    "CG-B204": {
        "what": "A file is opened but not inside a `with` block, so Python has no automatic guarantee it will ever be closed.",
        "why": "If an error happens anywhere between opening the file and closing it, the `close()` call gets skipped and the file stays open. Do this enough times and the program runs out of available file handles and crashes with an error like \"too many open files\".",
        "fix_code": "# Instead of: f = open(path); data = f.read(); f.close()\nwith open(path) as f:      # closed deterministically, even on error\n    data = f.read()",
        "refs": ["CWE-404: Improper Resource Shutdown"],
        "fix_summary": "Wrap the file in a `with` statement so it closes even when exceptions occur.",
    },
    "CG-B205": {
        "what": "This code sends a web request without setting a `timeout`, so it will wait for a reply for as long as it takes — potentially forever.",
        "why": "If the other server is slow, unreachable, or has stopped responding, your program just hangs there waiting. Enough of these pile up at once and the whole application can grind to a halt.",
        "fix_code": "# Instead of: requests.get(url)\nimport requests\nresp = requests.get(url, timeout=(3.05, 10))   # connect, read timeouts",
        "refs": ["CWE-1088: Sensitive Information in Resource Not Removed"],
        "fix_summary": "Always set an explicit `timeout=(connect, read)` on outbound calls and handle `requests.Timeout`.",
    },
    "CG-Q302": {
        "what": "This function is unusually long.",
        "why": "Long functions pack many different responsibilities into one place, which makes them harder to read, harder to test, and — across real codebases — statistically more likely to contain a bug than a short, focused function.",
        "fix_code": "# Extract cohesive steps into helpers:\ndef process_order(order):\n    validate(order)\n    charge(order)\n    notify(order)",
        "refs": ["CWE-1073: Non-Independent Code Paths"],
        "fix_summary": "Extract logical steps into small named helpers; target < ~30 lines per function.",
    },
    "CG-Q303": {
        "what": "This function takes an unusually large number of parameters.",
        "why": "It's easy to pass arguments in the wrong order by mistake — the code will often still run, just silently computing the wrong answer instead of raising an obvious error. A long parameter list is also a sign the function is trying to do too many different things at once.",
        "fix_code": "# Group related params into a dataclass:\nfrom dataclasses import dataclass\n@dataclass\nclass Query:\n    text: str\n    page: int = 1\n    limit: int = 20",
        "refs": ["CWE-1073"],
        "fix_summary": "Group related parameters into a dataclass or config object.",
    },

    # ---------------- JavaScript ----------------
    "JS-S101": {
        "what": "This code runs a piece of text directly as JavaScript, using `eval()`.",
        "why": "If that text can be influenced by outside input (a URL, a form field, data from the network), an attacker can make it run whatever code they want, with the same access your page or server has.",
        "fix_code": "// Instead of: eval(expr)\nconst fn = new Function('x', 'return ' + expr) // still unsafe!\n// Safe: parse JSON, or map allowed expressions explicitly\nconst value = JSON.parse(jsonText);",
        "refs": ["CWE-95: Eval Injection"],
        "fix_summary": "Replace eval() with JSON.parse, lookups in a whitelist, or an expression parser.",
    },
    "JS-S102": {
        "what": "This code builds and runs JavaScript from a text string using `new Function(...)`.",
        "why": "This works exactly like `eval()` — any outside-influenced text that reaches it becomes code that actually runs, with full access to everything your page or server can do.",
        "fix_code": "// Instead of: const f = new Function('a', 'return a + ' + userInput)\nconst adders = { up: a => a + 1, down: a => a - 1 };\nconst f = adders[mode];   // explicit, injectable-free",
        "refs": ["CWE-95"],
        "fix_summary": "Replace dynamic Function construction with an explicit map of allowed functions.",
    },
    "JS-S103": {
        "what": "This code runs an operating-system command that was built from pieces of text.",
        "why": "If any part of that command comes from outside input, an attacker can tack on extra commands of their own — this is how attackers take over a server through something as simple as a web form.",
        "fix_code": "// Instead of: exec(`convert ${file} out.png`)\nconst { execFile } = require('child_process');\nexecFile('convert', [file, 'out.png'], cb);   // argv array, no shell",
        "refs": ["CWE-78: OS Command Injection"],
        "fix_summary": "Use execFile/spawn with an argument array (no shell interpolation).",
    },
    "JS-S104": {
        "what": "`setTimeout`/`setInterval` is given a string of code to run later, instead of an actual function.",
        "why": "A string handed to `setTimeout` this way gets run the same way `eval()` would — so any outside input that ends up in that string becomes code that actually executes.",
        "fix_code": "// Instead of: setTimeout('refresh()', 1000)\nsetTimeout(refresh, 1000);   // pass the function itself",
        "refs": ["CWE-95"],
        "fix_summary": "Pass a function reference instead of a string of code.",
    },
    "JS-S105": {
        "what": "This code inserts text into the page using `innerHTML`, which means any HTML inside that text — including `<script>` tags — actually runs.",
        "why": "If that text comes from a user (a comment, a username, a search box), an attacker can plant a hidden script that then runs in every other visitor's browser, stealing cookies or hijacking their session. This bug class is called cross-site scripting (XSS), and it's one of the most common web vulnerabilities.",
        "fix_code": "// Instead of: el.innerHTML = `<b>${user}</b>`\nel.textContent = user;                 // plain text, always safe\n// or sanitize when HTML is truly needed:\nimport DOMPurify from 'dompurify';\nel.innerHTML = DOMPurify.sanitize(html);",
        "refs": ["CWE-79: Cross-site Scripting"],
        "fix_summary": "Use textContent for text; sanitize HTML with DOMPurify when markup is required.",
    },
    "JS-S106": {
        "what": "A link's destination is set to a `javascript:` URL, which runs code when clicked instead of navigating to a page.",
        "why": "Anyone who can influence that URL (for example through a shared or copied link) can make the click run their own script instead of yours — a direct way to run malicious code in a victim's browser.",
        "fix_code": "// Instead of: a.href = 'javascript:run(' + id + ')'\na.addEventListener('click', () => run(id));",
        "refs": ["CWE-79"],
        "fix_summary": "Bind click handlers with addEventListener instead of javascript: URLs.",
    },
    "JS-Q201": {
        "what": "This code compares two values with `==`/`!=` instead of `===`/`!==`.",
        "why": "JavaScript's `==` tries to convert the two values to match each other before comparing, which produces surprising results like `'' == 0` and `null == undefined` both coming out true. This has caused real security bugs, not just confusing behavior — code that assumes `==` acts like a normal equals sign can be tricked.",
        "fix_code": "// Instead of: if (userInput == expectedId)\nif (userInput === expectedId) { /* strict */ }",
        "refs": ["CWE-927"],
        "fix_summary": "Prefer strict equality === / !== everywhere; use == only for `x == null` null-or-undefined checks.",
    },
    "JS-S107": {
        "what": "A password, API key, or other secret value is typed directly into the JavaScript source.",
        "why": "Frontend code is sent to every visitor's browser, so this secret is effectively public the moment the page loads — anyone can open their browser's developer tools and read it. In a Node.js project it also ends up permanently in the git history.",
        "fix_code": "// Instead of: const API_KEY = \"sk_live_9f3c2a...\";\nconst API_KEY = process.env.API_KEY;   // server-side only",
        "refs": ["CWE-798: Hard-coded Credentials"],
        "fix_summary": "Load secrets from environment variables; never commit them.",
    },
    "JS-S108": {
        "what": "This code connects to a web address that starts with `http://` instead of the secure `https://`.",
        "why": "Plain-HTTP traffic travels un-scrambled, so anyone on the same network can read or even alter it on the way — including login tokens and personal data.",
        "fix_code": "// Instead of: fetch('http://api.example.com/v1/data')\nfetch('https://api.example.com/v1/data');",
        "refs": ["CWE-319: Cleartext Transmission"],
        "fix_summary": "Use https:// endpoints and enforce it with CSP/upgrade-insecure-requests.",
    },

    # ---------------- C ----------------
    "C-S101": {
        "what": "`gets()` reads a line of text into a fixed-size buffer with no limit on how much it reads.",
        "why": "If the input is longer than the buffer, the extra characters overwrite whatever memory comes right after it — this can crash the program or let an attacker take full control of it. `gets()` is so dangerous it was removed from the C language standard entirely.",
        "fix_code": "/* Instead of: gets(buf); */\nchar buf[256];\nif (!fgets(buf, sizeof(buf), stdin)) { /* handle EOF */ }",
        "refs": ["CWE-242: Use of Inherently Dangerous Function"],
        "fix_summary": "Replace gets() with fgets(buf, sizeof(buf), stdin).",
    },
    "C-S102": {
        "what": "`strcpy()` copies a string into another buffer with no check on whether it actually fits.",
        "why": "If the string being copied is longer than the destination, it overwrites memory right next to it — the basic mechanism behind buffer-overflow attacks, one of the most common ways C programs get exploited.",
        "fix_code": "/* Instead of: strcpy(dst, src); */\nstrncpy(dst, src, sizeof(dst) - 1);\ndst[sizeof(dst) - 1] = '\\0';",
        "refs": ["CWE-120: Buffer Copy without Checking Size"],
        "fix_summary": "Use strncpy/bestride with explicit bounds, or strlcpy/strlcat where available.",
    },
    "C-S103": {
        "what": "`strcat()` appends one string onto another with no check on whether the result still fits.",
        "why": "Just like `strcpy()`, if there isn't enough room left, the extra data spills into memory it shouldn't touch — and because this often happens inside a loop of repeated appends, the overflow becomes almost guaranteed with real-world input.",
        "fix_code": "/* Instead of: strcat(dst, src); */\nsize_t used = strlen(dst);\nif (sizeof(dst) - used > strlen(src))\n    strcpy(dst + used, src);   /* bounded */",
        "refs": ["CWE-120"],
        "fix_summary": "Track the used length and bound every append (or use strlcat).",
    },
    "C-S104": {
        "what": "`sprintf()` writes formatted text into a fixed-size buffer with no limit on how long the result can be.",
        "why": "If the resulting text ends up longer than the buffer, it overwrites nearby memory — the same stack-smashing risk as `strcpy()`/`gets()`.",
        "fix_code": "/* Instead of: sprintf(buf, \"%s=%d\", name, val); */\nsnprintf(buf, sizeof(buf), \"%s=%d\", name, val);",
        "refs": ["CWE-134: Format String / unbounded copy"],
        "fix_summary": "Always prefer snprintf() with the destination size.",
    },
    "C-S105": {
        "what": "`vsprintf()` writes a variable list of arguments into a fixed-size buffer with no length limit.",
        "why": "Same unbounded-write risk as `sprintf()`, with the added complication that the arguments themselves aren't always under your direct control.",
        "fix_code": "/* Instead of: vsprintf(buf, fmt, ap); */\nvsnprintf(buf, sizeof(buf), fmt, ap);",
        "refs": ["CWE-134"],
        "fix_summary": "Use vsnprintf() with the destination size.",
    },
    "C-S106": {
        "what": "`system()` runs a command through the operating system's shell, built from a string.",
        "why": "If any part of that string comes from outside input, an attacker can tack on extra commands (separated by `;`, `&&`, or backticks) and run whatever they want on the machine.",
        "fix_code": "/* Instead of: system(cmd); */\nexecl(\"/usr/bin/convert\", \"convert\", file, \"out.png\", (char *)NULL);  /* no shell */",
        "refs": ["CWE-78: OS Command Injection"],
        "fix_summary": "Use the exec* family with explicit argument lists instead of a shell.",
    },
    "C-S107": {
        "what": "`popen()` runs a shell command and hands you back its output.",
        "why": "Just like `system()`, it always goes through a shell, so any outside input woven into the command string lets an attacker inject extra commands of their own.",
        "fix_code": "/* Consider pipes + exec directly, or hard-code the command */\nFILE *f = popen(\"ls -1 /var/data\", \"r\");   /* fixed string, no interpolation */",
        "refs": ["CWE-78"],
        "fix_summary": "Never pass interpolated data to popen(); use fixed command strings or exec with pipes.",
    },
    "C-S108": {
        "what": "`scanf(\"%s\", ...)` reads text input with no limit on how much it reads.",
        "why": "Input longer than the destination buffer simply overwrites whatever memory follows it — the exact same overflow risk as `gets()`.",
        "fix_code": "/* Instead of: scanf(\"%s\", name); */\nscanf(\"%255s\", name);   /* max 255 chars + NUL into char name[256] */",
        "refs": ["CWE-120"],
        "fix_summary": "Always specify a field width: %255s for a 256-byte buffer.",
    },
    "C-S109": {
        "what": "`rand()` is used somewhere that needs an unpredictable value, like a token, password, or session ID.",
        "why": "`rand()` isn't built to be unpredictable — its output sequence can be guessed or reproduced, so anything \"random\" generated from it can potentially be guessed by an attacker in a short time.",
        "fix_code": "/* Instead of: int token = rand(); */\n#include <sys/random.h>\nunsigned int token;\ngetrandom(&token, sizeof(token), 0);   /* CSPRNG */",
        "refs": ["CWE-338: Weak PRNG"],
        "fix_summary": "Use getrandom()/arc4random_buf()/RAND_bytes for anything security-relevant.",
    },
    "C-B201": {
        "what": "This function allocates memory (with `malloc` or similar) more times than it ever frees it, on at least one path through the code.",
        "why": "Each allocation that's never freed stays reserved forever. Call this function enough times and the program slowly uses more and more memory until it runs out and crashes — the classic memory leak.",
        "fix_code": "/* Ensure every malloc has a matching free on ALL paths: */\nchar *p = malloc(n);\nif (!p) return -1;\nint rc = process(p);\nfree(p);\nreturn rc;",
        "refs": ["CWE-401: Memory Leak"],
        "fix_summary": "Free every allocation on all paths (including error branches), or use a cleanup-goto pattern.",
    },
    "C-B202": {
        "what": "A fixed-size buffer on the stack is used together with a copy operation that doesn't check how much it's writing.",
        "why": "This combination — small buffer, no size check — is the textbook setup for a stack-based buffer overflow, where writing past the end of the buffer can overwrite the function's own return address and let an attacker redirect the program to run their own code.",
        "fix_code": "/* Use bounded ops with the buffer size: */\nchar buf[64];\nsnprintf(buf, sizeof(buf), \"%s\", src);",
        "refs": ["CWE-121: Stack-based Buffer Overflow"],
        "fix_summary": "Pair every fixed buffer with size-bounded operations (snprintf, strncpy, fgets).",
    },
    "CG-C105": {
        "what": "`{snippet_clean}` turns whatever the user typed straight into a number, without checking that it actually looks like one first.",
        "why": "`input()` always gives back plain text. If the user types anything that isn't a clean number — an empty line, letters, extra spaces — converting it with `int()`/`float()` crashes the program with a `ValueError` instead of asking them to try again.",
        "fix_code": "try:\n    value = float(input(\"Enter a number: \"))\nexcept ValueError:\n    print(\"Please enter a valid number.\")\n    value = None",
        "refs": ["CWE-20: Improper Input Validation"],
        "fix_summary": "Wrap the conversion in try/except ValueError and re-prompt or fail gracefully instead of crashing.",
    },
    "CG-C106": {
        "what": "`{snippet_clean}` calls a math function that only works for certain input values, without checking the value first.",
        "why": "`math.sqrt()` can't handle negative numbers and `math.log()` can't handle zero or negative numbers — both crash the program with a `ValueError` if the value happens to come from user input or an earlier calculation that went wrong.",
        "fix_code": "if x >= 0:\n    result = math.sqrt(x)\nelse:\n    raise ValueError(\"sqrt() needs a non-negative number\")",
        "refs": ["CWE-20: Improper Input Validation"],
        "fix_summary": "Check the argument's sign before calling math.sqrt()/math.log(), or catch ValueError around the call.",
    },
    "CG-C110": {
        "what": "`{name}` is used here, but nowhere in this function (or the parts of the file it can see) is it ever given a value, imported, or passed in as a parameter.",
        "why": "This isn't a \"maybe it fails\" risk — running this exact line raises `NameError: name '{name}' is not defined` every single time this code path runs.",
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
        "what": "This import is never actually used anywhere else in the file.",
        "why": "Unused imports add clutter that makes it harder to see what the code really depends on, and can hide a typo — if you meant to import something else and never noticed, this is where that mistake lives.",
        "fix_code": "# Remove the unused import line entirely.",
        "refs": [],
        "fix_summary": "Delete the unused import.",
    },
    "CG-Q305": {
        "what": "This variable is given a value, but that value is never read afterward.",
        "why": "Either this is leftover code from an earlier version that's safe to delete, or it's a sign you meant to use the value somewhere (return it, print it, pass it along) and that part got accidentally left out.",
        "fix_code": "# Either remove the assignment, or use the value:\n_ = compute()   # prefix with _ if the value is intentionally discarded",
        "refs": [],
        "fix_summary": "Remove the dead assignment, or use the value if it was meant to be read.",
    },
}

GENERIC = {
    "what": "CodeGuardian flagged this piece of code as risky, based on its shape (the structure of the code) and patterns it has learned from real past bugs.",
    "why": "Code shaped like this has, in the data this tool learned from, more often turned out to have a bug or vulnerability. That doesn't mean this exact code definitely has one — just that it's worth a closer look.",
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

    # Plain English FIRST, always - the lead-in variants below are just
    # tone, never a label or acronym a beginner would need to look up.
    lead = _pick(
        ["Here's what's going on:", "In plain terms:", "Here's the issue:"],
        finding.rule_id + str(finding.line),
    )
    why = _fill(entry["why"])
    explanation = f"{lead} {what} {why}"
    if finding.confidence < 0.9:
        explanation += (" (CodeGuardian is less sure about this one than usual - "
                        "worth double-checking yourself before acting on it.)")

    # Technical reference SECOND, as its own clearly-labeled line - never
    # the primary explanation. Keeps CWE codes/technical terms visible
    # (useful for docs/viva) without making them the first thing a
    # beginner has to parse before understanding what's actually wrong.
    refs = entry.get("refs") or []
    if refs:
        explanation += "\n\nTechnical reference: " + "; ".join(refs) + "."

    return {
        "explanation": explanation,
        "why": why,
        "fix_summary": _fill(entry["fix_summary"]),
        "fix_code": _fill(entry["fix_code"]),
        "references": entry["refs"],
    }


def overall_summary(report: dict) -> list[str]:
    """4-question review: WHAT IS WRONG / WHY IT MATTERS / WHERE / WHAT TO DO.
    Short, actionable, no repeated stats. Same plain-English-first rule as
    explain_finding(): define or drop jargon the first time it would show
    up (bug_probability becomes "estimated chance this looks like
    historically buggy code - not a guarantee", a complexity/structure
    reading gets spelled out in one clause instead of the bare label
    "structural signal"), with the technical label (CWE code, rule id)
    kept but moved to AFTER the plain description, never standing in for it."""
    c = report["summary"]["counts"]
    total = c["total"]
    m = report.get("metrics", {})
    fs = report["findings"]
    hot = report.get("hotspots") or []

    if total == 0:
        bug_prob = report["summary"]["bug_probability"]
        return [
            f"WHAT — No security or correctness issues were found by the checks CodeGuardian runs, "
            f"across {m.get('code_lines', 0)} lines. Estimated chance this code's structure resembles "
            f"historically buggy code: {bug_prob:.0%} (a pattern match against past bugs, not a "
            f"guarantee this code is bug-free).",
            f"STRENGTHS — the code isn't deeply nested or tangled (max complexity "
            f"{m.get('max_complexity', '?')}), and none of the known risky patterns (like running "
            f"unsafe commands or trusting unchecked input) were found."
            if (m.get("max_complexity", 0) or 0) <= 8 else
            "NOW WHAT — Some parts of this code are more tangled/nested than usual; check the "
            "riskiest-function list below for where to look first.",
            "NEXT STEP — A clean scan does not prove there are no bugs, just that none of the known "
            "patterns matched. Add tests for edge cases (empty inputs, boundary values, failure "
            "paths) and re-run the scan after every change.",
        ]

    parts = [f"{c[k]} {k}-severity" for k in ("critical", "high", "medium", "low") if c.get(k)]
    top = fs[0]
    where = top.get("where") or f"line {top['line']}"
    top_tech = top.get("cwe") or top["rule_id"]
    paras = [
        f"WHAT IS WRONG — {total} issue(s) found: {', '.join(parts)}. The most serious one is "
        f"{top['title']} at {where} (technical reference: {top_tech}).",
        f"WHY IT MATTERS — {top.get('why') or top['explanation'].split('. ', 1)[0]}",
    ]
    if len(fs) > 1:
        paras.append("ALSO FOUND — " + "; ".join(
            f"{f['title']} ({f.get('where') or f'line ' + str(f['line'])})" for f in fs[1:3]) + ".")
    if hot:
        h = hot[0]
        paras.append(
            f"HIGHEST-RISK FUNCTION — `{h['name']}` at line {h['line']}: its structure (complexity "
            f"{h['complexity']}, {h['lines']} lines) looks similar to code that has had bugs before, "
            f"in about {h['probability']:.0%} of cases like it in the training data - this is "
            f"sometimes labeled \"P(defect)\" or \"bug probability\" elsewhere in the app. It's a "
            f"pattern match based on shape, not proof this specific function has a bug.")
    actions = [f"{i+1}. " + ("Fix the unsafe pattern at " + (f.get("where") or f"line {f['line']}") + " — " + f["fix_summary"])
               for i, f in enumerate(fs[:3])]
    paras.append("WHAT TO DO — " + " ".join(actions) + " Click ⚡ Generate Fix on each one (it's checked "
                 "automatically before being offered), then re-analyze to confirm the score improved.")
    return paras


def _short_verb(f):
    return f["title"].replace("Possible ", "").replace("Use of dangerous function ", "use of ").rstrip(".")
