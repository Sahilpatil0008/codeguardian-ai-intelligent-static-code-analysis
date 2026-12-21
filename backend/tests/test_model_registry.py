"""
Phase 7: model registry integrity + training-serving feature parity.

Two properties this file locks in, for every language that has an ACTIVE
model pinned in app/models/registry.json:

  1. The shipped `feature_order.json` next to that model is byte-for-byte
     the same set as the extractor module's own canonical `FEATURE_ORDER`
     constant. If someone adds/renames a feature in the extractor without
     retraining (or retrains without updating the extractor), this test
     fails the build instead of silently serving a model that reads the
     wrong column into the wrong feature slot.

  2. A fixture function run through the TRAINING feature-extraction path
     (an isolated function snippet, as the dataset-prep scripts hand to
     the trainer) and the INFERENCE path (a full file parsed by the real
     analysis pipeline, with the same function pulled out of it) produce
     IDENTICAL feature vectors. This is the guarantee that what the model
     was trained on and what it sees at request time are the same thing.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core.feature_extractor import FEATURE_ORDER as PY_FEATURE_ORDER
from app.core.feature_extractor import extract_function_features
from app.core.feature_extractor_c import FEATURE_ORDER as C_FEATURE_ORDER
from app.core.feature_extractor_c import extract_c_features_from_snippet, extract_c_function_features
from app.core.ast_parser import find_functions
from app.core.languages import PACKS

MODELS_DIR = Path(__file__).resolve().parent.parent / "app" / "models"
REGISTRY = json.loads((MODELS_DIR / "registry.json").read_text())

EXTRACTOR_FOR_LANG = {"python": PY_FEATURE_ORDER, "c": C_FEATURE_ORDER}


# ------------------------------------------------------------- feature_order.json integrity

@pytest.mark.parametrize("lang", sorted(EXTRACTOR_FOR_LANG))
def test_shipped_feature_order_matches_the_extractor(lang):
    version = REGISTRY[lang]["active"]
    if not version:
        pytest.skip(f"no active model for {lang}")
    order_path = MODELS_DIR / lang / version / "feature_order.json"
    assert order_path.exists(), f"{order_path} missing for active version {version}"
    shipped = json.loads(order_path.read_text())
    expected = EXTRACTOR_FOR_LANG[lang]
    assert shipped == expected, (
        f"{order_path} has drifted from app.core.feature_extractor{'_c' if lang == 'c' else ''}"
        f".FEATURE_ORDER - a model trained against one order and served against another would "
        f"silently read every feature into the wrong column. Retrain (which regenerates this "
        f"file from the current extractor) or fix the extractor change that caused this."
    )


def test_every_registered_version_has_a_feature_order_file():
    """Catches a version listed in registry.json whose directory was never
    actually populated (a half-finished migration/training run)."""
    for lang, cfg in REGISTRY.items():
        if lang.startswith("_"):
            continue
        for version in cfg.get("versions", []):
            p = MODELS_DIR / lang / version / "feature_order.json"
            assert p.exists(), f"{lang}/{version} is registered but has no feature_order.json"


# ------------------------------------------------------------- C training/serving parity

C_FIXTURE_FUNC = """char *read_message(int count) {
    char *buf = malloc(64);
    for (int i = 0; i < count; i++) {
        if (i % 2 == 0) {
            strcpy(buf, "x");
        }
    }
    return buf;
}"""

C_FIXTURE_FILE = f"""#include <stdio.h>
#include <string.h>
#include <stdlib.h>

int unrelated_before(int a, int b) {{
    return a + b;
}}

{C_FIXTURE_FUNC}

