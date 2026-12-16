"""
CodeGuardian AI - Autocomplete engine (Level 1: local, instant).

Levels:
  L1 (this module) - keywords, builtin/common functions, snippets and
                     symbols extracted from the CURRENT file (defs, classes,
                     variables, imports). Pure AST/regex, sub-millisecond.
  L2 (provider)    - AI completion via core.llm_provider when configured;
                     the API only calls it for multi-line intents
                     (e.g. `def name_`) and caches results.

The endpoint debounces client-side; server adds prefix caching.
"""
from __future__ import annotations

import re
from functools import lru_cache

PY_KEYWORDS = [
    "def", "class", "return", "if", "elif", "else", "for", "while", "try",
    "except", "finally", "with", "as", "import", "from", "yield", "lambda",
    "assert", "raise", "pass", "break", "continue", "global", "in", "not", "and", "or", "is",
]
PY_BUILTINS = [
    "print", "len", "range", "enumerate", "zip", "sorted", "sum", "min", "max",
    "abs", "any", "all", "map", "filter", "isinstance", "dict", "list", "set",
    "tuple", "str", "int", "float", "bool", "type", "getattr", "hasattr", "open", "format",
]
PY_SNIPPETS = {
    "def": "def ${name}(${args}):\n    \"\"\"\"\"\"\n    ",
    "class": "class ${Name}:\n    def __init__(self):\n        ",
    "if": "if ${condition}:\n    ",
    "for": "for ${item} in ${iterable}:\n    ",
    "while": "while ${condition}:\n    ",
    "try": "try:\n    ${body}\nexcept Exception as e:\n    ",
    "with": "with open(${path}) as f:\n    ",
    "main": 'if __name__ == "__main__":\n    ',
}

COMMON_LIB_HINTS = {
    "json": ["json.dumps", "json.loads", "json.load", "json.dump"],
    "math": ["math.sqrt", "math.ceil", "math.floor", "math.pi", "math.pow"],
    "re": ["re.match", "re.search", "re.findall", "re.sub", "re.compile"],
    "collections": ["collections.Counter", "collections.defaultdict", "collections.namedtuple"],
    "datetime": ["datetime.datetime.now", "datetime.date.today", "datetime.timedelta"],
    "itertools": ["itertools.chain", "itertools.groupby", "itertools.combinations"],
}


def file_symbols(code: str) -> list[str]:
    """Definitions + imports from the current file (context-aware L1)."""
    symbols: list[str] = []
    for m in re.finditer(r"^\s*(?:async\s+)?def\s+(\w+)", code, re.M):
        symbols.append(m.group(1))
    for m in re.finditer(r"^\s*class\s+(\w+)", code, re.M):
        symbols.append(m.group(1))
    for m in re.finditer(r"^(\w+)\s*=", code, re.M):
        symbols.append(m.group(1))
    for m in re.finditer(r"^\s*(?:from\s+[\w.]+\s+)?import\s+([\w., ]+)", code, re.M):
        for part in m.group(1).split(","):
            part = part.strip().split(" as ")[-1].strip()
            if part:
                symbols.append(part)
                lib = COMMON_LIB_HINTS.get(part)
                if lib:
                    symbols.extend(lib)
    return symbols


@lru_cache(maxsize=512)
def _rank_cached(prefix: str, symbols_key: str) -> tuple:
    pool: list[tuple[str, int, str]] = []   # (label, score, kind)
    for kw in PY_KEYWORDS:
        pool.append((kw, 3, "keyword"))
    for b in PY_BUILTINS:
        pool.append((b, 2, "builtin"))
    symbols = symbols_key.split("\x00") if symbols_key else []
    for s in symbols:
        pool.append((s, 4, "symbol"))
    out = [
        {"label": label, "kind": kind, "score": score + (3 if label.startswith(prefix) else 0)}
        for label, score, kind in pool
        if label.startswith(prefix.lower()) and len(prefix) > 0
    ]
    out.sort(key=lambda s: -s["score"])
    return tuple(out[:12])


def complete(code: str, cursor_offset: int | None = None) -> dict:
    """Return ranked L1 suggestions for the token before the cursor."""
    if cursor_offset is None:
        cursor_offset = len(code)
    before = code[:cursor_offset]
    m = re.search(r"([A-Za-z_][A-Za-z0-9_]*)$", before)
    prefix = m.group(1) if m else ""
    if not prefix:
        return {"suggestions": [], "prefix": "", "level": "L1"}

    symbols = sorted(set(file_symbols(code)))
    sugg = list(_rank_cached(prefix, "\x00".join(symbols)))
    # snippet intent: trigger word anywhere on the current line (e.g. `def calc_`)
    line = before.splitlines()[-1] if before else ""
    stripped = line.strip()
    snippets = []
    for trigger, snip in PY_SNIPPETS.items():
        hit = (prefix == trigger or prefix.startswith(trigger)
               or re.match(rf"^{trigger}\b", stripped) or f" {trigger} " in f" {stripped} ")
        if hit:
            snippets.append({"label": f"{trigger} …", "kind": "snippet", "insert": snip, "score": 5})
    return {
        "prefix": prefix,
        "level": "L1",
        "suggestions": (snippets + sugg)[:12],
        "note": "L1 local engine. L2 AI completion activates when an LLM provider is configured (LLM_API_KEY).",
    }
