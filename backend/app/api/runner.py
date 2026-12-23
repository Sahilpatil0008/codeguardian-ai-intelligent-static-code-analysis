"""
CodeGuardian AI - Isolated code runner (v13: stdin support + structured
statuses; Phase 15: compile-then-execute support for C and C++).

Security model unchanged and now shared across all three languages: separate
process, child-applied rlimits (CPU/FSize/NProc, RLIMIT_AS on Linux), wall
timeout, no network (static screen), scrubbed env, temp workspace. Python is
interpreted directly; C/C++ are compiled with gcc/g++ into a temp binary
(itself resource-limited - an exploit in the COMPILER, not just the compiled
program, is also in scope) and then the binary is executed under the exact
same rlimit/timeout/memory-watchdog machinery as the Python path, via
`_rlimit_preexec` and `_start_memory_watchdog` shared by both.

RLIMIT_AS is Linux-only for a real reason, not an oversight: macOS's
`setrlimit` raises ValueError the moment you try to LOWER RLIMIT_AS/DATA/RSS
below their default (confirmed empirically - this is a long-standing BSD/XNU
kernel limitation, not a Python bug), so there is no OS-level memory cap on
macOS. A polling watchdog thread (`_start_memory_watchdog`) kills the child
if its RSS exceeds the limit, giving real cross-platform enforcement instead
of silently doing nothing on macOS while claiming a 256 MB limit in the UI.
Per-process RSS is read via `psutil` (by PID) rather than
`resource.getrusage(RUSAGE_CHILDREN)`: that call reports a MONOTONIC,
SERVER-LIFETIME-CUMULATIVE high-water mark across every child this process
has ever spawned, not the current child's own usage - once any run ever
peaked at, say, 1 GB, every later reading is stuck at >=1 GB forever,
making both enforcement and the reported memory_mb meaningless for anything
after the first heavy run.

Every result carries a structured `status`:
  success | runtime_error | compile_error | syntax_error | timeout |
  memory_limit | output_limit | input_required | sandbox_error
and a `stage` (`compile` | `run`) for C/C++ so the UI can tell a gcc/g++
diagnostic apart from the program's own runtime failure - compiling and
running untrusted C/C++ is strictly riskier than interpreting Python (a
compiled binary can make raw syscalls no import screen can intercept), so
the static screen for C/C++ is, if anything, broader than Python's: it also
blocks process/exec/fork calls and network-only headers that have no
equivalent concern in the Python path.
"""
from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

MAX_CODE_BYTES = 500_000          # ~100k lines of Python fits comfortably
OUTPUT_LIMIT = 128_000            # 128 KB of stdout/stderr sent to the browser
DEFAULT_TIMEOUT = 5.0
MEM_LIMIT_MB = 256
CPU_LIMIT_S = 4

# C/C++: compiling gets its own (more generous) limits - template-heavy
# standard-library headers legitimately take longer to compile than any
# program built from this sandbox should take to RUN, but a malicious
# compile-time bomb (recursive template instantiation) still needs a hard
# ceiling. The compiled BINARY then runs under the same CPU_LIMIT_S /
# MEM_LIMIT_MB / DEFAULT_TIMEOUT as everything else, never looser.
COMPILE_CPU_LIMIT_S = 10
COMPILE_MEM_LIMIT_MB = 512
COMPILE_TIMEOUT_S = 10.0
RUN_LANGUAGES = {"python", "c", "cpp"}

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
    # stdin is a pipe, not a TTY, so nothing the user "typed" is normally
    # echoed - and input()'s own prompt never ends with a newline, so the
    # next print() picks up right where the prompt left off (the reported
    # bug: "Enter a number: The square root of 7.0 is ..." on one line).
    # Wrap input() so the transcript reads like a real terminal: prompt,
    # then the supplied line, then program output on its own line.
    "_real_input=builtins.input\n"
    "def _echoing_input(prompt=''):\n"
    "    value=_real_input(prompt)\n"
    "    if prompt: sys.stdout.write('\\n')\n"
    "    sys.stdout.write(value + '\\n')\n"
    "    sys.stdout.flush()\n"
    "    return value\n"
    "builtins.input=_echoing_input\n"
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


# --------------------------------------------------- C / C++ static screen

