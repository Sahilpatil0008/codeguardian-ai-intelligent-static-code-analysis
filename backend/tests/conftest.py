import os

# Prediction monitoring (app/core/monitoring.py) writes to a local, shared
# log file - tests must never depend on, or pollute, that shared state.
os.environ.setdefault("CG_DISABLE_MONITORING", "1")

# Phase 14: tests must never depend on whatever LLM_* values happen to be in
# a developer's local backend/.env (e.g. a real Ollama config, so the
# Assistant actually works on their machine) - without this, the entire
# suite would silently start hitting a real local LLM and the "deterministic
# engine" acceptance tests would fail nondeterministically depending on what
# model answered. Set empty HERE, before app.main's load_dotenv() runs -
# dotenv's own "never override an already-set var" default then keeps the
# real .env values out of the test session entirely. Individual tests opt
# back into an LLM path via monkeypatch.setenv, which is test-scoped and
# never leaks to other tests.
for _llm_var in ("LLM_API_KEY", "LLM_PROVIDER", "LLM_MODEL", "LLM_BASE_URL"):
    os.environ.setdefault(_llm_var, "")
