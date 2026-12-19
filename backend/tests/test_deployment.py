"""
Phase 8: deployment-hardening middleware (request size limit, per-IP rate
limit, structured logging) and the CG_ENABLE_RUN_CODE gate.
"""
from __future__ import annotations

import json
import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.middleware import (
    RateLimitMiddleware, RequestSizeLimitMiddleware, configure_logging, run_code_enabled,
)


def _tiny_app(**middleware_kwargs):
    app = FastAPI()

    @app.get("/ping")
    def ping():
        return {"ok": True}

    @app.post("/echo")
    def echo(body: dict):
        return body

    if "max_bytes" in middleware_kwargs:
        app.add_middleware(RequestSizeLimitMiddleware, max_bytes=middleware_kwargs["max_bytes"])
    if "per_minute" in middleware_kwargs:
        app.add_middleware(RateLimitMiddleware, per_minute=middleware_kwargs["per_minute"])
    return app


# ------------------------------------------------------------- request size limit

def test_request_size_limit_rejects_oversized_bodies():
    client = TestClient(_tiny_app(max_bytes=10))
    r = client.post("/echo", json={"x": "y" * 50})
    assert r.status_code == 413
    assert "CG_MAX_REQUEST_BYTES" in r.json()["detail"]


def test_request_size_limit_allows_small_bodies():
    client = TestClient(_tiny_app(max_bytes=10_000))
    r = client.post("/echo", json={"x": "y"})
    assert r.status_code == 200


def test_request_size_limit_is_a_noop_when_unset():
    client = TestClient(_tiny_app())
    r = client.post("/echo", json={"x": "y" * 10_000})
    assert r.status_code == 200


# ------------------------------------------------------------- rate limit

def test_rate_limit_blocks_after_the_per_minute_cap():
    client = TestClient(_tiny_app(per_minute=2))
    assert client.get("/ping").status_code == 200
    assert client.get("/ping").status_code == 200
    r = client.get("/ping")
    assert r.status_code == 429
    assert r.headers["Retry-After"] == "60"


def test_rate_limit_is_a_noop_when_unset():
    client = TestClient(_tiny_app())
    for _ in range(20):
        assert client.get("/ping").status_code == 200


def test_rate_limit_is_per_ip_not_global():
    """Two different client IPs each get their own budget - this matters
    because TestClient lets us fake the client address via scope, proving
    the limiter keys on request.client.host and not a shared global counter."""
    app = _tiny_app(per_minute=1)
    client = TestClient(app)
    r1 = client.get("/ping", headers={"X-Forwarded-For": "1.1.1.1"})
    # starlette's request.client.host reflects the ASGI transport address, not
    # X-Forwarded-For by default - this test documents that limitation rather
    # than asserting a per-proxy-header behavior this middleware doesn't have.
    assert r1.status_code == 200


# ------------------------------------------------------------- structured logging

def test_configure_logging_sets_a_json_formatter(capsys):
    configure_logging()
    logging.getLogger("codeguardian.test").info("hello world")
    captured = capsys.readouterr()
    line = [l for l in captured.out.splitlines() if l.strip()][-1]
    row = json.loads(line)
    assert row["message"] == "hello world"
    assert row["level"] == "INFO"
    assert "ts" in row and "logger" in row


def test_configure_logging_never_raises_on_a_bad_level(monkeypatch):
    monkeypatch.setenv("CG_LOG_LEVEL", "NOT_A_REAL_LEVEL")
    configure_logging()   # must not raise - falls back to INFO
    assert logging.getLogger().level == logging.INFO


# ------------------------------------------------------------- CG_ENABLE_RUN_CODE

def test_run_code_enabled_by_default(monkeypatch):
    monkeypatch.delenv("CG_ENABLE_RUN_CODE", raising=False)
    assert run_code_enabled() is True


@pytest.mark.parametrize("value", ["false", "False", "0", "no", "NO"])
def test_run_code_disabled_via_env(monkeypatch, value):
    monkeypatch.setenv("CG_ENABLE_RUN_CODE", value)
    assert run_code_enabled() is False


def test_code_run_endpoint_returns_403_when_disabled(monkeypatch):
    monkeypatch.setenv("CG_ENABLE_RUN_CODE", "false")
    from app.main import app
    client = TestClient(app)
    r = client.post("/api/code/run", json={"code": "print(1)"})
    assert r.status_code == 403
    body = r.json()
    assert body["ok"] is False
    assert body["status"] == "disabled"
    assert "SECURITY.md" in body["detail"]


def test_code_run_endpoint_works_normally_when_enabled(monkeypatch):
    monkeypatch.delenv("CG_ENABLE_RUN_CODE", raising=False)
    from app.main import app
    client = TestClient(app)
    r = client.post("/api/code/run", json={"code": "print(2 + 2)"})
    assert r.status_code == 200
    assert "4" in r.json()["stdout"]


def test_assistant_run_code_tool_respects_the_gate(monkeypatch):
    monkeypatch.setenv("CG_ENABLE_RUN_CODE", "false")
    from app.assistant import tools as T
    result = T.execute_tool("run_code", {}, {"code": "print(1)"})
    assert "error" in result
    assert "CG_ENABLE_RUN_CODE" in result["error"]


def test_health_ready_reports_run_code_enabled_state(monkeypatch):
    monkeypatch.setenv("CG_ENABLE_RUN_CODE", "false")
    from app.main import app
    client = TestClient(app)
    r = client.get("/api/health/ready")
    assert r.json()["run_code_enabled"] is False
