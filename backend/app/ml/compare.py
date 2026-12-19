"""
CodeGuardian AI - Model comparison experiment (research requirement).

Trains and evaluates three classifiers on the SAME feature matrix:
  - Logistic Regression (linear baseline)
  - Random Forest (bagged trees)
  - XGBoost (boosted trees - production model)

Reports Accuracy / Precision / Recall / F1 / ROC-AUC + confusion matrix
and 5-fold cross-validated AUC (accuracy alone is never used).

Run:  python -m app.ml.compare
Output: app/models/python/v1_synthetic/comparison.json  (+ markdown table to stdout)
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, confusion_matrix, f1_score,
                             precision_score, recall_score, roc_auc_score)
from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split
import xgboost as xgb

from .dataset import build_dataset
from .train_python import get_feature_order

MODELS_DIR = Path(__file__).resolve().parent.parent / "models" / "python" / "v1_synthetic"


def _metrics(name, model, X_tr, y_tr, X_te, y_te, skf) -> dict:
    model.fit(X_tr, y_tr)
    pred = model.predict(X_te)
    proba = (model.predict_proba(X_te)[:, 1]
             if hasattr(model, "predict_proba") else model.decision_function(X_te))
    cv_auc = cross_val_score(model, X_tr, y_tr, cv=skf, scoring="roc_auc", n_jobs=1)
    return {
        "model": name,
        "accuracy": round(float(accuracy_score(y_te, pred)), 4),
        "precision": round(float(precision_score(y_te, pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_te, pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_te, pred, zero_division=0)), 4),
        "roc_auc": round(float(roc_auc_score(y_te, proba)), 4),
        "cv_auc_mean": round(float(cv_auc.mean()), 4),
        "cv_auc_std": round(float(cv_auc.std()), 4),
        "confusion_matrix": confusion_matrix(y_te, pred).tolist(),
    }


def run_comparison() -> dict:
    rows, labels, _ = build_dataset()
    order = get_feature_order(rows)
    X = np.array([[float(r.get(k, 0.0)) for k in order] for r in rows])
    y = np.array(labels)
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y)
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)

    candidates = [
        ("Logistic Regression", LogisticRegression(max_iter=2000, C=0.5)),
        ("Random Forest", RandomForestClassifier(n_estimators=300, max_depth=8, random_state=42)),
        ("XGBoost", xgb.XGBClassifier(n_estimators=700, max_depth=6, learning_rate=0.05,
                                      subsample=0.85, colsample_bytree=0.85, min_child_weight=1,
                                      reg_lambda=0.8, eval_metric="logloss", random_state=42)),
    ]
    results = [_metrics(name, m, X_tr, y_tr, X_te, y_te, skf) for name, m in candidates]

    # dataset balance context (spec: report imbalance-aware metrics)
    report = {
        "experiment": "Bug prediction model comparison (function-level AST features)",
        "dataset": {"total": len(y), "buggy": int(y.sum()), "clean": int(len(y) - y.sum()),
                    "imbalance_ratio": round(float(y.sum() / max(len(y) - y.sum(), 1)), 3),
                    "features": len(order)},
        "protocol": "80/20 stratified split + 5-fold CV (roc_auc) on train partition",
        "results": results,
        "winner": max(results, key=lambda r: r["f1"])["model"],
        "note": "Metrics beyond accuracy are primary: F1 and ROC-AUC handle the class imbalance; "
                "confusion matrices included per model.",
    }
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    (MODELS_DIR / "comparison.json").write_text(json.dumps(report, indent=2))

    # markdown table for the project report
    md = ["| Model | Accuracy | Precision | Recall | F1 | ROC-AUC | CV-AUC |", "|---|---|---|---|---|---|---|"]
    for r in results:
        md.append(f"| {r['model']} | {r['accuracy']:.3f} | {r['precision']:.3f} | {r['recall']:.3f} "
                  f"| {r['f1']:.3f} | {r['roc_auc']:.3f} | {r['cv_auc_mean']:.3f}±{r['cv_auc_std']:.3f} |")
    report["markdown_table"] = "\n".join(md)
    (MODELS_DIR / "comparison.md").write_text(report["markdown_table"] + "\n")
    print(report["markdown_table"])
    print(f"\nwinner by F1: {report['winner']}")
    return report


if __name__ == "__main__":
    run_comparison()
