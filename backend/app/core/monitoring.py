"""
CodeGuardian AI - local prediction monitoring (Phase 7).

Appends one JSON line per model prediction to a local, git-ignored log:
timestamp, language, the probability the model produced, and how long
inference took. Never logs code content, filenames, finding text, or any
other user data - only a number and a latency, so this is safe to leave
on by default and safe to tail/aggregate to watch for prediction drift
(e.g. a sudden shift in the average predicted probability) or latency
regressions, without this app ever becoming a place user code is stored
outside the request it came in on.

Disable with CG_DISABLE_MONITORING=1 (tests do this by default via a
pytest fixture - see tests/conftest.py).
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

LOG_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "monitoring" / "predictions.jsonl"
_lock = threading.Lock()


def record_prediction(language: str, probability: float, latency_ms: float) -> None:
    if os.environ.get("CG_DISABLE_MONITORING"):
        return
    try:
        line = json.dumps({
            "ts": round(time.time(), 3),
            "language": language,
            "probability": round(float(probability), 4),
            "latency_ms": round(float(latency_ms), 3),
        })
        with _lock:
            LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            with open(LOG_PATH, "a") as f:
                f.write(line + "\n")
    except Exception:
        pass   # monitoring must never break a real request


def summarize(limit: int = 5000) -> dict:
    """Read back up to the last `limit` log lines and compute a quick
    distribution/latency summary - used by /api/health/ready's optional
    detail and by tests. Returns zeros (never raises) if nothing's been
    logged yet."""
    if not LOG_PATH.exists():
        return {"count": 0, "avg_probability": None, "avg_latency_ms": None, "by_language": {}}
    lines = LOG_PATH.read_text().splitlines()[-limit:]
    rows = []
    for line in lines:
        try:
            rows.append(json.loads(line))
        except Exception:
            continue
    if not rows:
        return {"count": 0, "avg_probability": None, "avg_latency_ms": None, "by_language": {}}

    by_lang: dict[str, list[dict]] = {}
    for r in rows:
        by_lang.setdefault(r.get("language", "unknown"), []).append(r)

    def _avg(key, items):
        vals = [i[key] for i in items if key in i]
        return round(sum(vals) / len(vals), 4) if vals else None

    return {
        "count": len(rows),
        "avg_probability": _avg("probability", rows),
        "avg_latency_ms": _avg("latency_ms", rows),
        "by_language": {
            lang: {"count": len(items), "avg_probability": _avg("probability", items),
                  "avg_latency_ms": _avg("latency_ms", items)}
            for lang, items in by_lang.items()
        },
    }
