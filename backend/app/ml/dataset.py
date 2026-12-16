"""
CodeGuardian AI - Training dataset generator.

Strategy (self-supervised bug injection):
  1. Start from a corpus of hand-written *clean* Python functions.
  2. Apply bug-injecting mutation operators (the same classes of defects
     seen in real code: off-by-one, swallowed exceptions, resource leaks,
     mutable defaults, dead code, wrong operator, removed guard...).
  3. Extract the same AST feature vector used at inference and label the
     sample buggy/clean.

This yields thousands of labeled function-level samples without an external
dataset, and keeps the pipeline fully reproducible. (For production the same
trainer accepts real labeled datasets such as Devign / CodeXGLUE — see
README "Upgrading the model".)
"""
from __future__ import annotations

import random

from ..core.ast_parser import parse_code, find_functions, FunctionInfo
from ..core.feature_extractor import extract_function_features

# ---------------------------------------------------------------- seed corpus

SEEDS: list[str] = [
'''
def clamp(value, low, high):
    """Clamp value into [low, high]."""
    if value < low:
        return low
    if value > high:
        return high
    return value
''',
'''
def average(numbers):
    """Return the mean of a list of numbers."""
    if not numbers:
        return 0.0
    total = 0
    for n in numbers:
        total += n
    return total / len(numbers)
''',
'''
def slugify(text):
    """Turn a title into a url slug."""
    slug = text.strip().lower()
    out = []
    for ch in slug:
        if ch.isalnum():
            out.append(ch)
        else:
            out.append("-")
    return "".join(out).strip("-")
''',
'''
def count_words(sentence):
    """Count words in a sentence."""
    words = sentence.split()
    counts = {}
    for w in words:
        if w in counts:
            counts[w] += 1
        else:
            counts[w] = 1
    return counts
''',
'''
def read_config(path):
    """Read a small config file safely."""
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    config = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            key, _, value = line.partition("=")
            config[key.strip()] = value.strip()
    return config
''',
'''
def is_palindrome(text):
    """Check whether text is a palindrome."""
    cleaned = [c.lower() for c in text if c.isalnum()]
    left = 0
    right = len(cleaned) - 1
    while left < right:
        if cleaned[left] != cleaned[right]:
            return False
        left += 1
        right -= 1
    return True
''',
'''
def merge_dicts(primary, secondary):
    """Merge two dicts, primary wins."""
    merged = dict(secondary)
    for key, value in primary.items():
        merged[key] = value
    return merged
''',
'''
def fibonacci(n):
    """Iterative fibonacci."""
    if n <= 0:
        return 0
    if n == 1:
        return 1
    a, b = 0, 1
    for _ in range(2, n + 1):
        a, b = b, a + b
    return b
''',
'''
def chunk_list(items, size):
    """Split items into fixed-size chunks."""
    if size <= 0:
        raise ValueError("size must be positive")
    chunks = []
    for i in range(0, len(items), size):
        chunks.append(items[i:i + size])
    return chunks
''',
'''
def normalize_name(name):
    """Normalize an identifier for storage."""
    result = name.replace("-", "_").replace(" ", "_")
    return result.lower()
''',
'''
def safe_divide(a, b):
    """Divide with an explicit guard."""
    if b == 0:
        return None
    return a / b
''',
'''
def find_first(items, predicate):
    """Return first item matching predicate."""
    for item in items:
        if predicate(item):
            return item
    return None
''',
'''
def parse_ports(spec):
    """Parse a port range like '8000-8005'."""
    if "-" in spec:
        low, _, high = spec.partition("-")
        return list(range(int(low), int(high) + 1))
    return [int(spec)]
''',
'''
def trim_blanks(lines):
    """Remove empty lines from both ends."""
    start = 0
    end = len(lines) - 1
    while start <= end and not lines[start].strip():
        start += 1
    while end >= start and not lines[end].strip():
        end -= 1
    return lines[start:end + 1]
''',
'''
def depth_of(node):
    """Depth of a nested dict tree."""
    if isinstance(node, dict):
        if not node:
            return 1
        return 1 + max(depth_of(v) for v in node.values())
    return 0
''',
'''
def format_bytes(n):
    """Human-readable byte size."""
    units = ["B", "KB", "MB", "GB"]
    value = float(n)
    idx = 0
    while value >= 1024 and idx < len(units) - 1:
        value /= 1024
        idx += 1
    return f"{value:.1f} {units[idx]}"
''',
'''
def validate_email(email):
    """Very small email sanity check."""
    if email.count("@") != 1:
        return False
    local, _, domain = email.partition("@")
    return bool(local) and "." in domain
''',
'''
def flatten(nested):
    """Flatten one level of nesting."""
    out = []
    for group in nested:
        for item in group:
            out.append(item)
    return out
''',
'''
def retry_call(fn, attempts, delay):
    """Call fn with bounded retries."""
    import time
    last_error = None
    for attempt in range(attempts):
        try:
            return fn()
        except RuntimeError as exc:
            last_error = exc
            time.sleep(delay)
    raise last_error
''',
'''
def dedupe(items):
    """Remove duplicates preserving order."""
    seen = set()
    out = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out
''',
'''
def binary_search(sorted_items, target):
    """Classic binary search."""
    lo = 0
    hi = len(sorted_items) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if sorted_items[mid] == target:
            return mid
        if sorted_items[mid] < target:
            lo = mid + 1
        else:
            hi = mid - 1
    return -1
''',
'''
def percent(part, whole):
    """Percentage with guard."""
    if whole == 0:
        return 0.0
    return round(100.0 * part / whole, 2)
''',
'''
def capitalize_words(text):
    """Title-case each word."""
    return " ".join(w.capitalize() for w in text.split())
''',
'''
class Counter:
    """Tiny accumulating counter."""

    def __init__(self, start=0):
        self.value = start

    def increment(self, step=1):
        self.value += step
        return self.value

    def reset(self):
        self.value = 0
''',
'''
def in_range(value, low, high):
    """Inclusive range check."""
    return low <= value <= high
''',
'''
def longest_word(words):
    """Return the longest word."""
    best = ""
    for w in words:
        if len(w) > len(best):
            best = w
    return best
''',
'''
def sum_matrix(matrix):
    """Sum all cells of a 2D matrix."""
    total = 0
    for row in matrix:
        for cell in row:
            total += cell
    return total
''',
'''
def parse_int(text, default):
    """Safe int parse."""
    try:
        return int(text)
    except ValueError:
        return default
''',
'''
def strip_extension(filename):
    """Remove the file extension."""
    idx = filename.rfind(".")
    if idx <= 0:
        return filename
    return filename[:idx]
''',
'''
def scale(values, factor):
    """Multiply every value by factor."""
    return [v * factor for v in values]
''',
'''
def zip_dicts(a, b):
    """Merge keys of two dicts into pairs."""
    keys = set(a) | set(b)
    return {k: (a.get(k), b.get(k)) for k in sorted(keys)}
''',
'''
def is_weekend(day_index):
    """day_index: 0=Monday."""
    return day_index >= 5
''',
'''
def repeat(text, times):
    """Repeat text with a cap."""
    if times < 0:
        raise ValueError("times must be >= 0")
    return text * min(times, 100)
''',
'''
def count_vowels(text):
    """Count vowels."""
    vowels = "aeiou"
    total = 0
    for ch in text.lower():
        if ch in vowels:
            total += 1
    return total
''',
'''
def lookup_price(catalog, sku):
    """Price for sku with fallback."""
    if sku in catalog:
        return catalog[sku]
    return None
''',
'''
def mask_email(email):
    """Mask an email for display."""
    local, _, domain = email.partition("@")
    if len(local) <= 2:
        return email
    return local[0] + "***@" + domain
''',
'''
def step_range(start, stop, step):
    """Build a range list manually."""
    values = []
    current = start
    while current < stop:
        values.append(current)
        current += step
    return values
''',
'''
def join_nonempty(parts, sep):
    """Join truthy parts."""
    return sep.join(p for p in parts if p)
''',
'''
def tail(items, n):
    """Last n items."""
    if n <= 0:
        return []
    return items[-n:]
''',
'''
def apply_discount(price, percent_off):
    """Apply a percentage discount."""
    if not 0 <= percent_off <= 100:
        raise ValueError("percent_off out of range")
    return round(price * (1 - percent_off / 100.0), 2)
''',
'''
def parse_int(text, default=0):
    """Parse an int, logging and falling back on error."""
    import logging
    logger = logging.getLogger(__name__)
    try:
        return int(text)
    except ValueError as exc:
        logger.warning("could not parse %r: %s", text, exc)
        return default
''',
'''
def fetch_json(url):
    """GET json with timeout and error handling."""
    import logging
    import requests
    logger = logging.getLogger(__name__)
    try:
        resp = requests.get(url, timeout=(3.05, 10))
        resp.raise_for_status()
        return resp.json()
    except requests.RequestException as exc:
        logger.error("request to %s failed: %s", url, exc)
        return None
''',
'''
def read_rows(path):
    """Read csv rows with a context manager."""
    import csv
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append(row)
    return rows
''',
'''
def poll_until(fn, deadline):
    """Poll fn until it returns truthy or deadline passes."""
    import time
    deadline_time = time.monotonic() + deadline
    while time.monotonic() < deadline_time:
        result = fn()
        if result:
            return result
        time.sleep(0.2)
    return None
''',
'''
def query_user(conn, user_id):
    """Parameterized lookup."""
    cur = conn.cursor()
    cur.execute("SELECT id, name FROM users WHERE id = ?", (user_id,))
    row = cur.fetchone()
    cur.close()
    return row
''',
'''
def drain(queue):
    """Pop until the queue is empty."""
    items = []
    while True:
        if not queue:
            break
        items.append(queue.pop())
    return items
''',
'''
def copy_settings(source, overrides):
    """Copy config applying overrides."""
    settings = dict(source)
    for key, value in overrides.items():
        if value is not None:
            settings[key] = value
    return settings
''',
'''
def classify(value):
    """Classify into buckets."""
    if value < 0:
        return "negative"
    elif value == 0:
        return "zero"
    else:
        return "positive"
''',
'''
def scan_ranges(ranges):
    """Iterate explicit ranges."""
    hits = []
    for start, end in ranges:
        for i in range(start, end + 1):
            if i % 7 == 0:
                hits.append(i)
    return hits
''',
'''
def load_yaml_config(text):
    """Safe yaml load."""
    import yaml
    data = yaml.safe_load(text)
    if not isinstance(data, dict):
        return {}
    return data
''',
'''
def hash_password(password, salt):
    """Modern password hashing."""
    import hashlib
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 100_000)
    return digest.hex()
''',
'''
def validate_range(items, low, high):
    """Validate every item is in range."""
    for item in items:
        if not low <= item <= high:
            return False
    return True
''',
'''
def shutdown(services):
    """Stop services, collecting failures."""
    import logging
    logger = logging.getLogger(__name__)
    stopped = []
    for name, svc in services.items():
        try:
            svc.stop()
            stopped.append(name)
        except RuntimeError:
            logger.exception("failed to stop %s", name)
    return stopped
''',
'''
def paginate(items, page, per_page):
    """Slice a page out of a list."""
    start = (page - 1) * per_page
    return items[start:start + per_page]
''',
'''
def index_by(records, key):
    """Build a dict index from records via comprehension."""
    return {r[key]: r for r in records if key in r}
''',
'''
def columns(rows, name):
    """Extract one column with a comprehension."""
    return [row.get(name) for row in rows if name in row]
''',
'''
def pairs(items):
    """Pair consecutive items."""
    return list(zip(items, items[1:]))
''',
'''
def with_positions(items):
    """Enumerated items."""
    return [(i, item) for i, item in enumerate(items)]
''',
'''
def top_n(scores, n):
    """Top n by score."""
    ranked = sorted(scores, key=lambda s: s[1], reverse=True)
    return ranked[:n]
''',
'''
def transpose(matrix):
    """Transpose rows<->cols."""
    return [list(col) for col in zip(*matrix)]
''',
]


