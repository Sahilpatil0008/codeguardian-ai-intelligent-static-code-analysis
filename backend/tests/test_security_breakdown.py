"""Phase 9: per-type and per-CWE finding counts (summary.counts.by_type /
by_cwe) - backs the Security Command Center's CWE/severity breakdown
without the frontend needing to recount a possibly-truncated findings list."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

VULN_CODE = (
    "import pickle\n"
    'API_SECRET = "sk-abcdef123456"\n'
    "def get_user(cursor, user_id):\n"
    '    query = "SELECT * FROM users WHERE id = " + user_id\n'
    "    cursor.execute(query)\n"
    "    eval(user_id)\n"
    "    return pickle.loads(query)\n"
)


def test_counts_include_real_by_type_breakdown():
    r = client.post("/api/analyze", json={"code": VULN_CODE, "filename": "a.py"})
    counts = r.json()["summary"]["counts"]
    assert counts["by_type"]["security"] == counts["total"]
    assert sum(counts["by_type"].values()) == counts["total"]


def test_counts_include_real_by_cwe_breakdown():
    r = client.post("/api/analyze", json={"code": VULN_CODE, "filename": "a.py"})
    counts = r.json()["summary"]["counts"]
    assert "CWE-89" in counts["by_cwe"]    # SQL injection
    assert "CWE-502" in counts["by_cwe"]   # unsafe deserialization
    assert all(v >= 1 for v in counts["by_cwe"].values())


def test_clean_code_has_empty_breakdowns_not_missing_keys():
    r = client.post("/api/analyze", json={"code": "def add(a, b):\n    return a + b\n", "filename": "clean.py"})
    counts = r.json()["summary"]["counts"]
    assert counts["by_type"] == {}
    assert counts["by_cwe"] == {}
    assert counts["total"] == 0
