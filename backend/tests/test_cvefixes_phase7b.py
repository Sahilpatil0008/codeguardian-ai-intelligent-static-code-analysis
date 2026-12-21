"""
Phase 7b: taint-style feature extraction, the new JS AST feature extractor,
and the CVEfixes trainer's fast --smoke path (self-contained fixtures -
never the real multi-GB CVEfixes dataset).
"""
from __future__ import annotations

import pytest

from app.core.ast_parser import parse_code, find_functions
from app.core.feature_extractor_js import (
    FEATURE_ORDER as JS_FEATURE_ORDER,
    extract_js_function_features,
    extract_js_features_from_snippet,
    parse_snippet_function,
)
from app.core.languages import PACKS
from app.core.taint_features import (
    TAINT_FEATURE_ORDER, extract_python_taint_features, extract_js_taint_features,
)
from app.ml.data.prepare_cvefixes import _before_change


# ------------------------------------------------------------- prepare_cvefixes.py: before_change coercion
#
# Regression test for a real bug: sqlite3's Python adapter returns a TEXT-
# affinity column as a str, and `1 if "0" else 0` is always 1 because a
# non-empty string is truthy - this silently labelled 100% of CVEfixes
# before/after-twin rows as vulnerable (confirmed against the real
# extracted parquet for both languages before the fix landed).

@pytest.mark.parametrize("val,expected", [
    (1, True), (0, False),
    (1.0, True), (0.0, False),
    ("1", True), ("0", False),           # the exact bug: "0" must NOT be truthy
    ("true", True), ("false", False),
    ("True", True), ("False", False),
    (True, True), (False, False),
    (None, False),
])
def test_before_change_coerces_sqlite_text_affinity_values_correctly(val, expected):
    assert _before_change(val) is expected


# ------------------------------------------------------------- taint_features.py

def test_python_taint_features_detect_sink_param_and_concat():
    parsed = parse_code(
        "def f(a, b):\n"
        "    if a > b:\n"
        "        eval(a + 'x')\n"
        "        os.system('cmd ' + b)\n"
        "        n = int(input('p'))\n"
        "    return a\n"
    )
    fn = find_functions(parsed.tree, parsed.source)[0]
    feats = extract_python_taint_features(fn.node, parsed.source)
    assert set(feats.keys()) == set(TAINT_FEATURE_ORDER)
    assert feats["dangerous_sink_calls"] == 2       # eval + os.system
    assert feats["param_reaches_sink"] == 1          # both a and b reach a sink
    assert feats["string_concat_into_call"] == 2
    assert feats["input_to_conversion"] == 1


def test_python_taint_features_zero_on_safe_function():
    parsed = parse_code("def add(a, b):\n    return a + b\n")
    fn = find_functions(parsed.tree, parsed.source)[0]
    feats = extract_python_taint_features(fn.node, parsed.source)
    assert feats == {k: 0 for k in TAINT_FEATURE_ORDER}


def test_js_taint_features_detect_eval_new_function_and_concat():
    found = parse_snippet_function(
        "function f(a, b) {\n"
        "  eval(a + 'x');\n"
        "  new Function(b);\n"
        "  foo('cmd ' + a);\n"
        "}\n"
    )
    assert found is not None
    fn_node, source = found
    feats = extract_js_taint_features(fn_node, source)
    assert set(feats.keys()) == set(TAINT_FEATURE_ORDER)
    assert feats["dangerous_sink_calls"] == 2       # eval + new Function
    assert feats["param_reaches_sink"] == 1
    assert feats["string_concat_into_call"] == 2
    assert feats["input_to_conversion"] == 0        # python-only signal


# ------------------------------------------------------------- feature_extractor_js.py

def test_js_extractor_handles_plain_function_declaration():
    feats = extract_js_features_from_snippet(
        "function f(a, b) {\n"
        "  if (a > b && b) { return a + b; }\n"
        "  for (let i = 0; i < 10; i++) { console.log(i); }\n"
        "}\n"
    )
    assert feats is not None
    assert set(feats.keys()) == set(JS_FEATURE_ORDER)
    assert feats["n_params"] == 2
    assert feats["n_branches"] == 1
    assert feats["n_loops"] == 1


def test_js_extractor_handles_bare_class_method_via_wrapper_fallback():
    """CVEfixes rows for class methods are extracted straight from the
    class body's source span (`foo(a, b) { ... }`, no leading `function`) -
    not valid as a standalone top-level statement. extract_js_features_from_snippet
    must recover this via its class-wrapper fallback rather than returning None."""
    feats = extract_js_features_from_snippet(
        "method(a, b) {\n"
        "  try { return a / b; } catch (e) { return 0; }\n"
        "}\n"
    )
    assert feats is not None
    assert feats["n_params"] == 2
    assert feats["n_try_catch"] == 1


