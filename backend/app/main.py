"""CodeGuardian AI - FastAPI application entrypoint."""
from __future__ import annotations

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

from .api.routes import router

app = FastAPI(
    title="CodeGuardian AI",
    description="Intelligent static code analysis and bug prediction system",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)


@app.get("/")
def root():
    return {
        "service": "CodeGuardian AI",
        "docs": "/docs",
        "api": ["/api/analyze", "/api/samples", "/api/model/info", "/api/health", "/api/health/ready"],
    }