# ---------------------------------------------------------------- mutation ops

def _mut_off_by_one(src: str, rng: random.Random):
    """range(n) -> range(max(0, n - 1)) : drops the last element."""
    import re as _re
    # only touch range() calls whose argument list has no nested parens
    pattern = _re.compile(r"range\(([^()]*)\)")
    match = pattern.search(src)
    if not match:
        return None
    args = match.group(1).strip()
    if not args or " - 1" in args:
        return None
    replacement = f"range(max(0, {args} - 1))"
    return src[: match.start()] + replacement + src[match.end():]


def _mut_bare_except(src: str, rng: random.Random):
    lines = src.splitlines()
    if len(lines) < 3:
        return None
    # wrap the last body statement in try/except: pass
    indent = "        "
    body_start = None
    for i, line in enumerate(lines):
        if line.strip() and not line.startswith(("def ", '"""', "    ", "\t")) is False:
            pass
    # find first indented line after the def
    for i, line in enumerate(lines):
        if line.startswith("    ") and line.strip():
            body_start = i
            break
    if body_start is None:
        return None
    new_lines = (
        lines[:body_start]
        + ["    try:"]
        + ["    " + l for l in lines[body_start:]]
        + ["    except:", "        pass"]
    )
    return "\n".join(new_lines)


