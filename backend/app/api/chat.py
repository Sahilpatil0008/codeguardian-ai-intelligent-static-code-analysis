"""
CodeGuardian AI - Assistant entry point (Phase 6).

Thin wrapper over the real agent (app/assistant/agent.py): builds the
turn's context and delegates. Kept as its own module (rather than having
routes.py import assistant.agent directly) so existing imports elsewhere
(`from .chat import respond as chat_respond`) don't need to change.
"""
from __future__ import annotations

from ..assistant.agent import run_agent


def respond(message: str, context: dict | None = None) -> dict:
    """context: {code, filename, report, selectedFinding, repo, fixAttempts}
    from the dashboard (all optional)."""
    return run_agent(message, context)