def test_js_extractor_returns_none_for_non_function_snippet():
    assert extract_js_features_from_snippet("const x = 1;\nconst y = 2;\n") is None


def test_js_training_and_inference_feature_paths_agree():
    """Same guarantee as the Python/C parity tests in test_model_registry.py:
    a function parsed ALONE (the training path, as CVEfixes rows are handed
    to extract_js_features_from_snippet) and the SAME function embedded in a
    real file (the inference-shaped path) must produce identical features."""
    FIXTURE_FUNC = (
        "function computeTotal(items, factor) {\n"
        "  let total = 0;\n"
        "  for (const item of items) {\n"
        "    if (item > 0) { total += item * factor; } else { total -= item; }\n"
        "  }\n"
        "  return total;\n"
        "}"
    )
    training_feats = extract_js_features_from_snippet(FIXTURE_FUNC)
    assert training_feats is not None

    FIXTURE_FILE = f"""function unrelatedBefore(x) {{ return x; }}

{FIXTURE_FUNC}

function unrelatedAfter() {{ return 0; }}
"""
    pack = PACKS["javascript"]
    parsed = pack.parse(FIXTURE_FILE)
    from app.core.ast_parser import walk
    fn_node = next(n for n, _ in walk(parsed.tree.root_node)
                   if n.type == "function_declaration" and "computeTotal" in parsed.source[n.start_byte:n.end_byte].decode())
    inference_feats = extract_js_function_features(fn_node, parsed.source)

    diff = {k: (v, inference_feats.get(k)) for k, v in training_feats.items() if v != inference_feats.get(k)}
    assert training_feats == inference_feats, f"diff: {diff}"
    assert set(training_feats.keys()) == set(JS_FEATURE_ORDER)


# ------------------------------------------------------------- train_cvefixes.py --smoke

def test_train_cvefixes_smoke_python_self_contained_fixture(monkeypatch, tmp_path):
    """Forces the no-real-parquet branch via PROCESSED_DIR, same pattern as
    train_c's analogous test - without this, --smoke instead subsamples
    whatever real cvefixes_python.parquet happens to be on disk in this
    working directory (by design, see train_cvefixes.train's docstring),
    which would make this test's exact row counts depend on dev-machine
    state rather than being deterministic."""
    from app.ml import train_cvefixes
    monkeypatch.setattr(train_cvefixes, "PROCESSED_DIR", tmp_path)
    report = train_cvefixes.train("python", smoke=True, verbose=False)
    assert report["smoke"] is True
    assert report["training_seconds"] < 60
    assert report["dataset"]["total"] == 180
    assert report["dataset"]["vulnerable"] == report["dataset"]["clean"] == 90
    assert report["paired_accuracy"]["pairs_evaluated"] > 0
    smoke_dir = train_cvefixes.MODELS_DIR / "python" / "_smoke_test"
    assert (smoke_dir / "metrics.json").exists()
    assert not (smoke_dir / "data_manifest.json").exists()


def test_train_cvefixes_smoke_javascript_self_contained_fixture(monkeypatch, tmp_path):
    from app.ml import train_cvefixes
    monkeypatch.setattr(train_cvefixes, "PROCESSED_DIR", tmp_path)
    report = train_cvefixes.train("javascript", smoke=True, verbose=False)
    assert report["smoke"] is True
    assert report["training_seconds"] < 60
    assert report["paired_accuracy"]["pairs_evaluated"] > 0
    smoke_dir = train_cvefixes.MODELS_DIR / "javascript" / "_smoke_test"
    assert (smoke_dir / "metrics.json").exists()
    assert not (smoke_dir / "data_manifest.json").exists()


def test_train_cvefixes_smoke_never_touches_production_artifacts():
    from app.ml import train_cvefixes
    prod = train_cvefixes.MODELS_DIR / "python" / "v1_cvefixes" / "metrics.json"
    before = prod.read_text() if prod.exists() else None
    train_cvefixes.train("python", smoke=True, verbose=False)
    after = prod.read_text() if prod.exists() else None
    assert after == before, "a --smoke run must never modify the production (v1_cvefixes) model artifacts"


def test_train_cvefixes_rejects_unknown_language():
    from app.ml import train_cvefixes
    with pytest.raises(SystemExit):
        train_cvefixes.train("c")
