"""
CodeGuardian AI - XGBoost bug-prediction model training.

Trains a gradient-boosted ensemble on function-level AST features
(self-supervised bug-injection dataset, see dataset.py).

Outputs (to app/models/):
  * xgb_model.json        - trained booster
  * metrics.json          - train/test metrics for the dashboard
  * feature_order.json    - canonical feature order used at inference
  * feature_importance.json

Run:  python -m app.ml.train
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
from sklearn.metrics import accuracy_score, precision_score, recall_score, f1_score, roc_auc_score, confusion_matrix
from sklearn.model_selection import train_test_split
import xgboost as xgb

from .dataset import build_dataset

MODELS_DIR = Path(__file__).resolve().parent.parent / "models"
FEATURE_EXCLUDE = {"n_lines"}  # avoid overfitting to snippet length? keep it, actually useful. (kept minimal)


def get_feature_order(rows: list[dict]) -> list[str]:
    keys: list[str] = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    return sorted(keys)


def train(verbose: bool = True) -> dict:
    t0 = time.time()
    rows, labels, meta = build_dataset()
    feature_order = get_feature_order(rows)
    X = np.array([[float(r.get(k, 0.0)) for k in feature_order] for r in rows])
    y = np.array(labels)

    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y)

    model = xgb.XGBClassifier(
        n_estimators=700,
        max_depth=6,
        learning_rate=0.05,
        subsample=0.85,
        colsample_bytree=0.85,
        min_child_weight=1,
        reg_lambda=0.8,
        eval_metric="logloss",
        random_state=42,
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

    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    model.save_model(str(MODELS_DIR / "xgb_model.json"))
    (MODELS_DIR / "feature_order.json").write_text(json.dumps(feature_order))
    (MODELS_DIR / "feature_importance.json").write_text(json.dumps(feature_importance, indent=2))

    report = {
        "model": "XGBoost (gradient boosted trees)",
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
    }
    (MODELS_DIR / "metrics.json").write_text(json.dumps(report, indent=2))

    if verbose:
        print(json.dumps({k: v for k, v in report.items() if k != "feature_importance"}, indent=2))
        print("top features:", [f["feature"] for f in feature_importance[:8]])
    return report


if __name__ == "__main__":
    train()
