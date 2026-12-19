"""
CodeGuardian AI - deployment-hardening middleware (Phase 8).

Three independent, environment-configured pieces, each a no-op if its env
var isn't set (so local dev behaves exactly as before unless you opt in):

  * RequestSizeLimitMiddleware - rejects oversized request bodies before
    they're ever parsed (CG_MAX_REQUEST_BYTES).
  * RateLimitMiddleware - a simple in-memory per-IP sliding window
    (CG_RATE_LIMIT_PER_MINUTE). Single-process only - a multi-worker or
    multi-instance deployment needs a shared store (Redis etc.) instead;
    documented as a known limitation in docs/DEPLOYMENT.md, not hidden.
  * configure_logging() - structured JSON logs to stdout, level from
    CG_LOG_LEVEL, so a container's log driver can ship/parse them.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import time
from collections import defaultdict, deque

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse


class RequestSizeLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, max_bytes: int | None = None):
        super().__init__(app)
        self.max_bytes = max_bytes

    async def dispatch(self, request: Request, call_next):
        if self.max_bytes:
            content_length = request.headers.get("content-length")
            if content_length is not None and int(content_length) > self.max_bytes:
                return JSONResponse(
                    status_code=413,
                    content={"detail": f"Request body exceeds the {self.max_bytes}-byte limit "
                                       f"(CG_MAX_REQUEST_BYTES)."},
                )
        return await call_next(request)


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Per-client-IP sliding window over a 60s bucket. In-memory only - fine
    for a single backend process (the deployment this app targets); a
    horizontally-scaled deployment needs a shared store instead."""

    def __init__(self, app, per_minute: int | None = None):
        super().__init__(app)
        self.per_minute = per_minute
        self._hits: dict[str, deque] = defaultdict(deque)

    async def dispatch(self, request: Request, call_next):
        if not self.per_minute:
            return await call_next(request)
        ip = request.client.host if request.client else "unknown"
        now = time.monotonic()
        window = self._hits[ip]
        while window and now - window[0] > 60:
            window.popleft()
        if len(window) >= self.per_minute:
            return JSONResponse(
                status_code=429,
                content={"detail": f"Rate limit exceeded ({self.per_minute} requests/minute per IP, "
                                   f"CG_RATE_LIMIT_PER_MINUTE). Retry shortly."},
                headers={"Retry-After": "60"},
            )
        window.append(now)
        return await call_next(request)


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": round(record.created, 3),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload)


def run_code_enabled() -> bool:
    """CG_ENABLE_RUN_CODE: defaults to enabled for local dev/demo use;
    production deployments should set this to false (see docs/SECURITY.md)
    unless Run Code is routed to a separately hardened container. Shared
    by both /api/code/run (routes.py) and the Assistant's run_code tool
    (assistant/tools.py), so disabling it can't be bypassed via chat."""
    return os.environ.get("CG_ENABLE_RUN_CODE", "true").strip().lower() not in ("false", "0", "no")


def configure_logging() -> None:
    """Structured JSON logs to stdout - call once, at process startup
    (app/main.py). Level from CG_LOG_LEVEL (default INFO); never raises on
    a bad value, falls back to INFO instead of crashing the process over a
    typo'd env var."""
    level_name = os.environ.get("CG_LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(_JsonFormatter())

    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
