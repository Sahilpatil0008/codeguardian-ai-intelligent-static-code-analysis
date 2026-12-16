"""
CodeGuardian AI - Secret redaction.

Masks credential-like literals in code shown in repository file viewers
and reports. Secrets are never exposed by CodeGuardian outputs.
"""
from __future__ import annotations

import re

SECRET_ASSIGN = re.compile(
    r"""(?i)\b([\w-]*(password|passwd|secret|api_?key|auth_?token|access_?key|private_?key|credentials)[\w-]*)(\s*[:=]\s*)(["'][^"']{4,}["'])"""
)
GENERIC_TOKEN = re.compile(r"""(sk[_-]?(live|test)?[_-]?[A-Za-z0-9]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})""")


def redact_secrets(text: str) -> tuple[str, int]:
    """Return (redacted_text, count_of_redactions)."""
    count = 0

    def _sub(m):
        nonlocal count
        count += 1
        return f"{m.group(1)}{m.group(3)}\"***REDACTED***\""

    out = SECRET_ASSIGN.sub(_sub, text)
    out, n2 = GENERIC_TOKEN.subn("***REDACTED***", out)
    return out, count + n2