# A compiled binary can make raw syscalls no import screen can intercept, so
# this is broader than Python's BLOCKED_CALLS/BLOCKED_IMPORTS: it also
# blocks process/exec/fork and all file I/O (parity with Python's `open`
# block - the Python sandbox allows NO file access either), plus the
# network-only headers that have no Python equivalent to gate on.
C_BLOCKED_CALLS = {
    "system", "popen", "exec", "execl", "execle", "execlp", "execv", "execve",
    "execvp", "execvpe", "fexecve", "fork", "vfork", "posix_spawn",
    "socket", "connect", "bind", "listen", "accept", "dlopen",
    "fopen", "freopen", "fdopen", "open", "creat", "remove", "unlink", "rename",
}
C_BLOCKED_HEADERS = {
    "sys/socket.h", "netinet/in.h", "netinet/tcp.h", "arpa/inet.h",
    "netdb.h", "sys/un.h", "dlfcn.h",
}
_C_CALL_RE = re.compile(r"\b(" + "|".join(re.escape(n) for n in C_BLOCKED_CALLS) + r")\s*\(")
_C_INCLUDE_RE = re.compile(r'#include\s*[<"]([^">]+)[>"]')


def static_screen_c(code: str) -> list[str]:
    """Text-based security screen for C/C++ (no network, no process/exec/
    fork, no file I/O) - a compiled binary bypasses an AST-level import
    screen entirely, so this checks for the dangerous call/header NAMES
    directly, same spirit as Python's static_screen but broader scope since
    compiled code is inherently less containable than interpreted code."""
    violations: list[str] = []
    if len(code.encode()) > MAX_CODE_BYTES:
        violations.append(f"Code exceeds the size limit ({MAX_CODE_BYTES // 1000} KB).")
    seen_headers = set()
    for m in _C_INCLUDE_RE.finditer(code):
        header = m.group(1)
        if header in C_BLOCKED_HEADERS and header not in seen_headers:
            seen_headers.add(header)
            violations.append(f"Blocked header: <{header}> (sandbox disables network access)")
    seen_calls = set()
    for m in _C_CALL_RE.finditer(code):
        name = m.group(1)
        if name not in seen_calls:
            seen_calls.add(name)
            violations.append(f"Blocked call: {name}() (sandbox disables process/file/network access)")
    return violations


def compilers_available() -> dict:
    """Which of gcc/g++ this machine actually has - used by /api/languages
    and the Run Code panel so the UI never claims C/C++ execution works when
    the compiler is missing (e.g. a Windows dev box with no build tools)."""
    return {"c": shutil.which("gcc") is not None, "cpp": shutil.which("g++") is not None}


def _rlimit_preexec(cpu_s: int, fsize_bytes: int, mem_bytes: int, nproc: int | None = 64):
    """Returns a callable for subprocess.Popen(preexec_fn=...): applied in
    the CHILD after fork(), before exec() - the same rlimits the Python
    bootstrap script applies to itself, just set directly instead of via an
    embedded command string, since here we're exec-ing a real binary (or
    gcc/g++) rather than another Python interpreter we can hand a script to.
    Deferred `import resource` (POSIX-only) so importing this module never
    fails on a platform without it - the failure (if any) happens inside the
    forked child, exactly where today's Python path's `resource` import
    already lives (inside the bootstrap string), not at module load time.

    `nproc=None` skips RLIMIT_NPROC entirely - needed for the COMPILE step:
    on macOS/BSD, RLIMIT_NPROC counts ALL processes owned by the real UID
    system-wide, not just this process's own children, so on any real dev
    machine (already running far more than 64 processes total) a 64-process
    cap made gcc/g++'s OWN internal fork of cc1/as/ld fail immediately with
    "posix_spawn failed: Resource temporarily unavailable" before it ever
    reached the user's code - confirmed empirically, not a hypothetical.
    The executed BINARY still gets the 64-process cap (default) since a
    compiled program forking at all is exactly the fork-bomb risk this limit
    exists to block, and failing that fork immediately is the intended
    outcome there, not a bug."""
    def _apply():
        import resource
        def _set(res, val):
            try:
                resource.setrlimit(res, (val, val))
            except Exception:
                pass
        _set(resource.RLIMIT_CPU, cpu_s)
        _set(resource.RLIMIT_FSIZE, fsize_bytes)
        if nproc is not None:
            _set(resource.RLIMIT_NPROC, nproc)
        if sys.platform == "linux":
            _set(resource.RLIMIT_AS, mem_bytes)
    return _apply