def _mut_except_swallow(src: str, rng: random.Random):
    if "except " not in src:
        return None
    lines = src.splitlines()
    out = []
    in_except = False
    replaced = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("except "):
            in_except = True
            out.append(line)
            continue
        if in_except and stripped and not replaced:
            indent = line[: len(line) - len(line.lstrip())]
            out.append(indent + "pass")
            replaced = True
            continue
        if in_except and not stripped:
            out.append(line)
            continue
        if in_except and stripped:
            in_except = False
        out.append(line)
    return "\n".join(out) if replaced else None


def _mut_resource_leak(src: str, rng: random.Random):
    if "with open(" not in src:
        return None
    out = []
    for line in src.splitlines():
        stripped = line.strip()
        if stripped.startswith("with open(") and " as " in stripped:
            indent = line[: len(line) - len(line.lstrip())]
            var = stripped.split(" as ")[1].split(":")[0].strip()
            arg = stripped[len("with open("):].rstrip("):").split(" as ")[0].strip()
            out.append(f"{indent}{var} = open({arg})")
        else:
            # dedent by one level (with-body -> function body)
            if line.startswith("        "):
                out.append(line[4:])
            else:
                out.append(line)
    return "\n".join(out)


def _mut_remove_guard(src: str, rng: random.Random):
    lines = src.splitlines()
    # remove a leading "if ... : return ..." guard block
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("if ") and i + 2 < len(lines) and "return" in lines[i + 1]:
            end = i + 1
            while end + 1 < len(lines) and (lines[end + 1].startswith("        ") or not lines[end + 1].strip()):
                end += 1
            return "\n".join(lines[:i] + lines[end + 1:])
    return None


