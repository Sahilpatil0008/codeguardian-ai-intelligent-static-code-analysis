"""Phase 9: GET /api/fix/coverage - backs the Fix Center's honest
"no fix available" status, read live from the real fix registries."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from app.analysis.repair import PY_FIXES, JS_FIXES, C_FIXES

client = TestClient(app)


def test_fix_coverage_matches_the_real_registries():
    r = client.get("/api/fix/coverage")
    assert r.status_code == 200
    fixable = set(r.json()["fixable_rule_ids"])
    assert fixable == set(PY_FIXES) | set(JS_FIXES) | set(C_FIXES)


def test_fix_coverage_includes_known_fixable_rules():
    r = client.get("/api/fix/coverage")
    fixable = set(r.json()["fixable_rule_ids"])
    assert "CG-S101" in fixable   # eval/exec
    assert "C-S101" in fixable    # gets()


def test_fix_coverage_excludes_known_manual_only_rules():
    r = client.get("/api/fix/coverage")
    fixable = set(r.json()["fixable_rule_ids"])
    assert "CG-S109" not in fixable
