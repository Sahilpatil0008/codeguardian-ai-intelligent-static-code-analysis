"""v14: stdin state classification (spec cases 1-6 + variants)."""
import os, tempfile
os.environ.setdefault("CG_DB_PATH", os.path.join(tempfile.mkdtemp(), "t14.db"))
from fastapi.testclient import TestClient
from app.main import app
client = TestClient(app)

def run(code, stdin=None):
    payload = {"code": code}
    if stdin is not None:
        payload["stdin"] = stdin
    return client.post("/api/code/run", json=payload).json()

def test_1_hello():
    r = run('print("Hello CodeGuardian")')
    assert r["status"] == "success" and "Hello CodeGuardian" in r["stdout"] and r["exit_code"] == 0

def test_2_valid_input():
    r = run('a = int(input())\nb = int(input())\nprint("Sum =", a + b)', "10\n20\n")
    assert r["status"] == "success" and "Sum = 30" in r["stdout"]

def test_3_empty_input_is_input_required():
    r = run('a = int(input("Enter first: "))\nb = int(input("Enter second: "))\nprint("Addition =", a + b)', "")
    assert r["status"] == "input_required"
    assert "requires input" in r["error_message"]

def test_4_invalid_input_is_input_error():
    r = run('a = int(input())\nb = int(input())\nprint("Sum =", a + b)', "abc\n20\n")
    assert r["status"] == "input_error" and r["error_line"] == 1
    assert "invalid literal" in r["error_message"] and "ValueError" in r["stderr"]

def test_5_runtime_error_line():
    r = run('a = 10\nb = 0\nprint(a / b)')
    assert r["status"] == "runtime_error" and r["error_line"] == 3
    assert r["error"]["type"] == "ZeroDivisionError"

def test_6_syntax_error_line():
    r = run('print("Hello"')
    assert r["status"] == "syntax_error" and r["error_line"] == 1

def test_stdin_variants():
    r = run('x = float(input())\nprint(x * 2)', "1.5\n")
    assert r["status"] == "success" and "3.0" in r["stdout"]
    r = run('parts = input().split()\nprint(len(parts), parts[0])', "hello world foo\n")
    assert r["status"] == "success" and "3 hello" in r["stdout"]
    r = run('import sys\ndata = sys.stdin.read()\nprint(len(data.splitlines()), "lines")', "a\nb\nc\n")
    assert r["status"] == "success" and "3 lines" in r["stdout"]
    r = run('import sys\nprint(sys.stdin.readline().strip().upper())', "ved\n")
    assert r["status"] == "success" and "VED" in r["stdout"]

def test_exhausted_stdin_mid_program():
    r = run('a = int(input())\nb = int(input())\nprint(a + b)', "10\n")
    assert r["status"] == "input_required"   # EOF mid-program, not a crash

def test_sandbox_intact():
    assert run('import os\n')["blocked"] is True
    assert run('import socket\n')["blocked"] is True
    assert run('while True:\n    pass\n')["status"] == "timeout"
