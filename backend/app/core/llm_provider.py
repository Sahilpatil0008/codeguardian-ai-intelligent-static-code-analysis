"""
CodeGuardian AI - LLM provider abstraction.

The platform is NOT an LLM wrapper: analysis, repair and verification are
deterministic. An optional LLM can orchestrate the Assistant's real tools
(backend/app/assistant/tools.py) via OpenAI-compatible function/tool
calling when configured via env:

    LLM_PROVIDER  - "openai" | "groq" | "gemini" | "ollama" | "local" (picks
                    a preset base_url below); defaults to "openai". "ollama"
                    and "local" are the same preset (Ollama's own default
                    OpenAI-compatible port) - "ollama" is the clearer name,
                    "local" kept for back-compat with anything already set to it.
    LLM_BASE_URL  - explicit override of the base_url, for any other
                    OpenAI-compatible endpoint (takes priority over PROVIDER)
    LLM_API_KEY   - API key (never hard-coded, never committed). Ollama does
                    not check this at all - any non-empty placeholder string
                    works; it only needs to be non-empty because llm_available()
                    gates on its presence (the same gate used for real cloud
                    keys, so there is exactly one on/off switch, not two).
    LLM_MODEL     - model name (default gpt-4o-mini; e.g. qwen2.5:7b-instruct-q4_0
                    for Ollama - must match a model already pulled locally
                    via `ollama pull <name>`, this file never pulls one itself)

Phase 14 (Ollama): this is the SAME code path as any cloud provider - Ollama
just happens to be reachable on localhost with no real auth. Every call
still goes through the identical try/except-and-return-None shape below, so
"Ollama isn't running" is just another network failure: a connection-refused
error returns in milliseconds (not a hang), the caller gets None, and the
deterministic engine answers instead - the app never blocks on a local model
that isn't up.

When no key is configured, every caller falls back to the deterministic
engine - no fake "AI" claims, no network calls. The tool-calling
request/response shape below follows the published OpenAI Chat Completions
"tools" format, which Groq, a local Ollama/vLLM server, and Gemini's
OpenAI-compatibility endpoint all also implement - genuinely "plug in
later", not merely a plan to.
"""
from __future__ import annotations

import os

PROVIDER_BASE_URLS = {
    "openai": "https://api.openai.com/v1",
    "groq": "https://api.groq.com/openai/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "local": "http://localhost:11434/v1",    # Ollama's default OpenAI-compatible port
    "ollama": "http://localhost:11434/v1",   # explicit alias - "local" is kept for back-compat
}

LOCAL_PROVIDERS = {"local", "ollama"}


def llm_available() -> bool:
    return bool(os.environ.get("LLM_API_KEY"))


def llm_config() -> dict:
    provider = os.environ.get("LLM_PROVIDER", "openai").lower()
    base_url = os.environ.get("LLM_BASE_URL") or PROVIDER_BASE_URLS.get(provider, PROVIDER_BASE_URLS["openai"])
    return {
        "provider": provider,
        "base_url": base_url,
        "model": os.environ.get("LLM_MODEL", "gpt-4o-mini"),
        "configured": llm_available(),
    }


def llm_chat(system: str, user: str, max_tokens: int = 400) -> str | None:
    """Optional enhancement hook (no tool calling). Returns None when not
    configured or on any failure - callers MUST have deterministic
    fallbacks."""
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


def llm_chat_with_tools(messages: list[dict], tool_schemas: list[dict], max_tokens: int = 600) -> dict | None:
    """One request/response round trip of the OpenAI-compatible tool-calling
    protocol. The caller (assistant/agent.py) owns the LOOP - this function
    just sends the current message list + the tool schema and returns the
    assistant's reply message as a plain dict:

        {"role": "assistant", "content": str | None,
         "tool_calls": [{"id": str, "name": str, "arguments": dict}, ...]}

    Returns None on any failure (not configured, network error, malformed
    response) - the agent loop always falls back to the deterministic
    engine when this returns None, exactly like llm_chat() above."""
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
                "messages": messages,
                "tools": tool_schemas,
                "tool_choice": "auto",
                "max_tokens": max_tokens,
                "temperature": 0.2,
            }).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {os.environ['LLM_API_KEY']}",
            },
        )
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.load(r)
        msg = data["choices"][0]["message"]
        tool_calls = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function", {})
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except (json.JSONDecodeError, TypeError):
                args = {}   # malformed arguments from the model - treat as no args, never crash
            tool_calls.append({"id": tc.get("id"), "name": fn.get("name"), "arguments": args})
        return {"role": "assistant", "content": msg.get("content"), "tool_calls": tool_calls}
    except Exception:
        return None
