"""
Phase 14: the LLM provider abstraction's own config resolution and
failure-mode guarantees - separate from test_assistant.py, which mocks
this module entirely to test the agent LOOP. These tests exercise
llm_provider.py directly (env parsing, provider aliasing, and the "never
crash, never hang" contract when the endpoint is unreachable).
"""
from __future__ import annotations

import os
import time
import tempfile

os.environ.setdefault("CG_DB_PATH", os.path.join(tempfile.mkdtemp(), "t.db"))

from app.core import llm_provider as LP  # noqa: E402


def test_llm_available_is_false_with_no_key(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    assert LP.llm_available() is False


def test_llm_available_is_true_with_any_placeholder_key(monkeypatch):
    """Ollama does not check LLM_API_KEY at all - any non-empty placeholder
    must count as "configured", same gate real cloud keys use."""
    monkeypatch.setenv("LLM_API_KEY", "ollama-local-no-key-needed")
    assert LP.llm_available() is True


def test_llm_config_resolves_ollama_provider_to_the_local_endpoint(monkeypatch):
    """Before this alias existed, LLM_PROVIDER=ollama fell through
    PROVIDER_BASE_URLS.get(...) to the OPENAI default (the dict only had
    "local", not "ollama") - silently pointing an Ollama setup at
    api.openai.com. Must resolve to localhost:11434/v1 instead."""
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    cfg = LP.llm_config()
    assert cfg["base_url"] == "http://localhost:11434/v1"
    assert cfg["provider"] == "ollama"


def test_llm_config_local_alias_still_resolves_the_same_endpoint(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "local")
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    assert LP.llm_config()["base_url"] == "http://localhost:11434/v1"


def test_llm_config_model_defaults_and_overrides(monkeypatch):
    monkeypatch.delenv("LLM_MODEL", raising=False)
    assert LP.llm_config()["model"] == "gpt-4o-mini"
    monkeypatch.setenv("LLM_MODEL", "qwen2.5:7b-instruct-q4_0")
    assert LP.llm_config()["model"] == "qwen2.5:7b-instruct-q4_0"


def test_llm_chat_with_tools_fails_fast_and_returns_none_when_nothing_listens(monkeypatch):
    """The core "never hang" guarantee: an unreachable endpoint (Ollama not
    running, wrong port, anything) must come back as None within a couple
    seconds via a plain connection error, never raise, and never block for
    anywhere near the request's own timeout budget."""
    monkeypatch.setenv("LLM_API_KEY", "placeholder")
    monkeypatch.setenv("LLM_BASE_URL", "http://localhost:1")  # nothing ever listens on port 1
    start = time.monotonic()
    result = LP.llm_chat_with_tools([{"role": "user", "content": "hi"}], [])
    elapsed = time.monotonic() - start
    assert result is None
    assert elapsed < 5, f"took {elapsed:.1f}s to fail - connection-refused should be near-instant"


def test_llm_chat_fails_fast_and_returns_none_when_nothing_listens(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "placeholder")
    monkeypatch.setenv("LLM_BASE_URL", "http://localhost:1")
    start = time.monotonic()
    result = LP.llm_chat("system", "user")
    elapsed = time.monotonic() - start
    assert result is None
    assert elapsed < 5
