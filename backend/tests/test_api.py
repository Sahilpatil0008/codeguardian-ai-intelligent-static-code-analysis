"""API tests - run with:  pytest -q   (from backend/)"""
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["model_loaded"] in (True, False)


def test_analyze_vulnerable_code():
    code = (
        "import pickle\n"
        "API_KEY = \"sk-live-9f3c2ab7d84e1f\"\n"
        "\n"
        "def load(blob):\n"
        "    return pickle.loads(blob)\n"
        "\n"
        "def get(cursor, uid):\n"
        "    q = \"SELECT * FROM users WHERE id = \" + uid\n"
        "    cursor.execute(q)\n"
    )
    r = client.post("/api/analyze", json={"code": code, "filename": "bad.py"})
    assert r.status_code == 200
    body = r.json()
    titles = " ".join(f["title"] for f in body["findings"])
    assert "SQL injection" in titles
    assert "pickle" in titles
    assert "Hardcoded secret" in titles
    assert body["summary"]["counts"]["critical"] >= 1
    assert body["summary"]["risk_level"] == "CRITICAL"
    assert 0 <= body["summary"]["bug_probability"] <= 1


def test_analyze_clean_code():
    code = (
        "def parse_int(text, default=0):\n"
        "    try:\n"
        "        return int(text)\n"
        "    except ValueError:\n"
        "        return default\n"
    )
    r = client.post("/api/analyze", json={"code": code, "filename": "ok.py"})
    assert r.status_code == 200
    body = r.json()
    assert body["summary"]["counts"]["total"] == 0
    assert body["summary"]["risk_level"] in ("LOW", "MEDIUM")
    assert body["summary"]["security_score"] >= 90


def test_analyze_reports_hotspots_and_metrics():
    code = (
        "def f(a, b):\n"
        "    total = 0\n"
        "    for i in range(b):\n"
        "        if i % 2 == 0:\n"
        "            total += i * a\n"
        "    return total\n"
    )
    r = client.post("/api/analyze", json={"code": code})
    body = r.json()
    assert len(body["hotspots"]) == 1
    assert body["hotspots"][0]["name"] == "f()"
    assert body["metrics"]["num_functions"] == 1
    assert body["metrics"]["lines"] > 0
    assert body["summary"]["ai_summary"]


def test_syntax_errors_handled_gracefully():
    r = client.post("/api/analyze", json={"code": "def broken(:\n    pass\n"})
    assert r.status_code == 200
    body = r.json()
    assert body["parse_ok"] is False
    assert len(body["syntax_error_lines"]) >= 1


def test_samples_endpoint():
    r = client.get("/api/samples")
    assert r.status_code == 200
    assert len(r.json()["samples"]) >= 3
    langs = {s.get("language") for s in r.json()["samples"]}
    assert {"python", "javascript", "c"} <= langs


def test_model_info_endpoint():
    r = client.get("/api/model/info")
    assert r.status_code == 200
    body = r.json()
    assert "metrics" in body
    assert "feature_importance" in body


# ---------------- multi-language ----------------

def test_analyze_javascript():
    code = (
        "const API_KEY = \"sk_live_9f3c2ab7d84e1\";\n"
        "function run(expr) { return eval(expr); }\n"
        "const { exec } = require(\"child_process\");\n"
        "exec(\"convert \" + file);\n"
    )
    r = client.post("/api/analyze", json={"code": code, "filename": "app.js"})
    assert r.status_code == 200
    body = r.json()
    assert body["language"] == "javascript"
    titles = " ".join(f["title"] for f in body["findings"])
    assert "eval()" in titles
    assert "child_process" in titles
    assert "Hardcoded secret" in titles


def test_analyze_c_memory_safety():
    code = (
        "#include <stdio.h>\n"
        "#include <stdlib.h>\n"
        "#include <string.h>\n"
        "char *read_it(void) {\n"
        "    char *b = malloc(64);\n"
        "    gets(b);\n"
        "    return b;\n"
        "}\n"
    )
    r = client.post("/api/analyze", json={"code": code, "filename": "s.c"})
    assert r.status_code == 200
    body = r.json()
    assert body["language"] == "c"
    titles = " ".join(f["title"] for f in body["findings"])
    assert "gets()" in titles
    assert "Memory leak" in titles
    assert body["summary"]["counts"]["critical"] >= 1


def test_languages_endpoint():
    r = client.get("/api/languages")
    assert r.status_code == 200
    langs = {l["name"] for l in r.json()["languages"]}
    assert {"python", "javascript", "c"} <= langs


# ---------------- github url parsing ----------------

def test_github_url_parsing():
    from app.api.github_scan import parse_repo_url
    assert parse_repo_url("https://github.com/owner/repo") == ("owner", "repo", "HEAD")
    assert parse_repo_url("github.com/owner/repo/tree/main") == ("owner", "repo", "main")
    assert parse_repo_url("https://github.com/owner/repo.git") == ("owner", "repo", "HEAD")
    assert parse_repo_url("not a url") is None


def test_github_invalid_url_returns_400():
    r = client.post("/api/analyze/github", json={"url": "definitely not a url"})
    assert r.status_code == 400
