"""
CodeGuardian AI - Isolated code runner (v13: stdin support + structured statuses).

Security model unchanged: separate process, child-applied rlimits (CPU/FSize/NProc,
RLIMIT_AS on Linux), wall timeout, no network (static screen), scrubbed env,
temp workspace. NEW: controlled stdin delivery for programs that call input().

Every result carries a structured `status`:
  success | runtime_error | syntax_error | timeout | memory_limit |
  output_limit | input_required | sandbox_error
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import time

MAX_CODE_BYTES = 500_000          # ~100k lines of Python fits comfortably
OUTPUT_LIMIT = 128_000            # 128 KB of stdout/stderr sent to the browser
DEFAULT_TIMEOUT = 5.0
MEM_LIMIT_MB = 256
CPU_LIMIT_S = 4

BLOCKED_IMPORTS = {
    "subprocess", "socket", "http", "urllib", "requests", "ftplib", "smtplib",
    "telnetlib", "paramiko", "ctypes", "multiprocessing", "signal",
    "shutil", "pickle", "os", "pathlib", "importlib", "builtins",
    "webbrowser", "asyncio", "threading",
}
# NOTE: `sys` is ALLOWED so programs can use sys.stdin.read()/readline()
# (spec-required stdin patterns). The isolated interpreter (-I), scrubbed env,
# rlimits and the remaining import blocks keep the sandbox intact.
BLOCKED_CALLS = {"eval", "exec", "compile", "__import__", "open"}
ALLOWED_IMPORTS = {
    "math", "json", "re", "itertools", "collections", "datetime",
    "random", "string", "statistics", "fractions", "decimal", "functools",
    "heapq", "bisect", "textwrap", "typing", "dataclasses", "abc", "enum",
    "time", "calendar", "uuid", "hashlib", "base64", "array", "cmath",
    "sqlite3",
}

_BOOTSTRAP = (
    "import builtins,resource,sys,runpy\n"
    "def _set(res,val):\n"
    "    try: resource.setrlimit(res,(val,val))\n"
    "    except Exception: pass\n"
    "_set(resource.RLIMIT_CPU,{cpu})\n"
    "_set(resource.RLIMIT_FSIZE,{fsize})\n"
    "_set(resource.RLIMIT_NPROC,64)\n"
    "if sys.platform=='linux': _set(resource.RLIMIT_AS,{mem})\n"
    "sys.argv=['main.py']\n"
    "try:\n"
    "    runpy.run_path('main.py',run_name='__main__')\n"
    "except SystemExit as e:\n"
    "    sys.exit(e.code)\n"
)

STDIN_PATTERNS = [
    re.compile(r"\binput\s*\("),
    re.compile(r"\bsys\.stdin\b"),
]


def uses_stdin(code: str) -> bool:
    """True if the program reads standard input (interactive or bulk)."""
    return any(p.search(code) for p in STDIN_PATTERNS)


def static_screen(code: str) -> list[str]:
    """Security screen: blocks OS/network/subprocess/eval. input() is ALLOWED."""
    violations: list[str] = []
    if len(code.encode()) > MAX_CODE_BYTES:
        violations.append(f"Code exceeds the size limit ({MAX_CODE_BYTES // 1000} KB).")
    from ..core.ast_parser import parse_code, walk, call_name

    result = parse_code(code)
    for node, _ in walk(result.tree.root_node):
        if node.type in {"import_statement", "import_from_statement"}:
            text = result.source[node.start_byte:node.end_byte].decode()
            for mod in BLOCKED_IMPORTS:
                first = text.replace("import ", "").replace("from ", "").strip().split(".")[0].split()[0].split(",")[0]
                if first == mod and first not in ALLOWED_IMPORTS:
                    violations.append(f"Blocked import: {first} (sandbox disables OS/network/subprocess access)")
                    break
        if node.type == "call":
            name = call_name(node, result.source)
            base = name.rsplit(".", 1)[-1]
            if base in BLOCKED_CALLS:
                violations.append(f"Blocked call: {name}()")
    # NOTE: syntax errors are NOT blocked here - the child process produces a
    # precise SyntaxError with line number, which maps to status=syntax_error.
    return violations


def run_isolated(code: str, timeout: float = DEFAULT_TIMEOUT, stdin_data: str | None = None) -> dict:
    """Execute Python in a restricted child process with optional controlled stdin."""
    violations = static_screen(code)
    if violations:
        return _result(status="sandbox_error", blocked=True, reasons=violations)

    needs_stdin = uses_stdin(code)
    if needs_stdin and stdin_data is None:
        return _result(
            status="input_required",
            reasons=["Program requires input. Enter values in Program Input and run again."])

    with tempfile.TemporaryDirectory(prefix="cg-run-") as tmp:
        script = os.path.join(tmp, "main.py")
        with open(script, "w", encoding="utf-8") as f:
            f.write(code)
        env = {"PATH": "/usr/bin:/bin", "PYTHONIOENCODING": "utf-8", "HOME": tmp,
               "PYTHONDONTWRITEBYTECODE": "1"}
        rss_before = _child_memory_mb()
        t0 = time.monotonic()
        try:
            proc = subprocess.run(
                [sys.executable, "-I", "-S", "-c",
                 _BOOTSTRAP.format(cpu=CPU_LIMIT_S, fsize=8 * 1024 * 1024,
                                   mem=MEM_LIMIT_MB * 1024 * 1024)],
                cwd=tmp, env=env, capture_output=True, text=True, timeout=timeout,
                input=(stdin_data if stdin_data is not None else ""),
            )
        except subprocess.TimeoutExpired as e:
            out = _as_text(e.stdout)[:OUTPUT_LIMIT]
            return _result(status="timeout", ok=False,
                           reasons=[f"Execution timed out after {timeout:.0f} seconds."],
                           stdout=out,
                           duration_s=round(time.monotonic() - t0, 3))
        except Exception as e:  # never crash the API
            return _result(status="sandbox_error", ok=False,
                           reasons=[f"Runner error: {e}"])

        duration = time.monotonic() - t0
        # RUSAGE_CHILDREN is CUMULATIVE across all children of this process -
        # only attribute a memory kill to THIS run if the peak rose during it.
        memory_mb = _child_memory_mb()
        this_run_hit_mem = memory_mb >= MEM_LIMIT_MB * 0.9 and memory_mb > rss_before
        ok = proc.returncode == 0
        reasons: list[str] = []

        if ok:
            status = "success"
        elif proc.returncode < 0 and not proc.stderr.strip():
            # killed by a limit. SIGKILL is ambiguous (CPU runaway or memory).
            if this_run_hit_mem:
                status = "memory_limit"
                reasons.append(f"Execution stopped because the {MEM_LIMIT_MB} MB memory limit was exceeded.")
            else:
                status = "timeout"
                reasons.append(f"Execution timed out after {CPU_LIMIT_S}s CPU (runaway loop).")
        else:
            tb = parse_traceback(proc.stderr)
            if tb and tb.get("type") == "SyntaxError":
                status = "syntax_error"
                where = f" at line {tb['line']}" if tb.get("line") else ""
                reasons.append(f"Syntax error{where}: {tb.get('message', '')}")
            elif tb and tb.get("type") == "MemoryError":
                status = "memory_limit"
                reasons.append(f"Execution stopped because the {MEM_LIMIT_MB} MB memory limit was exceeded.")
            elif tb and tb.get("type") == "EOFError":
                if needs_stdin:
                    # CASE A: input() with empty/exhausted stdin -> NOT a runtime error
                    status = "input_required"
                    reasons.append("This program requires input before it can run. "
                                   "Enter the required values in Program Input and click Run Code again.")
                else:
                    status = "runtime_error"
                    reasons.append("Program requested additional input, but no more stdin was available.")
            elif tb and tb.get("type") == "ValueError" and needs_stdin:
                # CASE B: provided value doesn't fit the conversion (e.g. abc for int(input()))
                status = "input_error"
                where = f" at line {tb['line']}" if tb.get("line") else ""
                reasons.append(f"Invalid input{where}: {tb.get('message', '')}. "
                               "Check the values in Program Input match what the program expects.")
            else:
                status = "runtime_error"

        truncated = len(proc.stdout) > OUTPUT_LIMIT or len(proc.stderr) > OUTPUT_LIMIT
        return _result(
            status=status, ok=ok, reasons=reasons,
            stdout=proc.stdout[:OUTPUT_LIMIT], stderr=proc.stderr[:OUTPUT_LIMIT],
            exit_code=proc.returncode, duration_s=round(duration, 3),
            memory_mb=memory_mb, output_truncated=truncated)


def _as_text(v) -> str:
    if v is None:
        return ""
    return v.decode("utf-8", "replace") if isinstance(v, bytes) else str(v)


def _result(status: str, ok: bool = False, blocked: bool = False, reasons=None,
            stdout: str = "", stderr: str = "", exit_code=None,
            duration_s: float = 0.0, memory_mb: float = 0.0,
            output_truncated: bool = False) -> dict:
    tb = parse_traceback(stderr)
    return {
        "ok": ok, "blocked": blocked, "status": status, "reasons": reasons or [],
        "stdout": stdout, "stderr": stderr,
        "exit_code": exit_code,
        "error_message": (reasons[0] if reasons else None),
        "error_line": (tb or {}).get("line"),
        "error_type": (tb or {}).get("type"),
        "execution_time": duration_s,
        "duration_s": duration_s,               # legacy field
        "memory_mb": memory_mb,
        "output_truncated": output_truncated,
    }


def _child_memory_mb() -> float:
    try:
        import resource
        return round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024, 1)
    except Exception:
        return 0.0


def parse_traceback(stderr: str) -> dict | None:
    m = re.search(r'(\w+(?:Error|Exception|Exit))(?::\s*(.*))?', stderr or "")
    if not m:
        return None
    line_m = re.findall(r'File ".*main\.py", line (\d+)', stderr or "")
    name_m = re.search(r"name '(\w+)' is not defined", stderr or "")
    return {"type": m.group(1), "message": m.group(2),
            "line": int(line_m[-1]) if line_m else None,
            "undefined_name": name_m.group(1) if name_m else None}
