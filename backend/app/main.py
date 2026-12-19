"""CodeGuardian AI - FastAPI application entrypoint."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Load env vars (GITHUB_TOKEN, LLM_API_KEY, ...) before anything reads them.
# Checks backend/.env first, then a project-root .env, so either location
# works; override=False means a real environment variable always wins over
# a .env file, matching normal dotenv convention.
_BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(_BACKEND_DIR / ".env")
load_dotenv(_BACKEND_DIR.parent / ".env")

from .core.middleware import RateLimitMiddleware, RequestSizeLimitMiddleware, configure_logging
from .api.routes import router

configure_logging()

app = FastAPI(
    title="CodeGuardian AI",
    description="Intelligent static code analysis and bug prediction system",
    version="1.0.0",
)

# CG_CORS_ORIGINS: comma-separated allowlist for production (e.g. the real
# frontend origin). Defaults to "*" so local dev / docker-compose work with
# zero config - set this explicitly before exposing the API publicly.
_cors_origins = os.environ.get("CG_CORS_ORIGINS", "*")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if _cors_origins == "*" else [o.strip() for o in _cors_origins.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_middleware(RequestSizeLimitMiddleware, max_bytes=int(os.environ.get("CG_MAX_REQUEST_BYTES", "0")) or None)
app.add_middleware(RateLimitMiddleware, per_minute=int(os.environ.get("CG_RATE_LIMIT_PER_MINUTE", "0")) or None)

app.include_router(router)


@app.get("/")
def root():
    return {
        "service": "CodeGuardian AI",
        "docs": "/docs",
        "api": ["/api/analyze", "/api/samples", "/api/model/info", "/api/health", "/api/health/ready"],
    }
