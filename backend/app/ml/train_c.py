"""
CodeGuardian AI - C bug/vulnerability model training (real data: DiverseVul).

Protocol (grouped, leakage-safe):
  1. Load backend/data/processed/diversevul_c.parquet (see
     app/ml/data/prepare_diversevul.py) and extract AST features per function
     (app/core/feature_extractor_c.py).
  2. GROUP split by `project` (DiverseVul's real-world repo name) into
     train/val/test - never a random per-function split, so a function and
     any near-duplicate from the same project can't straddle train/test.
  3. Small hyperparameter grid per model, selected on VALIDATION ONLY (never
     touches test). Decision threshold also chosen on validation (max F1).
  4. The winning model (by validation F1) is calibrated (isotonic, fit on
     validation via a frozen/already-fitted estimator) and evaluated on
     TEST exactly once.
  5. Logistic Regression / Random Forest / XGBoost are all reported for the
     comparison table - not just the winner.

Honest framing: ~23k real functions from ~120 projects, ~13:1 class
imbalance, structural AST features only (no semantic/dataflow analysis).
Expect modest numbers - this is a defensible real-data baseline, not a
state-of-the-art vulnerability detector.

Usage:
  python -m app.ml.train_c                 # full run (a few minutes on a laptop CPU)
  python -m app.ml.train_c --smoke          # <60s pipeline smoke test, tiny sample
  python -m app.ml.train_c --cap 10000      # cap rows used for feature extraction/training
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.frozen import FrozenEstimator
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score, average_precision_score, brier_score_loss, confusion_matrix,
    f1_score, matthews_corrcoef, precision_score, recall_score, roc_auc_score,
)
import xgboost as xgb

from .data.prepare_diversevul import OUT_PATH
from ..core.feature_extractor_c import FEATURE_ORDER, extract_c_features_from_snippet

MODELS_DIR = Path(__file__).resolve().parent.parent / "models" / "c" / "v1"
SMOKE_SAMPLE = 500
DEFAULT_TRAIN_CAP = 20_000   # matches prepare_diversevul's default - states the real cap used


def _calibration_curve(y_true, proba, n_bins: int = 10) -> list[dict]:
    """Real bin-level reliability-diagram points: for each predicted-probability
    bucket, the mean predicted probability vs. the observed fraction of
    positives - what calibration.json's curve should actually contain (unlike
    the earlier c/v1 run, which only kept the summary Brier scores)."""
    import numpy as np
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    out = []
    y_true = np.asarray(y_true)
    proba = np.asarray(proba)
    for i in range(n_bins):
        lo, hi = edges[i], edges[i + 1]
        mask = (proba >= lo) & (proba < hi if i < n_bins - 1 else proba <= hi)
        if not mask.any():
            continue
        out.append({
            "bin_range": [round(float(lo), 2), round(float(hi), 2)],
            "mean_predicted": round(float(proba[mask].mean()), 4),
            "observed_frequency": round(float(y_true[mask].mean()), 4),
            "count": int(mask.sum()),
        })
    return out


def grouped_split(df: pd.DataFrame, seed: int = 42, train_frac: float = 0.70, val_frac: float = 0.15):
    """Greedy target-starved bucket allocation: whole PROJECTS assigned to
    whichever split is currently furthest below its target share. Keeps
    split sizes close to the target fractions despite very uneven project
    sizes (one project can have thousands of rows, most have a handful),
    while guaranteeing zero project ever straddles two splits."""
    rng = np.random.RandomState(seed)
    projects = df["project"].unique().tolist()
    rng.shuffle(projects)
    targets = {"train": train_frac, "val": val_frac, "test": 1 - train_frac - val_frac}
    sizes = df["project"].value_counts()
    counts = {"train": 0, "val": 0, "test": 0}
    total = len(df)
    assignment: dict[str, str] = {}
    for p in projects:
        n = int(sizes[p])
        bucket = min(counts, key=lambda b: counts[b] - targets[b] * total)
        assignment[p] = bucket
        counts[bucket] += n
    df = df.copy()
    df["split"] = df["project"].map(assignment)
    return df, counts


def _metrics(y_true, y_pred, y_proba) -> dict:
    return {
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
        "roc_auc": round(float(roc_auc_score(y_true, y_proba)), 4) if len(set(y_true)) > 1 else None,
        "pr_auc": round(float(average_precision_score(y_true, y_proba)), 4) if len(set(y_true)) > 1 else None,
        "mcc": round(float(matthews_corrcoef(y_true, y_pred)), 4),
        "brier": round(float(brier_score_loss(y_true, y_proba)), 4),
        "confusion_matrix": confusion_matrix(y_true, y_pred).tolist(),
        "samples": int(len(y_true)),
    }


def _best_threshold(y_val, proba_val) -> float:
    """Chosen on VALIDATION ONLY - maximizes F1 over a fixed grid."""
    best_t, best_f1 = 0.5, -1.0
    for t in np.arange(0.05, 0.96, 0.01):
        pred = (proba_val >= t).astype(int)
        f1 = f1_score(y_val, pred, zero_division=0)
        if f1 > best_f1:
            best_t, best_f1 = float(t), float(f1)
    return round(best_t, 2)


def _candidates(smoke: bool, scale_pos_weight: float):
    """(name, grid of param dicts) - grids are intentionally small: this is
    a baseline comparison, not an exhaustive search, and must stay fast."""
    if smoke:
        return [
            ("Logistic Regression", [{"C": 1.0}], lambda p: LogisticRegression(
                max_iter=1000, class_weight="balanced", **p)),
            ("Random Forest", [{"n_estimators": 100, "max_depth": 8}], lambda p: RandomForestClassifier(
                random_state=42, class_weight="balanced", **p)),
            ("XGBoost", [{"n_estimators": 150, "max_depth": 4}], lambda p: xgb.XGBClassifier(
                learning_rate=0.1, eval_metric="logloss", random_state=42,
                scale_pos_weight=scale_pos_weight, **p)),
        ]
    return [
        ("Logistic Regression", [{"C": 0.05}, {"C": 0.1}, {"C": 1.0}, {"C": 10.0}, {"C": 50.0}],
         lambda p: LogisticRegression(max_iter=2000, class_weight="balanced", **p)),
        ("Random Forest", [{"n_estimators": 300, "max_depth": 8}, {"n_estimators": 300, "max_depth": 14},
                          {"n_estimators": 600, "max_depth": 8}, {"n_estimators": 600, "max_depth": 14},
                          {"n_estimators": 600, "max_depth": 20}], lambda p: RandomForestClassifier(
            random_state=42, class_weight="balanced", n_jobs=-1, **p)),
        ("XGBoost", [{"n_estimators": 400, "max_depth": 4, "learning_rate": 0.1},
                    {"n_estimators": 700, "max_depth": 6, "learning_rate": 0.05},
                    {"n_estimators": 400, "max_depth": 6, "learning_rate": 0.1},
                    {"n_estimators": 700, "max_depth": 4, "learning_rate": 0.03},
                    {"n_estimators": 1000, "max_depth": 3, "learning_rate": 0.05}],
         lambda p: xgb.XGBClassifier(eval_metric="logloss", random_state=42,
                                     scale_pos_weight=scale_pos_weight,
                                     subsample=0.85, colsample_bytree=0.85, **p)),
    ]


def _tiny_smoke_fixture() -> pd.DataFrame:
    """A from-scratch, self-contained fixture (no download required) - what
    --smoke uses when the real DiverseVul parquet isn't present (e.g. in
    CI). This is the only thing that makes --smoke a true "never needs
    real data" pipeline sanity check; when the real parquet IS present,
    --smoke instead subsamples it (see below) for a closer-to-real check."""
    unsafe = [
        "char *f{i}(char *in) {{ char buf[16]; strcpy(buf, in); return buf; }}",
        "void g{i}(char *s) {{ char b[8]; gets(b); puts(s); }}",
        "int h{i}(char *fmt, char *v) {{ char b[32]; sprintf(b, fmt, v); return 0; }}",
    ]
    safe = [
        "int add{i}(int a, int b) {{ return a + b; }}",
        "int max{i}(int a, int b) {{ return a > b ? a : b; }}",
        "void noop{i}(void) {{ return; }}",
    ]
    # every project contains BOTH labels, so no matter how grouped_split
    # distributes whole projects across train/val/test, every split still
    # has both classes present (the real constraint this fixture exists to
    # satisfy - grouped_split can't be told to balance classes, only projects)
    # 8 projects x 12 rows (6 vulnerable + 6 clean each) = 96 rows total -
    # small enough to stay well under the smoke time budget, but large
    # enough that even a single project landing in val/test still gives
    # CalibratedClassifierCV's internal 5-fold CV >=5 members per class.
    rows = []
    i = 0
    for p in range(8):
        for k in range(12):
            project = f"fixture-project-{p}"
            if k % 2 == 0:
                func = unsafe[k % len(unsafe)].format(i=i)
                label = 1
            else:
                func = safe[k % len(safe)].format(i=i)
                label = 0
            rows.append({"func": func, "label": label, "project": project,
                        "commit_id": f"fixture{i}", "cwe": "CWE-0"})
            i += 1
    return pd.DataFrame(rows)


def train(smoke: bool = False, cap: int | None = None, seed: int = 42, verbose: bool = True) -> dict:
    t0 = time.time()
    if smoke and not OUT_PATH.exists():
        if verbose:
            print(f"{OUT_PATH} not found - using a tiny self-contained fixture for this smoke run "
                  f"(no download needed). Run app.ml.data.prepare_diversevul for a real --smoke subsample.")
        df = _tiny_smoke_fixture()
    elif not OUT_PATH.exists():
        raise SystemExit(f"{OUT_PATH} not found. Run: python -m app.ml.data.prepare_diversevul first.")
    else:
        df = pd.read_parquet(OUT_PATH)

    if smoke and len(df) > SMOKE_SAMPLE:
        df = df.sample(min(SMOKE_SAMPLE, len(df)), random_state=seed).reset_index(drop=True)
    elif cap and not smoke:
        df = df.sample(min(cap, len(df)), random_state=seed).reset_index(drop=True)

    if verbose:
        print(f"Loaded {len(df)} functions ({int(df['label'].sum())} vulnerable, "
              f"{int((df['label'] == 0).sum())} clean) from {df['project'].nunique()} projects")

    df, split_counts = grouped_split(df, seed=seed)
    if verbose:
        print(f"Grouped split by project: {split_counts}")

    if verbose:
        print("Extracting AST features ...")
    feats = [extract_c_features_from_snippet(f) for f in df["func"]]
    valid = [i for i, f in enumerate(feats) if f is not None]
    df = df.iloc[valid].reset_index(drop=True)
    feats = [feats[i] for i in valid]

    X = np.array([[float(f.get(k, 0.0)) for k in FEATURE_ORDER] for f in feats])
    y = df["label"].to_numpy()
    split = df["split"].to_numpy()

    X_tr, y_tr = X[split == "train"], y[split == "train"]
    X_val, y_val = X[split == "val"], y[split == "val"]
    X_te, y_te = X[split == "test"], y[split == "test"]

    if len(set(y_tr)) < 2 or len(set(y_val)) < 2 or len(set(y_te)) < 2:
        raise SystemExit("A split ended up with only one class present - increase --cap or adjust the "
                         "grouped split; grouping by project on a small sample can occasionally do this.")

    scale_pos_weight = float((y_tr == 0).sum() / max((y_tr == 1).sum(), 1))
    if verbose:
        print(f"train={len(y_tr)} val={len(y_val)} test={len(y_te)}  "
              f"scale_pos_weight(train)={scale_pos_weight:.2f}")

    # ---- hyperparameter selection on VALIDATION ONLY ----
    comparison = []
    best_overall = None   # (val_f1, name, model, proba_val)
    for name, grid, make_model in _candidates(smoke, scale_pos_weight):
        best_for_model = None
        for params in grid:
            model = make_model(params)
            model.fit(X_tr, y_tr)
            proba_val = model.predict_proba(X_val)[:, 1]
            thr = _best_threshold(y_val, proba_val)
            pred_val = (proba_val >= thr).astype(int)
            val_f1 = f1_score(y_val, pred_val, zero_division=0)
            if best_for_model is None or val_f1 > best_for_model[0]:
                best_for_model = (val_f1, params, model, proba_val, thr)
        val_f1, params, model, proba_val, thr = best_for_model
        val_metrics = _metrics(y_val, (proba_val >= thr).astype(int), proba_val)
        comparison.append({"model": name, "best_params": params, "threshold": thr, "validation": val_metrics})
        if best_overall is None or val_f1 > best_overall[0]:
            best_overall = (val_f1, name, model, thr, params)

    _, winner_name, winner_model, winner_thr, winner_params = best_overall
    if verbose:
        print(f"Winner (by validation F1): {winner_name} {winner_params} threshold={winner_thr}")

    # ---- calibrate on VALIDATION (the already-fitted model is frozen so
    #      calibration fits ONLY the isotonic map, never re-trains on
    #      validation data - and never touches test) ----
    calibrated = CalibratedClassifierCV(FrozenEstimator(winner_model), method="isotonic")
    calibrated.fit(X_val, y_val)

    # Isotonic calibration can drastically rescale probabilities, so a
    # threshold tuned on RAW scores (above) is meaningless on the calibrated
    # scale actually shipped for inference - re-pick it on calibrated
    # VALIDATION probabilities before ever looking at test.
    proba_val_cal = calibrated.predict_proba(X_val)[:, 1]
    winner_thr = _best_threshold(y_val, proba_val_cal)
    if verbose:
        print(f"Threshold re-picked on calibrated validation probabilities: {winner_thr}")

    # ---- touch TEST exactly once, with the final calibrated model+threshold ----
    proba_test_raw = winner_model.predict_proba(X_te)[:, 1]
    proba_test_cal = calibrated.predict_proba(X_te)[:, 1]
    pred_test = (proba_test_cal >= winner_thr).astype(int)
    test_metrics = _metrics(y_te, pred_test, proba_test_cal)
    test_metrics_uncalibrated_brier = round(float(brier_score_loss(y_te, proba_test_raw)), 4)

    # feature importance (tree models only - LR coefficients on unstandardized
    # features aren't a comparable importance measure, so left empty + noted)
    feature_importance = []
    feature_importance_note = None
    if hasattr(winner_model, "feature_importances_"):
        ranked = sorted(zip(FEATURE_ORDER, winner_model.feature_importances_.tolist()), key=lambda kv: -kv[1])
        feature_importance = [{"feature": k, "importance": round(v, 5)} for k, v in ranked]
    else:
        feature_importance_note = (f"{winner_name} has no feature_importances_-style ranking "
                                   f"comparable across unstandardized features; see the Random "
                                   f"Forest / XGBoost entries in validation_comparison instead.")

    # --smoke is a pipeline sanity check (CI-friendly, <60s on a tiny sample)
    # - it must never clobber the real, production model artifacts.
    out_dir = MODELS_DIR.parent / "_smoke_test" if smoke else MODELS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    if winner_name == "XGBoost":
        winner_model.save_model(str(out_dir / "xgb_model.json"))
        model_file = "xgb_model.json"
    else:
        import pickle
        with open(out_dir / "model.pkl", "wb") as fh:
            pickle.dump({"model": winner_model, "calibrated": calibrated}, fh)
        model_file = "model.pkl"
    (out_dir / "feature_order.json").write_text(json.dumps(FEATURE_ORDER))
    (out_dir / "feature_importance.json").write_text(json.dumps(feature_importance, indent=2))

    report = {
        "model": winner_name,
        "model_file": model_file,
        "best_params": winner_params,
        "threshold": winner_thr,
        "task": "function-level vulnerability prediction (C)",
        "dataset": {
            "source": "DiverseVul (Chen et al., RAID 2023) - real open-source C/C++ vulnerability "
                      "fix commits, filtered to C-parseable functions via tree-sitter-c",
            "licence_note": "No explicit licence from the original authors; used here for "
                            "non-commercial academic/educational purposes.",
            "total": len(y), "vulnerable": int(y.sum()), "clean": int(len(y) - y.sum()),
            "projects": int(df["project"].nunique()),
            "sample_cap": (SMOKE_SAMPLE if smoke else (cap or DEFAULT_TRAIN_CAP)),
            "split_method": "grouped by project (never random per function)",
            "split_sizes": {"train": int(len(y_tr)), "val": int(len(y_val)), "test": int(len(y_te))},
        },
        "features": len(FEATURE_ORDER),
        "validation_comparison": comparison,
        "test": test_metrics,
        "test_brier_before_calibration": test_metrics_uncalibrated_brier,
        "test_brier_after_calibration": test_metrics["brier"],
        "feature_importance": feature_importance,
        "feature_importance_note": feature_importance_note,
        "training_seconds": round(time.time() - t0, 2),
        "smoke": smoke,
    }
    (out_dir / "metrics.json").write_text(json.dumps(report, indent=2))

    calibration_report = {
        "method": "isotonic (sklearn CalibratedClassifierCV over a FrozenEstimator - the "
                  "already-fitted winning model is never refit, only the isotonic map is "
                  "fit, and only on the VALIDATION split, never on test)",
        "test_brier_before_calibration": test_metrics_uncalibrated_brier,
        "test_brier_after_calibration": test_metrics["brier"],
        "threshold_repicked_after_calibration": True,
        "test_reliability_curve": _calibration_curve(y_te, proba_test_cal),
    }
    (out_dir / "calibration.json").write_text(json.dumps(calibration_report, indent=2))

    if not smoke:
        import subprocess
        import sys
        manifest = {
            "dataset_name": "DiverseVul",
            "dataset_citation": "Chen et al., \"DiverseVul: A New Vulnerable Source Code Dataset "
                                "for Deep Learning Based Vulnerability Detection\", RAID 2023",
            "dataset_version": "unofficial HuggingFace mirror bstee615/diversevul",
            "licence": report["dataset"]["licence_note"],
            "source_urls": ["https://huggingface.co/datasets/bstee615/diversevul",
                           "https://github.com/wagner-group/diversevul"],
            "prep_script": "app/ml/data/prepare_diversevul.py",
            "processed_file": "data/processed/diversevul_c.parquet",
            "processed_file_sha256": hashlib.sha256(OUT_PATH.read_bytes()).hexdigest() if OUT_PATH.exists() else None,
            "row_counts": report["dataset"],
            "split_method": report["dataset"]["split_method"],
            "seed": seed,
            "code_commit_at_training": subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=Path(__file__).resolve().parents[3],
                capture_output=True, text=True).stdout.strip() or None,
            "training_script": "app/ml/train_c.py",
            "training_command": "python -m app.ml.train_c" + (f" --cap {cap}" if cap else ""),
        }
        (out_dir / "data_manifest.json").write_text(json.dumps(manifest, indent=2))
        try:
            from . import model_card
            model_card.write("c", out_dir.name)
        except Exception as e:
            print(f"(model_card generation skipped: {e})")

    if verbose:
        print(json.dumps({k: v for k, v in report.items() if k not in ("feature_importance", "validation_comparison")}, indent=2))
        print(f"\ndone in {report['training_seconds']}s")
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--smoke", action="store_true", help=f"Pipeline smoke test: {SMOKE_SAMPLE} samples, <60s.")
    ap.add_argument("--cap", type=int, default=None, help="Cap rows used for this training run (debug/speed).")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    train(smoke=args.smoke, cap=args.cap, seed=args.seed)


if __name__ == "__main__":
    main()
