"""
CodeGuardian AI - Python bug-prediction model training (synthetic data).

Trains a gradient-boosted ensemble on function-level AST features from a
self-supervised bug-injection corpus (see dataset.py) - NOT real-world
vulnerability data. This stays the production Python model only until a
real-data model (CVEfixes, see app/ml/data/prepare_cvefixes.py and
app/ml/train.py --lang python --dataset cvefixes, Phase 7b) is trained and
verified; until then every surface in this app labels Python's predictions
"synthetic bug-injection data", honestly.

Outputs (to app/models/python/<version>/):
  * xgb_model.json        - trained booster
  * metrics.json          - train/test metrics for the dashboard
  * feature_order.json    - canonical feature order used at inference
                             (must match core.feature_extractor.FEATURE_ORDER -
                             see tests/test_model_registry.py)
  * feature_importance.json
  * data_manifest.json, calibration.json, model_card.md

Run:
  python -m app.ml.train --lang python            # full run, writes python/v1_synthetic/
  python -m app.ml.train --lang python --smoke     # <60s, writes python/_smoke_test/, never touches production
"""
from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

import numpy as np
from sklearn.metrics import accuracy_score, precision_score, recall_score, f1_score, roc_auc_score, confusion_matrix
from sklearn.model_selection import train_test_split
import xgboost as xgb

from .dataset import build_dataset
from ..core.feature_extractor import FEATURE_ORDER

MODELS_DIR = Path(__file__).resolve().parent.parent / "models" / "python" / "v1_synthetic"
REPO_ROOT = Path(__file__).resolve().parents[3]


def get_feature_order(rows: list[dict] | None = None) -> list[str]:
    """Kept for backward compatibility (app/ml/compare.py imports this) -
    now just returns the canonical, code-checked order instead of deriving
    it at runtime from whatever rows happen to be in this training run."""
    return FEATURE_ORDER


def train(smoke: bool = False, seed: int = 42, verbose: bool = True) -> dict:
    t0 = time.time()
    # the synthetic generator's whole corpus already trains in under a
    # second (see training_seconds in metrics.json), so --smoke only needs
    # to redirect output, not shrink the corpus further
    rows, labels, meta = build_dataset(seed=seed)
    feature_order = FEATURE_ORDER
    X = np.array([[float(r.get(k, 0.0)) for k in feature_order] for r in rows])
    y = np.array(labels)

    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, random_state=seed, stratify=y)

    model = xgb.XGBClassifier(
        n_estimators=700,
        max_depth=6,
        learning_rate=0.05,
        subsample=0.85,
        colsample_bytree=0.85,
        min_child_weight=1,
        reg_lambda=0.8,
        eval_metric="logloss",
        random_state=seed,
    )
    model.fit(X_tr, y_tr)

    def _metrics(yy, pp, proba):
        return {
            "accuracy": round(float(accuracy_score(yy, pp)), 4),
            "precision": round(float(precision_score(yy, pp, zero_division=0)), 4),
            "recall": round(float(recall_score(yy, pp, zero_division=0)), 4),
            "f1": round(float(f1_score(yy, pp, zero_division=0)), 4),
            "auc": round(float(roc_auc_score(yy, proba)), 4),
            "confusion_matrix": confusion_matrix(yy, pp).tolist(),
            "samples": int(len(yy)),
        }

    test_metrics = _metrics(y_te, model.predict(X_te), model.predict_proba(X_te)[:, 1])
    train_metrics = _metrics(y_tr, model.predict(X_tr), model.predict_proba(X_tr)[:, 1])

    importance = model.feature_importances_
    ranked = sorted(zip(feature_order, importance.tolist()), key=lambda kv: -kv[1])
    feature_importance = [{"feature": k, "importance": round(v, 5)} for k, v in ranked[:20]]

    # --smoke is a pipeline sanity check (CI-friendly, <60s) - it must never
    # clobber the real, production model artifacts (same convention as train_c.py).
    out_dir = MODELS_DIR.parent / "_smoke_test" if smoke else MODELS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    model.save_model(str(out_dir / "xgb_model.json"))
    (out_dir / "feature_order.json").write_text(json.dumps(feature_order))
    (out_dir / "feature_importance.json").write_text(json.dumps(feature_importance, indent=2))

    report = {
        "model": "XGBoost (gradient boosted trees)",
        "model_file": "xgb_model.json",
        "task": "function-level bug prediction",
        "dataset": {
            "total": len(rows),
            "buggy": int(sum(labels)),
            "clean": int(len(labels) - sum(labels)),
            "generator": "self-supervised bug injection (see app/ml/dataset.py)",
        },
        "features": len(feature_order),
        "train": train_metrics,
        "test": test_metrics,
        "feature_importance": feature_importance,
        "training_seconds": round(time.time() - t0, 2),
        "smoke": smoke,
    }
    (out_dir / "metrics.json").write_text(json.dumps(report, indent=2))

    if not smoke:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT,
                                capture_output=True, text=True).stdout.strip() or None
        manifest = {
            "dataset_name": "self-supervised synthetic bug-injection corpus (not real-world vulnerability data)",
            "dataset_citation": None,
            "dataset_version": "generated at train time by app/ml/dataset.py",
            "licence": "n/a - generated from this repo's own seed functions",
            "source_urls": [],
            "prep_script": "app/ml/dataset.py (build_dataset)",
            "processed_file": None,
            "processed_file_sha256": None,
            "row_counts": {"total": len(rows), "buggy": int(sum(labels)),
                          "clean": int(len(labels) - sum(labels)),
                          "train": int(len(y_tr)), "test": int(len(y_te))},
            "split_method": "random stratified train_test_split (test_size=0.2) - NOT grouped, "
                           "because the synthetic generator has no project/repo concept to group by",
            "seed": seed,
            "code_commit_at_training": commit,
            "training_script": "app/ml/train_python.py",
            "training_command": "python -m app.ml.train --lang python",
        }
        (out_dir / "data_manifest.json").write_text(json.dumps(manifest, indent=2))
        calibration = {
            "method": "none - this model's raw XGBoost probabilities are shown uncalibrated",
            "note": f"Not calibrated. Train accuracy ({train_metrics['accuracy']}) vs test accuracy "
                   f"({test_metrics['accuracy']}) shows clear overfitting to the synthetic generator's "
                   f"own style, so calibrating it would imply a confidence guarantee this model cannot "
                   f"honestly give.",
        }
        (out_dir / "calibration.json").write_text(json.dumps(calibration, indent=2))
        try:
            from . import model_card
            model_card.write("python", out_dir.name)
        except Exception as e:
            print(f"(model_card generation skipped: {e})")

    if verbose:
        print(json.dumps({k: v for k, v in report.items() if k != "feature_importance"}, indent=2))
        print("top features:", [f["feature"] for f in feature_importance[:8]])
    return report


if __name__ == "__main__":
    train()
