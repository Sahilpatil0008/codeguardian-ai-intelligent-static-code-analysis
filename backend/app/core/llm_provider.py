"""
CodeGuardian AI - LLM provider abstraction.

The platform is NOT an LLM wrapper: analysis, repair and verification are
deterministic. An optional LLM enhances chat replies and completion when
configured via env:

    LLM_API_KEY   - API key (never hard-coded, never committed)
    LLM_BASE_URL  - any OpenAI-compatible endpoint
    LLM_MODEL     - model name (default gpt-4o-mini)

When absent every caller falls back to the deterministic engine - no fake
"AI" claims, no network calls.
"""
from __future__ import annotations

import os


def llm_available() -> bool:
    return bool(os.environ.get("LLM_API_KEY"))


def llm_config() -> dict:
    return {
        "base_url": os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1"),
        "model": os.environ.get("LLM_MODEL", "gpt-4o-mini"),
        "configured": llm_available(),
    }


def llm_chat(system: str, user: str, max_tokens: int = 400) -> str | None:
    """Optional enhancement hook. Returns None when not configured or on
    any failure - callers MUST have deterministic fallbacks."""
    if not llm_available():
        return None
    try:
        import json
        import urllib.request

        cfg = llm_config()
        req = urllib.request.Request(
            f"{cfg['base_url'].rstrip('/')}/chat/completions",
            data=json.dumps({
                "model": cfg["model"],
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": user}],
                "max_tokens": max_tokens,
                "temperature": 0.2,
            }).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {os.environ['LLM_API_KEY']}",
            },
        )
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.load(r)
        return data["choices"][0]["message"]["content"]
    except Exception:
        return None  # deterministic fallback always wins over a flaky LLM