def _start_memory_watchdog(proc, mem_limit_mb: float):
    """Polling watchdog shared by every language path: RLIMIT_AS only
    enforces on Linux (see module docstring) - this kills the child the
    moment ITS OWN live RSS (via psutil, by PID - never the broken
    cumulative RUSAGE_CHILDREN reading) crosses the limit on EVERY platform,
    rather than silently doing nothing on macOS. Precise (we know
    definitively WHY we killed it), unlike inferring cause-of-death from a
    bare SIGKILL. Returns (mem_killed, stop_watchdog, peak_mb) - caller must
    call stop_watchdog.set() when the process has finished either way."""
    mem_killed = threading.Event()
    stop_watchdog = threading.Event()
    peak_mb = [0.0]   # last live reading before the process exits/is killed

    def _watchdog():
        while not stop_watchdog.is_set():
            if proc.poll() is not None:
                return
            rss = _process_rss_mb(proc.pid)
            if rss > peak_mb[0]:
                peak_mb[0] = rss
            if rss > mem_limit_mb * 0.95:
                mem_killed.set()
                try:
                    proc.kill()
                except Exception:
                    pass
                return
            # 5ms, not 20ms: a single large allocation can finish and the
            # whole child process can exit in under 50ms, so slower polling
            # was racing the child's own lifetime and intermittently missing
            # the peak entirely.
            stop_watchdog.wait(0.005)

    threading.Thread(target=_watchdog, daemon=True).start()
    return mem_killed, stop_watchdog, peak_mb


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
        t0 = time.monotonic()
        try:
            proc = subprocess.Popen(
                [sys.executable, "-I", "-S", "-c",
                 _BOOTSTRAP.format(cpu=CPU_LIMIT_S, fsize=8 * 1024 * 1024,
                                   mem=MEM_LIMIT_MB * 1024 * 1024)],
                cwd=tmp, env=env, text=True,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
        except Exception as e:  # never crash the API
            return _result(status="sandbox_error", ok=False,
                           reasons=[f"Runner error: {e}"])

        mem_killed, stop_watchdog, peak_mb = _start_memory_watchdog(proc, MEM_LIMIT_MB)
        try:
            stdout, stderr = proc.communicate(
                input=(stdin_data if stdin_data is not None else ""), timeout=timeout)
        except subprocess.TimeoutExpired:
            stop_watchdog.set()
            proc.kill()
            try:
                stdout, stderr = proc.communicate(timeout=2)
            except Exception:
                stdout, stderr = "", ""
            return _result(status="timeout", ok=False,
                           reasons=[f"Execution timed out after {timeout:.0f} seconds."],
                           stdout=_as_text(stdout)[:OUTPUT_LIMIT],
                           duration_s=round(time.monotonic() - t0, 3))
        finally:
            stop_watchdog.set()

        returncode, out_text, err_text = proc.returncode, stdout, stderr

        duration = time.monotonic() - t0
        memory_mb = peak_mb[0]
        this_run_hit_mem = mem_killed.is_set() or memory_mb >= MEM_LIMIT_MB * 0.9
        ok = returncode == 0
        reasons: list[str] = []

        if ok:
            status = "success"
        elif returncode < 0 and not err_text.strip():
            # killed by a limit. mem_killed (our watchdog) is definitive;
            # otherwise a bare SIGKILL is ambiguous (CPU runaway or memory).
            if this_run_hit_mem:
                status = "memory_limit"
                reasons.append(f"Execution stopped because the {MEM_LIMIT_MB} MB memory limit was exceeded.")
            else:
                status = "timeout"
                reasons.append(f"Execution timed out after {CPU_LIMIT_S}s CPU (runaway loop).")
        else:
            tb = parse_traceback(err_text)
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

        truncated = len(out_text) > OUTPUT_LIMIT or len(err_text) > OUTPUT_LIMIT
        return _result(
            status=status, ok=ok, reasons=reasons,
            stdout=out_text[:OUTPUT_LIMIT], stderr=err_text[:OUTPUT_LIMIT],
            exit_code=returncode, duration_s=round(duration, 3),
            memory_mb=memory_mb, output_truncated=truncated)


_COMPILER = {"c": ("gcc", "main.c", ["-std=c11", "-O0", "-Wall"]),
             "cpp": ("g++", "main.cpp", ["-std=c++17", "-O0", "-Wall"])}


def run_c_cpp(code: str, language: str, timeout: float = DEFAULT_TIMEOUT,
              stdin_data: str | None = None) -> dict:
    """Compile with gcc/g++ into an isolated temp dir, then execute the
    resulting binary - not just interpret. Same sandbox shape as
    run_isolated: static screen first, then resource-limited subprocess,
    memory watchdog, wall timeout, scrubbed env, no network. The compiler
    invocation itself is ALSO resource-limited (COMPILE_CPU_LIMIT_S /
    COMPILE_MEM_LIMIT_MB / COMPILE_TIMEOUT_S) - a compile-time bomb
    (recursive template instantiation, a huge constexpr loop) is a real
    resource-exhaustion vector distinct from the compiled program's own
    runtime behavior, and must not be exempt from the sandbox just because
    it happens before main() runs."""
    if language not in _COMPILER:
        return _result(status="sandbox_error", ok=False,
                       reasons=[f"Unsupported language for compiled execution: {language}"],
                       language=language)

    violations = static_screen_c(code)
    if violations:
        return _result(status="sandbox_error", blocked=True, reasons=violations, language=language)

    compiler, source_name, flags = _COMPILER[language]
    if shutil.which(compiler) is None:
        return _result(
            status="sandbox_error", ok=False, language=language, stage="compile",
            reasons=[f"{compiler} is not installed on this server - C/C++ execution is unavailable. "
                     f"Install Xcode Command Line Tools (macOS: xcode-select --install) or gcc/g++ "
                     f"via your package manager."])

    with tempfile.TemporaryDirectory(prefix="cg-run-") as tmp:
        source_path = os.path.join(tmp, source_name)
        binary_path = os.path.join(tmp, "main.out")
        with open(source_path, "w", encoding="utf-8") as f:
            f.write(code)
        env = {"PATH": "/usr/bin:/bin", "HOME": tmp}

        t0 = time.monotonic()
        try:
            compile_proc = subprocess.run(
                [compiler, source_path, "-o", binary_path, *flags],
                cwd=tmp, env=env, text=True, capture_output=True,
                timeout=COMPILE_TIMEOUT_S,
                preexec_fn=_rlimit_preexec(COMPILE_CPU_LIMIT_S, 64 * 1024 * 1024,
                                           COMPILE_MEM_LIMIT_MB * 1024 * 1024, nproc=None),
            )
        except subprocess.TimeoutExpired:
            return _result(status="timeout", ok=False, language=language, stage="compile",
                           reasons=[f"Compilation timed out after {COMPILE_TIMEOUT_S:.0f} seconds."],
                           duration_s=round(time.monotonic() - t0, 3))
        except Exception as e:  # never crash the API
            return _result(status="sandbox_error", ok=False, language=language, stage="compile",
                           reasons=[f"Runner error: {e}"])

        if compile_proc.returncode != 0:
            return _result(
                status="compile_error", ok=False, language=language, stage="compile",
                reasons=["Compilation failed - see the compiler output below."],
                stderr=compile_proc.stderr[:OUTPUT_LIMIT],
                exit_code=compile_proc.returncode,
                duration_s=round(time.monotonic() - t0, 3))

        needs_stdin = uses_stdin(code)
        if needs_stdin and stdin_data is None:
            return _result(
                status="input_required", language=language,
                reasons=["Program reads from stdin. Enter values in Program Input and run again."])

        t0 = time.monotonic()
        try:
            proc = subprocess.Popen(
                [binary_path], cwd=tmp, env=env, text=True,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                preexec_fn=_rlimit_preexec(CPU_LIMIT_S, 8 * 1024 * 1024, MEM_LIMIT_MB * 1024 * 1024),
            )
        except Exception as e:  # never crash the API
            return _result(status="sandbox_error", ok=False, language=language,
                           reasons=[f"Runner error: {e}"])

        mem_killed, stop_watchdog, peak_mb = _start_memory_watchdog(proc, MEM_LIMIT_MB)
        try:
            stdout, stderr = proc.communicate(
                input=(stdin_data if stdin_data is not None else ""), timeout=timeout)
        except subprocess.TimeoutExpired:
            stop_watchdog.set()
            proc.kill()
            try:
                stdout, stderr = proc.communicate(timeout=2)
            except Exception:
                stdout, stderr = "", ""
            return _result(status="timeout", ok=False, language=language,
                           reasons=[f"Execution timed out after {timeout:.0f} seconds."],
                           stdout=_as_text(stdout)[:OUTPUT_LIMIT],
                           duration_s=round(time.monotonic() - t0, 3))
        finally:
            stop_watchdog.set()

        returncode, out_text, err_text = proc.returncode, stdout, stderr
        duration = time.monotonic() - t0
        memory_mb = peak_mb[0]
        this_run_hit_mem = mem_killed.is_set() or memory_mb >= MEM_LIMIT_MB * 0.9
        ok = returncode == 0
        reasons: list[str] = []

        sigxcpu = getattr(signal, "SIGXCPU", None)
        if ok:
            status = "success"
        elif returncode < 0 and this_run_hit_mem:
            status = "memory_limit"
            reasons.append(f"Execution stopped because the {MEM_LIMIT_MB} MB memory limit was exceeded.")
        elif sigxcpu is not None and returncode == -sigxcpu:
            # SIGXCPU = our own RLIMIT_CPU fired, the compiled-binary
            # equivalent of Python's "runaway loop" timeout classification.
            status = "timeout"
            reasons.append(f"Execution stopped - CPU time limit ({CPU_LIMIT_S}s) exceeded "
                           f"(likely an infinite loop).")
        elif returncode < 0:
            # negative returncode = killed by a signal (SIGSEGV, SIGKILL, ...)
            status = "runtime_error"
            reasons.append(f"Program terminated by signal {-returncode} "
                           f"(e.g. a segmentation fault or division by zero).")
        else:
            status = "runtime_error"
            reasons.append(f"Program exited with a non-zero status ({returncode}).")

        truncated = len(out_text) > OUTPUT_LIMIT or len(err_text) > OUTPUT_LIMIT
        return _result(
            status=status, ok=ok, reasons=reasons, language=language,
            stdout=out_text[:OUTPUT_LIMIT], stderr=err_text[:OUTPUT_LIMIT],
            exit_code=returncode, duration_s=round(duration, 3),
            memory_mb=memory_mb, output_truncated=truncated)


def run_code(code: str, language: str = "python", timeout: float = DEFAULT_TIMEOUT,
             stdin_data: str | None = None) -> dict:
    """Single entry point for every Run Code caller (the HTTP endpoint and
    the Assistant's run_code tool - CG_ENABLE_RUN_CODE gates both). Dispatches
    to the Python interpreter path or the C/C++ compile-then-execute path;
    `run_isolated`'s own signature/behavior is untouched for any existing
    caller that still calls it directly."""
    if language == "python":
        return run_isolated(code, timeout, stdin_data)
    if language in ("c", "cpp"):
        return run_c_cpp(code, language, timeout, stdin_data)
    return _result(status="sandbox_error", ok=False, language=language,
                   reasons=[f"Unsupported language: {language}"])


def _as_text(v) -> str:
    if v is None:
        return ""
    return v.decode("utf-8", "replace") if isinstance(v, bytes) else str(v)


def _result(status: str, ok: bool = False, blocked: bool = False, reasons=None,
            stdout: str = "", stderr: str = "", exit_code=None,
            duration_s: float = 0.0, memory_mb: float = 0.0,
            output_truncated: bool = False, language: str = "python",
            stage: str = "run") -> dict:
    # parse_traceback's regex hunts for a Python `FooError: msg` line - running
    # it on gcc/g++ diagnostics or a C/C++ program's own stderr would match
    # unrelated substrings (e.g. a program that prints "Error: disk full")
    # and report a fabricated Python error type, so it only runs for python.
    tb = parse_traceback(stderr) if language == "python" else None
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
        "language": language,
        "stage": stage,
    }


def _process_rss_mb(pid: int) -> float:
    """Live RSS for exactly this PID (psutil) - NOT
    resource.getrusage(RUSAGE_CHILDREN), which is a monotonic, SERVER-
    LIFETIME-CUMULATIVE high-water mark across every child this process has
    ever spawned (see module docstring). Returns 0.0 once the process has
    exited or if anything about reading it fails - callers treat that as
    "no reading available", never as "used zero memory"."""
    try:
        import psutil
        return round(psutil.Process(pid).memory_info().rss / (1024 * 1024), 1)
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
