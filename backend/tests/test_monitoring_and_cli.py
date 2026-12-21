"""
Phase 7: local prediction monitoring + the unified `python -m app.ml.train`
CLI dispatcher + /api/health/ready.
"""
from __future__ import annotations

import json
import os

import pytest

from app.core import monitoring


# ------------------------------------------------------------- monitoring

@pytest.fixture
def enabled_monitoring(tmp_path, monkeypatch):
    monkeypatch.delenv("CG_DISABLE_MONITORING", raising=False)
    monkeypatch.setattr(monitoring, "LOG_PATH", tmp_path / "predictions.jsonl")
    return tmp_path / "predictions.jsonl"


def test_record_prediction_writes_no_code_content(enabled_monitoring):
    monitoring.record_prediction("python", 0.73, 12.5)
    line = enabled_monitoring.read_text().strip()
    row = json.loads(line)
    assert row["language"] == "python"
    assert row["probability"] == 0.73
    assert row["latency_ms"] == 12.5
    # exactly these 4 keys - nothing resembling code/filename/finding text
    assert set(row.keys()) == {"ts", "language", "probability", "latency_ms"}


def test_record_prediction_disabled_by_default_in_tests(tmp_path, monkeypatch):
    # conftest.py sets CG_DISABLE_MONITORING=1 for the whole test session -
    # confirm that actually suppresses writes, using a path that would fail
    # loudly if something tried to write to it.
    monkeypatch.setattr(monitoring, "LOG_PATH", tmp_path / "should_not_exist" / "predictions.jsonl")
    monitoring.record_prediction("c", 0.5, 1.0)
    assert not (tmp_path / "should_not_exist").exists()


def test_record_prediction_never_raises_on_a_bad_path(monkeypatch):
    monkeypatch.delenv("CG_DISABLE_MONITORING", raising=False)
    monkeypatch.setattr(monitoring, "LOG_PATH", __file__ + "/not/writable/predictions.jsonl")
    monitoring.record_prediction("python", 0.5, 1.0)   # must not raise


def test_summarize_aggregates_by_language(enabled_monitoring):
    monitoring.record_prediction("python", 0.2, 10.0)
    monitoring.record_prediction("python", 0.8, 20.0)
    monitoring.record_prediction("c", 0.5, 5.0)
    summary = monitoring.summarize()
    assert summary["count"] == 3
    assert summary["by_language"]["python"]["count"] == 2
    assert summary["by_language"]["python"]["avg_probability"] == 0.5
    assert summary["by_language"]["c"]["count"] == 1


def test_summarize_with_no_log_yet(tmp_path, monkeypatch):
    monkeypatch.setattr(monitoring, "LOG_PATH", tmp_path / "nope.jsonl")
    summary = monitoring.summarize()
    assert summary == {"count": 0, "avg_probability": None, "avg_latency_ms": None, "by_language": {}}


def test_predict_batch_records_a_monitoring_entry(enabled_monitoring, monkeypatch):
    monkeypatch.delenv("CG_DISABLE_MONITORING", raising=False)
    from app.ml.predictor import Predictor
    p = Predictor()
    feats = {k: 1.0 for k in p.feature_order} if p.feature_order else {}
    p.predict_batch([feats] if feats else [{}])
    rows = [json.loads(l) for l in enabled_monitoring.read_text().splitlines()]
    assert any(r["language"] == "python" for r in rows)


# ------------------------------------------------------------- /api/health/ready

def test_health_ready_endpoint_reports_every_language():
    from fastapi.testclient import TestClient
    from app.main import app
    client = TestClient(app)
    r = client.get("/api/health/ready")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ready"
    assert set(body["models"].keys()) == {"python", "c", "javascript"}
    assert body["models"]["python"]["loaded"] is True
    assert body["models"]["javascript"]["fallback"] == "heuristic"
    assert "monitoring" in body


# ------------------------------------------------------------- CLI dispatcher

def test_train_cli_smoke_writes_to_a_separate_dir_not_production():
    from app.ml import train_python
    prod_metrics = train_python.MODELS_DIR / "metrics.json"
    before = prod_metrics.read_text() if prod_metrics.exists() else None

    report = train_python.train(smoke=True, verbose=False)

    assert report["smoke"] is True
    assert report["training_seconds"] < 60
    smoke_dir = train_python.MODELS_DIR.parent / "_smoke_test"
    assert (smoke_dir / "metrics.json").exists()
    # production data_manifest.json/model_card.md are only written on
    # non-smoke runs - a smoke run must not produce or touch them
    assert not (smoke_dir / "data_manifest.json").exists()
    after = prod_metrics.read_text() if prod_metrics.exists() else None
    assert after == before, "a --smoke run must never modify the production model artifacts"


def test_train_cli_rejects_javascript_until_data_exists(monkeypatch, tmp_path):
    """Forces the no-processed-parquet branch via PROCESSED_DIR - without
    this, train() now finds the real cvefixes_javascript.parquet (Phase 7b
    has since been trained for real) and actually retrains instead of
    raising, which isn't what this test is checking."""
    from app.ml import train_cvefixes
    monkeypatch.setattr(train_cvefixes, "PROCESSED_DIR", tmp_path)
    with pytest.raises(SystemExit, match="prepare_cvefixes"):
        train_cvefixes.train("javascript")


def test_train_c_smoke_uses_a_self_contained_fixture_when_no_parquet_present(monkeypatch):
    """The CI ml-smoke job has no downloaded DiverseVul parquet (it's
    git-ignored, large, and fetched by a separate script) - --smoke must
    still work end to end, from a from-scratch in-memory fixture, not
    require the real dataset to be present."""
    from app.ml import train_c
    monkeypatch.setattr(train_c, "OUT_PATH", train_c.OUT_PATH.parent / "does_not_exist.parquet")
    report = train_c.train(smoke=True, verbose=False)
    assert report["smoke"] is True
    assert report["training_seconds"] < 60
    assert report["dataset"]["total"] == 96
    assert report["dataset"]["vulnerable"] == report["dataset"]["clean"] == 48


def test_train_dispatcher_routes_by_lang(monkeypatch):
    """Patches the real train_c module's own `train` function in place
    (rather than swapping the sys.modules entry, which `from . import
    train_c` won't pick up once app.ml already has that attribute bound
    from an earlier import) - proves the dispatcher calls the right
    module with the right arguments, without actually training anything."""
    import sys
    import app.ml.train as dispatcher
    import app.ml.train_c as train_c_module

    calls = []
    monkeypatch.setattr(train_c_module, "train", lambda **kwargs: calls.append(kwargs))
    monkeypatch.setattr(sys, "argv", ["train.py", "--lang", "c", "--smoke", "--seed", "7"])
    dispatcher.main()
    assert calls and calls[0] == {"smoke": True, "cap": None, "seed": 7}