def _mut_wrong_bool(src: str, rng: random.Random):
    if " and " in src:
        return src.replace(" and ", " or ", 1)
    if " or " in src:
        return src.replace(" or ", " and ", 1)
    return None


def _mut_remove_return(src: str, rng: random.Random):
    lines = src.splitlines()
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].strip().startswith("return ") and "return " in lines[i]:
            del lines[i]
            return "\n".join(lines)
    return None


def _mut_infinite_loop(src: str, rng: random.Random):
    for kw in ("while left < right:", "while lo <= hi:", "while current < stop:", "while value >= 1024"):
        if kw in src and "break" not in src and "raise" not in src.split(kw)[1].split("while")[0]:
            head = src.split(kw)[0]
            rest = src[len(head) + len(kw):]
            body_lines = rest.splitlines()
            if any("break" in l for l in body_lines):
                return None
            return head + "while True:" + rest
    return None


def _mut_eq_none(src: str, rng: random.Random):
    if " is None" not in src and " is not None" not in src:
        return None
    if " is not None" in src:
        return src.replace(" is not None", " != None", 1)
    return src.replace(" is None", " == None", 1)


def _mut_shadow_builtin(src: str, rng: random.Random):
    import re as _re
    idents = _re.findall(r"\b([a-z][a-z_]{3,})\b", src)
    idents = [w for w in idents if w not in {"def", "return", "self", "range", "len", "str", "print", "isinstance", "value"}]
    if not idents:
        return None
    victim = rng.choice(idents)
    return _re.sub(rf"\b{victim}\b", "list", src, count=rng.randint(1, 2))


def _mut_unreachable(src: str, rng: random.Random):
    lines = src.splitlines()
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].strip().startswith("return "):
            indent = lines[i][: len(lines[i]) - len(lines[i].lstrip())]
            # duplicate the return -> dead code after it
            lines.insert(i + 1, indent + lines[i].strip())
            return "\n".join(lines)
    return None


def _mut_missing_break(src: str, rng: random.Random):
    lines = src.splitlines()
    for i, line in enumerate(lines):
        if line.strip() == "break":
            del lines[i]
            return "\n".join(lines)
    return None


def _mut_wrong_compare(src: str, rng: random.Random):
    for a, b in (("<=", "<"), (">=", ">"), ("==", "!="), ("!=", "=="), ("<", "<=")):
        if f" {a} " in src:
            return src.replace(f" {a} ", f" {b} ", 1)
    return None


