"""
Tests for the C/DiverseVul model pipeline (Part C): feature extraction,
per-language predictor routing, and the heuristic fallback when no C model
is loaded. Uses ONLY tiny inline fixtures - never downloads or reads the
real DiverseVul dataset.
"""
from __future__ import annotations

import json
import pickle

import numpy as np
import pytest
from sklearn.linear_model import LogisticRegression

import app.ml.predictor as predictor_mod
from app.analysis.pipeline import analyze_code
from app.core.feature_extractor_c import (
    FEATURE_ORDER, c_hotspots, extract_c_features_from_snippet,
)
from app.ml.predictor import Predictor

UNSAFE_SNIPPET = """
char *read_message(void) {
    char *buf = malloc(64);
    gets(buf);
    return buf;
}
"""

SAFE_SNIPPET = """
int add(int a, int b) {
    return a + b;
}
"""


# ------------------------------------------------------------- feature extraction

def test_extract_c_features_keys_match_feature_order():
    feats = extract_c_features_from_snippet(SAFE_SNIPPET)
    assert feats is not None
    assert set(feats.keys()) == set(FEATURE_ORDER)


def test_extract_c_features_detects_unsafe_and_memory_calls():
    feats = extract_c_features_from_snippet(UNSAFE_SNIPPET)
    assert feats["unsafe_calls"] == 1    # gets()
    assert feats["memory_calls"] == 1    # malloc()


def test_extract_c_features_clean_function_has_no_unsafe_calls():
    feats = extract_c_features_from_snippet(SAFE_SNIPPET)
    assert feats["unsafe_calls"] == 0
    assert feats["memory_calls"] == 0


def test_extract_c_features_returns_none_for_non_function_text():
    assert extract_c_features_from_snippet("int x = 1;") is None


def test_c_hotspots_uses_injected_predict_fn():
    from app.core.languages import PACKS
    result = PACKS["c"].parse(UNSAFE_SNIPPET)
    calls = []

    def fake_predict(feats):
        calls.append(feats)
        return 0.91

    hotspots = c_hotspots(result, fake_predict)
    assert len(hotspots) == 1
    assert hotspots[0]["name"] == "read_message()"
    assert hotspots[0]["probability"] == 0.91
    assert hotspots[0]["risk_level"] == "HIGH"
    assert any("unsafe" in r for r in hotspots[0]["reasons"])
    assert len(calls) == 1   # predict_fn called once per function


# ------------------------------------------------------------- predictor routing

def _write_fake_c_model(models_dir, predict_proba_value: float = 0.8):
    """A tiny, fast, deterministic fixture model - NOT trained on real data.
    Written into the registry's versioned layout (app/models/<lang>/<version>/)
    so the fixture exercises the exact same loading path production uses."""
    c_dir = models_dir / "c" / "v1"
    c_dir.mkdir(parents=True)
    (models_dir / "registry.json").write_text(json.dumps({
        "python": {"active": None, "versions": []},
        "c": {"active": "v1", "versions": ["v1"]},
        "javascript": {"active": None, "versions": []},
    }))

    X = np.zeros((4, len(FEATURE_ORDER)))
    y = np.array([0, 0, 1, 1])
    X[2:, 0] = 10.0   # separate the two classes on one feature
    clf = LogisticRegression().fit(X, y)

    with open(c_dir / "model.pkl", "wb") as fh:
        pickle.dump({"model": clf, "calibrated": clf}, fh)
    (c_dir / "feature_order.json").write_text(json.dumps(FEATURE_ORDER))
    (c_dir / "metrics.json").write_text(json.dumps({
        "model": "Fixture Logistic Regression",
        "model_file": "model.pkl",
        "threshold": 0.5,
        "dataset": {"total": 4, "vulnerable": 2, "clean": 2, "projects": 2,
                    "split_method": "grouped by project (never random per function)"},
        "test": {"accuracy": 1.0, "f1": 1.0, "roc_auc": 1.0, "samples": 4},
    }))
    return c_dir


@pytest.fixture
def fake_c_predictor(tmp_path, monkeypatch):
    _write_fake_c_model(tmp_path)
    monkeypatch.setattr(predictor_mod, "MODELS_DIR", tmp_path)
    return Predictor()


@pytest.fixture
def no_c_model_predictor(tmp_path, monkeypatch):
    """An empty MODELS_DIR (no registry.json at all) - simulates a fresh
    clone before training ever ran."""
    monkeypatch.setattr(predictor_mod, "MODELS_DIR", tmp_path)
    return Predictor()


def test_predictor_loads_fixture_c_model(fake_c_predictor):
    assert fake_c_predictor.c_available is True
    proba = fake_c_predictor.predict_c_function({k: 0.0 for k in FEATURE_ORDER})
    assert 0.0 <= proba <= 1.0


