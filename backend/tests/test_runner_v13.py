"""v13: Run Code stdin system + structured statuses (spec tests 1-6)."""
import os, sys, tempfile
os.environ.setdefault("CG_DB_PATH", os.path.join(tempfile.mkdtemp(), "t13.db"))
import pytest
from fastapi.testclient import TestClient
from app.main import app
client = TestClient(app)

def run(code, stdin=None):
    payload = {"code": code}
    if stdin is not None:
        payload["stdin"] = stdin
    return client.post("/api/code/run", json=payload).json()

def test_1_no_input():
    r = run('print("Hello CodeGuardian")')
    assert r["status"] == "success" and "Hello CodeGuardian" in r["stdout"] and r["exit_code"] == 0

def test_2_integer_input():
    r = run('a = int(input())\nb = int(input())\nprint("Sum =", a + b)', "10\n20\n")
    assert r["status"] == "success" and "Sum = 30" in r["stdout"]

def test_3_multiple_input():
    r = run('name = input()\nage = int(input())\nprint("Name:", name)\nprint("Age:", age)', "Ved\n21\n")
    assert r["status"] == "success" and "Name: Ved" in r["stdout"] and "Age: 21" in r["stdout"]

def test_4_runtime_error_line():
    r = run('a = 10\nb = 0\nprint(a / b)')
    assert r["status"] == "runtime_error" and r["error_line"] == 3 and r["error"]["type"] == "ZeroDivisionError"

def test_5_syntax_error_line():
    r = run('print("Hello"')
    assert r["status"] == "syntax_error" and r["error_line"] == 1

def test_6_large_output_truncated():
    r = run('for i in range(100000):\n    print(i)')
    assert r["status"] == "success" and r["output_truncated"] is True and len(r["stdout"]) <= 128_001

def test_input_required_message():
    r = run('x = input()')
    assert r["status"] == "input_required"
    assert "Program requires input" in r["error_message"]

def test_exhausted_stdin():
    # v14: EOF mid-program is input_required, not a runtime crash
    r = run('a = int(input())\nb = int(input())\nprint(a+b)', "10")
    assert r["status"] == "input_required"
    assert "requires input" in (r["error_message"] or "")

def test_memory_limit_status():
    """Cross-platform now: a polling watchdog (app/api/runner.py) kills the
    child via psutil-read live RSS once it crosses the limit, since
    RLIMIT_AS only enforces on Linux (confirmed empirically - macOS raises
    ValueError the moment you try to lower it). No longer skipped on macOS.

    The allocation sleeps after allocating: a bare `'A' * N` can allocate
    and the whole child process can exit again in well under 50ms, which
    intermittently raced the watchdog's poll loop and let the process exit
    as "success" before its RSS was ever sampled (empirically reproduced:
    ~50% failure rate over 15 runs before this fix). Sleeping holds the
    elevated RSS for a full 2s - far longer than the 5ms poll interval -
    so detection no longer depends on scheduling luck. The watchdog kills
    the process well before the sleep would otherwise finish."""
    r = run("x = 'A' * 300_000_000\nimport time\ntime.sleep(2)\n")
    assert r["status"] == "memory_limit" and "256 MB" in r["error_message"]

def test_memory_mb_is_sane_for_a_trivial_program():
    """Regression: ru_maxrss units are KB on Linux but BYTES on macOS/BSD.
    Using the Linux divisor unconditionally reported macOS memory as ~1024x
    too high (an 814 MB run showed as "833984 MB"). A trivial program's
    reported memory must be a plausible double-digit MB figure, not
    hundreds of thousands."""
    r = run("print(2 + 2)\n")
    assert r["status"] == "success"
    assert 0 <= r["memory_mb"] < 200, f"implausible memory_mb for a trivial program: {r['memory_mb']}"


def test_memory_limit_catches_gradual_growth():
    """The watchdog must catch a loop that grows memory gradually over real
    wall-clock time (not just one huge instantaneous allocation) - proves
    it's actually polling during execution, not just inspecting the
    process after the fact. Paced with sleeps so it's robust regardless of
    how fast the host CPU completes a tight allocation loop."""
    code = ("import time\na = []\nfor i in range(50):\n"
           "    a.append(bytearray(10 * 1024 * 1024))\n    time.sleep(0.05)\nprint(len(a))\n")
    r = run(code)
    assert r["status"] == "memory_limit"


def test_timeout_status():
    r = run('while True:\n    pass\n')
    assert r["status"] == "timeout" and "timed out" in r["error_message"]

def test_sandbox_still_blocks_network():
    r = run('import socket\n')
    assert r["status"] == "sandbox_error" and r["blocked"] is True

def test_static_analysis_untouched_by_input():
    """input() code analyzes normally (static analysis separate from execution)."""
    r = client.post("/api/analyze", json={"code": "a = int(input())\nprint(a + undefined_thing)\n"})
    body = r.json()
    assert any(f["rule_id"] == "CG-C110" for f in body["findings"])

def test_large_file_complete_chunked_analysis():
    """v17: 100k-line file analyzed COMPLETELY in chunks — no partial cutoff."""
    code = "\n".join(f"x_{i} = {i}" for i in range(100_000))
    r = client.post("/api/analyze", json={"code": code, "filename": "big.py"})
    body = r.json()
    lf = body["large_file"]
    assert lf["mode"] == "chunked-complete"
    assert lf["total_lines"] == 100_000
    assert lf["chunks"] >= 4
    assert "partial_analysis" not in body   # no artificial partial state
    