MUTATORS = [
    ("off_by_one", _mut_off_by_one),
    ("bare_except", _mut_bare_except),
    ("except_swallow", _mut_except_swallow),
    ("resource_leak", _mut_resource_leak),
    ("removed_guard", _mut_remove_guard),
    ("wrong_bool_op", _mut_wrong_bool),
    ("removed_return", _mut_remove_return),
    ("infinite_loop", _mut_infinite_loop),
    ("eq_none", _mut_eq_none),
    ("shadow_builtin", _mut_shadow_builtin),
    ("unreachable_code", _mut_unreachable),
    ("missing_break", _mut_missing_break),
    ("wrong_compare", _mut_wrong_compare),
]


# ---------------------------------------------------------------- aug (clean)

def _augment_rename(src: str, rng: random.Random) -> str:
    import re as _re
    m = _re.search(r"def (\w+)\(", src)
    if not m:
        return src
    old = m.group(1)
    return src.replace(f"def {old}(", f"def {old}_v{rng.randint(2, 9)}(")


def _augment_comment(src: str, rng: random.Random) -> str:
    lines = src.splitlines()
    comments = [
        "# note: keep inputs validated upstream",
        "# implementation kept simple for clarity",
        "# see tests for edge cases",
    ]
    insert_at = min(2, len(lines))
    lines.insert(insert_at, rng.choice(comments))
    return "\n".join(lines)


def _hoist_imports(src: str, rng: random.Random) -> str:
    """Move in-function imports / logger setup out - teaches the model that
    incidental placement is irrelevant to bugginess (kills feature shortcuts)."""
    lines = src.splitlines()
    kept, hoisted = [], []
    for line in lines:
        stripped = line.strip()
        if (
            line.startswith("    import ")
            or line.startswith("    from ")
            or (line.startswith("    ") and "= logging.getLogger(" in line)
        ):
            hoisted.append(stripped)
        else:
            kept.append(line)
    if not hoisted:
        return src
    return "\n".join(hoisted) + "\n" + "\n".join(kept)


# ---------------------------------------------------------------- builder

def build_dataset(seeds: list[str] | None = None, seed: int = 42, augment: int = 2):
    """Return (rows, labels, meta) where rows are feature dicts."""
    rng = random.Random(seed)
    seeds = seeds if seeds is not None else SEEDS
    rows: list[dict] = []
    labels: list[int] = []
    meta: list[dict] = []

    def add_source(src: str, label: int, origin: str):
        try:
            parsed = parse_code(src)
        except Exception:
            return False
        if parsed.had_errors:
            return False
        funcs = find_functions(parsed.tree, parsed.source)
        if not funcs:
            return False
        fn = funcs[0]
        feats = extract_function_features(fn, parsed.source)
        if feats["n_lines"] <= 1:
            return False
        rows.append(feats)
        labels.append(label)
        meta.append({"origin": origin, "name": fn.name})
        return True

    for i, seed_src in enumerate(seeds):
        base = seed_src.strip()
        add_source(base, 0, f"seed{i}")
        # clean augmentations (incl. import hoisting for feature invariance)
        for _ in range(augment):
            aug = rng.choice([_augment_rename, _augment_comment, _hoist_imports])(base, rng)
            add_source(aug, 0, f"seed{i}-aug")
        hoisted_base = _hoist_imports(base, rng)
        if hoisted_base != base:
            add_source(hoisted_base, 0, f"seed{i}-hoisted")
        # bug mutations - applied to both the original and hoisted base so
        # incidental style differences don't become bug signals
        for source_base in {base, hoisted_base}:
            applied = 0
            for name, fn_mut in MUTATORS:
                mutated = fn_mut(source_base, rng)
                if mutated and mutated.strip() != source_base.strip():
                    if add_source(mutated, 1, f"seed{i}-{name}"):
                        applied += 1
            if applied == 0:
                # force at least one generic mutation so seeds stay balanced
                mutated = _mut_wrong_compare(source_base, rng) or _mut_shadow_builtin(source_base, rng)
                if mutated:
                    add_source(mutated, 1, f"seed{i}-generic")

    return rows, labels, meta


if __name__ == "__main__":
    rows, labels, meta = build_dataset()
    print(f"dataset size: {len(rows)}  buggy: {sum(labels)}  clean: {len(labels) - sum(labels)}")
