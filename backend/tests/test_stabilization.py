"""v5 stabilization: mandated acceptance tests A-H (run code + correctness)."""
import os, tempfile
os.environ.setdefault("CG_DB_PATH", os.path.join(tempfile.mkdtemp(), "t.db"))
from fastapi.testclient import TestClient
from app.main import app
client = TestClient(app)

# ---- RUN CODE (spec TEST A, B, C, D, E, F) ----
def test_A_hello():
    r = client.post("/api/code/run", json={"code": 'print("Hello CodeGuardian")'})
    b = r.json()
    assert b["ok"] and "Hello CodeGuardian" in b["stdout"] and b["exit_code"] == 0

def test_B_arithmetic():
    r = client.post("/api/code/run", json={"code": "a = 12\nb = 23\nprint(a + b)\n"})
    b = r.json()
    assert b["ok"] and "35" in b["stdout"]

def test_C_undefined_variable_runtime():
    r = client.post("/api/code/run", json={"code": "a = 12\nb = 23\nc = a + x\nprint(c)\n"})
    b = r.json()
    assert b["ok"] is False
    assert b["error"]["type"] == "NameError"
    assert b["error"]["undefined_name"] == "x"
    assert b["error"]["line"] == 3

def test_D_div_zero_runtime():
    r = client.post("/api/code/run", json={"code": "print(10 / 0)\n"})
    assert r.json()["error"]["type"] == "ZeroDivisionError"

def test_E_timeout():
    r = client.post("/api/code/run", json={"code": "while True:\n    pass\n", "timeout": 3})
    b = r.json()
    assert b["ok"] is False and b["reasons"]     # explicit timeout message, never silent

def test_F_network_blocked():
    r = client.post("/api/code/run", json={"code": "import socket\nprint(socket.gethostname())\n"})
    assert r.json()["blocked"] is True

# ---- STATIC CORRECTNESS ----
def test_C_static_undefined_variable():
    r = client.post("/api/analyze", json={"code": "a = 12\nb = 23\nc = a + x\nprint(c)\n"})
    assert any(f["rule_id"] == "CG-C110" and f["line"] == 3 for f in r.json()["findings"])

def test_D_static_div_zero_literal():
    r = client.post("/api/analyze", json={"code": "print(10 / 0)\n"})
    assert any(f["rule_id"] == "CG-C101" for f in r.json()["findings"])

def test_E_static_sql_injection_from_input():
    code = ("import sqlite3\n\nusername = input()\n"
            "query = \"SELECT * FROM users WHERE name='\" + username + \"'\"\n")
    r = client.post("/api/analyze", json={"code": code, "filename": "app.py"})
    assert any(f["cwe"] == "CWE-89" for f in r.json()["findings"])

def test_F_static_command_injection():
    code = "import os\nuser_input = input()\nos.system(user_input)\n"
    r = client.post("/api/analyze", json={"code": code, "filename": "cmd.py"})
    assert any(f["cwe"] == "CWE-78" for f in r.json()["findings"])

def test_G_bare_except():
    code = "try:\n    value = int(text)\nexcept:\n    pass\n"
    r = client.post("/api/analyze", json={"code": code})
    assert any(f["rule_id"] == "CG-B201" for f in r.json()["findings"])

def test_H_infinite_loop_warning():
    r = client.post("/api/analyze", json={"code": "while True:\n    pass\n"})
    assert any(f["rule_id"] == "CG-B203" for f in r.json()["findings"])

# ---- no false positives on idiomatic code ----
def test_no_fp_clean_idioms():
    for code in [
        'def load(path):\n    with open(path) as f:\n        return f.read()\n',
        'try:\n    v = int("1")\nexcept ValueError as exc:\n    print(exc)\n',
        'def avg(n):\n    if not n:\n        return 0.0\n    return sum(n)/len(n)\n',
        'class A:\n    def __init__(self):\n        self.x = 1\n    def get(self):\n        return self.x\n',
    ]:
        r = client.post("/api/analyze", json={"code": code})
        assert not any(f["rule_id"] in ("CG-C110", "CG-C101") for f in r.json()["findings"]), code

# ---- analysis session identity ----
def test_analysis_session_fields():
    r = client.post("/api/analyze", json={"code": "x = 1\n"})
    b = r.json()
    assert b["analysis_id"] and len(b["analysis_id"]) == 12
    assert b["source_hash"] and len(b["source_hash"]) == 16
    assert b["quality"].get("documentation_evidence") in ("limited", "ok")