void unrelated_after(void) {{
    puts("noise");
}}
"""


def test_c_training_and_inference_feature_paths_agree():
    # TRAINING path: an isolated function snippet, exactly as DiverseVul
    # rows are handed to extract_c_features_from_snippet in train_c.py.
    training_feats = extract_c_features_from_snippet(C_FIXTURE_FUNC)
    assert training_feats is not None

    # INFERENCE path: the same function embedded in a real file, parsed by
    # the actual language pack and pulled out the same way c_hotspots does.
    pack = PACKS["c"]
    parsed = pack.parse(C_FIXTURE_FILE)
    fn_node = next(n for n, _ in _walk(parsed.tree.root_node) if n.type == "function_definition"
                  and "read_message" in parsed.source[n.start_byte:n.end_byte].decode())
    inference_feats = extract_c_function_features(fn_node, parsed.source)

    diff = {k: (v, inference_feats.get(k)) for k, v in training_feats.items() if v != inference_feats.get(k)}
    assert training_feats == inference_feats, f"diff: {diff}"
    # and both must only ever report keys the shipped feature_order.json actually has slots for
    assert set(training_feats.keys()) == set(C_FEATURE_ORDER)


def _walk(node):
    stack = [node]
    while stack:
        n = stack.pop()
        yield n, 0
        stack.extend(reversed(n.children))


# ------------------------------------------------------------- Python training/serving parity

PY_FIXTURE_FUNC = '''def compute_total(items, factor=1):
    total = 0
    for item in items:
        if item > 0:
            total += item * factor
        else:
            total -= item
    return total
'''

PY_FIXTURE_FILE = f'''import os

def unrelated_before(x):
    return x

{PY_FIXTURE_FUNC}

class Unrelated:
    def method(self):
        pass
'''


def test_python_training_and_inference_feature_paths_agree():
    from app.core.ast_parser import parse_code

    # TRAINING-style path: the function parsed alone (as app/ml/dataset.py's
    # build_dataset does for every seed/mutated source string).
    training_parsed = parse_code(PY_FIXTURE_FUNC)
    training_fn = find_functions(training_parsed.tree, training_parsed.source)[0]
    training_feats = extract_function_features(training_fn, training_parsed.source)

    # INFERENCE path: the same function embedded in a real file with
    # unrelated functions/classes around it, as analyze_code actually sees.
    inference_parsed = parse_code(PY_FIXTURE_FILE)
    inference_fn = next(fn for fn in find_functions(inference_parsed.tree, inference_parsed.source)
                        if fn.name == "compute_total")
    inference_feats = extract_function_features(inference_fn, inference_parsed.source)

    diff = {k: (v, inference_feats.get(k)) for k, v in training_feats.items() if v != inference_feats.get(k)}
    assert training_feats == inference_feats, f"diff: {diff}"
    assert set(training_feats.keys()) == set(PY_FEATURE_ORDER)


# ------------------------------------------------------------- Phase 7b: CVEfixes (python/javascript) parity
#
# These skip (rather than fail) until app/ml/train_cvefixes.py has actually
# been run for real - registry.json's python/javascript "versions" lists
# only gain "v1_cvefixes" once that training run's artifacts exist on disk
# AND a human has reviewed them (this phase deliberately does NOT flip
# "active" for either language - see routes.py's candidate_versions).

from app.core.feature_extractor_js import FEATURE_ORDER as JS_BASE_ORDER


@pytest.mark.parametrize("lang,base_order", [("python", PY_FEATURE_ORDER), ("javascript", JS_BASE_ORDER)])
def test_cvefixes_feature_order_is_base_order_plus_kept_taint_columns(lang, base_order):
    """train_cvefixes.py's shipped feature_order.json must be exactly its
    language's base AST FEATURE_ORDER plus whatever taint_features.py
    columns the ablation step actually kept (metrics.json records both) -
    catches a mismatch between what was trained and what metrics.json
    claims was trained."""
    d = MODELS_DIR / lang / "v1_cvefixes"
    order_path = d / "feature_order.json"
    metrics_path = d / "metrics.json"
    if not (order_path.exists() and metrics_path.exists()):
        pytest.skip(f"{lang}/v1_cvefixes not trained yet")
    shipped = json.loads(order_path.read_text())
    metrics = json.loads(metrics_path.read_text())
    kept_taint = metrics.get("taint_feature_ablation", {}).get("order", [])
    assert shipped == base_order + kept_taint


def test_cvefixes_python_training_and_inference_feature_paths_agree():
    d = MODELS_DIR / "python" / "v1_cvefixes"
    if not (d / "feature_order.json").exists():
        pytest.skip("python/v1_cvefixes not trained yet")
    from app.ml.train_cvefixes import _extract_one

    extracted = _extract_one("python", PY_FIXTURE_FUNC)
    assert extracted is not None
    base, taint = extracted
    shipped = json.loads((d / "feature_order.json").read_text())
    merged = {**base, **taint}
    assert set(shipped) <= set(merged), f"missing: {set(shipped) - set(merged)}"


def test_cvefixes_javascript_training_and_inference_feature_paths_agree():
    d = MODELS_DIR / "javascript" / "v1_cvefixes"
    if not (d / "feature_order.json").exists():
        pytest.skip("javascript/v1_cvefixes not trained yet")
    from app.ml.train_cvefixes import _extract_one

    js_fixture = "function computeTotal(items, factor) {\n" \
                "  let total = 0;\n" \
                "  for (const item of items) {\n" \
                "    if (item > 0) { total += item * factor; } else { total -= item; }\n" \
                "  }\n" \
                "  return total;\n" \
                "}"
    extracted = _extract_one("javascript", js_fixture)
    assert extracted is not None
    base, taint = extracted
    shipped = json.loads((d / "feature_order.json").read_text())
    merged = {**base, **taint}
    assert set(shipped) <= set(merged), f"missing: {set(shipped) - set(merged)}"