def test_predictor_c_unavailable_when_model_missing(no_c_model_predictor):
    assert no_c_model_predictor.c_available is False


def test_pipeline_routes_c_through_real_model_when_available(fake_c_predictor):
    report = analyze_code(UNSAFE_SNIPPET, "a.c", fake_c_predictor, "c")
    assert report["language"] == "c"
    assert report["model"]["available"] is True
    assert report["model"]["data_source"] == "DiverseVul (real open-source C/C++ vulnerability fix commits)"
    assert len(report["hotspots"]) == 1
    # calibrated-model confidence formula, not the flat 0.55 heuristic constant
    assert report["hotspots"][0]["model_confidence"] != 0.55


def test_pipeline_falls_back_to_heuristic_when_c_model_missing(no_c_model_predictor):
    report = analyze_code(UNSAFE_SNIPPET, "a.c", no_c_model_predictor, "c")
    assert report["language"] == "c"
    assert report["model"]["data_source"] is None
    assert "no trained model loaded" in report["model"]["name"]
    assert len(report["hotspots"]) == 1
    assert report["hotspots"][0]["model_confidence"] == 0.55   # unchanged heuristic path
    # the rule engine must still catch the unsafe gets() call regardless of the ML path
    assert any(f["rule_id"].startswith("C-") for f in report["findings"])


# ------------------------------------------------------------- API surface

def test_model_info_endpoint_exposes_languages_structure():
    from fastapi.testclient import TestClient
    from app.main import app
    client = TestClient(app)
    r = client.get("/api/model/info")
    assert r.status_code == 200
    body = r.json()
    assert "languages" in body
    assert "python" in body["languages"] and "c" in body["languages"]
    assert "synthetic bug-injection data" in body["languages"]["python"]["data_source"]
    assert isinstance(body["languages"]["c"]["available"], bool)


def test_model_info_candidate_versions_present_and_empty_until_registered():
    """Phase 7b: candidate_versions is additive and read-only - present on
    python/javascript cards, empty until registry.json actually lists a
    non-active version, and never changes what Predictor serves live."""
    from fastapi.testclient import TestClient
    from app.main import app
    client = TestClient(app)
    r = client.get("/api/model/info")
    body = r.json()
    assert "candidate_versions" in body["languages"]["python"]
    assert "candidate_versions" in body["languages"]["javascript"]
    assert isinstance(body["languages"]["python"]["candidate_versions"], list)


def test_candidate_versions_reads_registered_non_active_version_from_disk(tmp_path, monkeypatch):
    """Exercises the real routes._candidate_versions against a fixture
    registry + fixture model directory (via the monkeypatchable module-level
    MODELS_DIR), rather than re-implementing its logic in the test."""
    from app.api import routes

    lang_dir = tmp_path / "python" / "v1_fixture_candidate"
    lang_dir.mkdir(parents=True)
    (lang_dir / "metrics.json").write_text(json.dumps({
        "model": "XGBoost", "dataset": {"total": 10, "vulnerable": 4, "clean": 6},
        "test": {"roc_auc": 0.7},
    }))
    (lang_dir / "data_manifest.json").write_text(json.dumps({"dataset_name": "FixtureSet"}))

    monkeypatch.setattr(routes, "MODELS_DIR", tmp_path)
    monkeypatch.setattr(routes._predictor, "registry", {
        "python": {"active": "v1_synthetic", "versions": ["v1_synthetic", "v1_fixture_candidate"]}
    })

    out = routes._candidate_versions("python")

    assert len(out) == 1
    assert out[0]["version"] == "v1_fixture_candidate"
    assert out[0]["data_source"] == "FixtureSet"
    assert out[0]["metrics"]["test"]["roc_auc"] == 0.7
    assert out[0]["status"] == "candidate - real CVEfixes data, weaker than current fallback, not promoted"


def test_candidate_versions_excludes_the_active_version():
    """Real registry today (Phase 7b): python has v1_synthetic (active) AND
    v1_cvefixes (registered, pending review) - the active one must never
    appear in its own candidate list, since that list exists specifically
    to show what ISN'T being served yet."""
    from app.api import routes
    versions = [c["version"] for c in routes._candidate_versions("python")]
    active = routes._predictor.registry.get("python", {}).get("active")
    assert active not in versions
    assert "v1_cvefixes" in versions


def test_languages_endpoint_exposes_ml_available_field():
    from fastapi.testclient import TestClient
    from app.main import app
    client = TestClient(app)
    r = client.get("/api/languages")
    assert r.status_code == 200
    langs = {l["name"]: l for l in r.json()["languages"]}
    assert "ml_available" in langs["python"]
    assert "ml_available" in langs["c"]
    assert langs["javascript"]["ml_available"] is False
