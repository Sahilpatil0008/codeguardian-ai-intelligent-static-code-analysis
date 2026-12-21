"""
CodeGuardian AI - Python/JavaScript bug-prediction model training on real
data (CVEfixes). Phase 7b.

Shares its evaluation protocol with app/ml/train_c.py (grouped split,
hyperparameter selection on validation only, isotonic calibration fit on
validation only, threshold re-picked after calibration, test touched
exactly once, LR/RF/XGBoost comparison table) and reuses its metric/
calibration-curve/threshold helpers directly. Two protocol differences,
both required by this phase's spec:

  1. SPLIT METHOD: grouped by project AND chronological, in one split -
     projects are sorted by their earliest CVE fix commit date, then
     whole projects are assigned train (oldest) -> val -> test (newest)
     in that order until each bucket's target share is full. This is
     stricter than train_c.py's random-shuffle grouped_split: it not only
     guarantees no project straddles two splits, it also means every test
     project's vulnerabilities were fixed AFTER every train project's -
     the realistic "did this generalize to code/CVEs from later" test,
     not just "did it generalize to a different repo".

  2. TAINT FEATURE ABLATION: app/core/taint_features.py's 4 structural
     taint-style columns are offered as candidates on top of each
     language's base AST features. Each one is kept only if adding it
     ALONE to the base feature set improves validation PR-AUC over the
     base-only baseline (a cheap one-pass forward selection, not an
     exhaustive search) - see `_ablate_taint_features`. Kept/dropped
     features and why are recorded in metrics.json and surface in the
     generated model_card.md.

Also computes PAIRED ACCURACY on the test split: for every CVEfixes
before/after twin pair (same file_change_id + method_name, one row
label=1, one label=0), does the model score the vulnerable half above its
own fixed twin? This is reported separately from the headline metrics,
never folded into them.

Requires `backend/data/processed/cvefixes_<lang>.parquet`
(app/ml/data/prepare_cvefixes.py) to exist first. Raises rather than
silently training on nothing or falling back to synthetic data.

Usage:
  python -m app.ml.train_cvefixes --lang python
  python -m app.ml.train_cvefixes --lang javascript
  python -m app.ml.train_cvefixes --lang python --smoke   # <60s, self-contained fixture
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.frozen import FrozenEstimator
from sklearn.metrics import average_precision_score, f1_score

from .train_c import _best_threshold, _calibration_curve, _candidates, _metrics
from ..core.ast_parser import parse_code, find_functions
from ..core.feature_extractor import extract_function_features
from ..core.feature_extractor import FEATURE_ORDER as PY_BASE_ORDER
from ..core.feature_extractor_js import parse_snippet_function, extract_js_function_features
from ..core.feature_extractor_js import FEATURE_ORDER as JS_BASE_ORDER
from ..core.taint_features import (
    TAINT_FEATURE_ORDER, extract_python_taint_features, extract_js_taint_features,
)

PROCESSED_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "processed"
MODELS_DIR = Path(__file__).resolve().parent.parent / "models"
SMOKE_SAMPLE = 500

BASE_ORDER = {"python": PY_BASE_ORDER, "javascript": JS_BASE_ORDER}


# ------------------------------------------------------------- feature extraction per row

def _extract_one(lang: str, func_text: str) -> tuple[dict, dict] | None:
    """-> (base_features, taint_features) for one function string, or None
    if the snippet doesn't parse into a recognisable function (dropped by
    the caller, same policy as train_c.py/extract_c_features_from_snippet)."""
    if lang == "python":
        try:
            parsed = parse_code(func_text)
            fns = find_functions(parsed.tree, parsed.source)
        except Exception:
            return None
        if not fns:
            return None
        fn = fns[0]
        base = extract_function_features(fn, parsed.source)
        taint = extract_python_taint_features(fn.node, parsed.source)
        return base, taint
    else:
        found = parse_snippet_function(func_text)
        if found is None:
            return None
        fn_node, source = found
        base = extract_js_function_features(fn_node, source)
        taint = extract_js_taint_features(fn_node, source)
        return base, taint


# ------------------------------------------------------------- split: grouped + chronological

def grouped_chronological_split(df: pd.DataFrame, train_frac: float = 0.70, val_frac: float = 0.15):
    """Whole PROJECTS assigned train -> val -> test in ascending order of
    each project's earliest author_date, forward-filling each bucket to its
    target share before moving to the next. Guarantees (a) no project
    straddles two splits and (b) every val project is chronologically >=
    every train project, every test project >= every val project."""
    proj_date = df.groupby("project")["author_date"].min().sort_values()
    projects = proj_date.index.tolist()
    targets = {"train": train_frac, "val": val_frac, "test": 1 - train_frac - val_frac}
    sizes = df["project"].value_counts()
    counts = {"train": 0, "val": 0, "test": 0}
    total = len(df)
    order = ["train", "val", "test"]
    assignment: dict[str, str] = {}
    for p in projects:
        n = int(sizes[p])
        bucket = "test"
        for b in order:
            if counts[b] < targets[b] * total:
                bucket = b
                break
        assignment[p] = bucket
        counts[bucket] += n
    out = df.copy()
    out["split"] = out["project"].map(assignment)
    date_ranges = {
        b: (str(proj_date[[p for p in projects if assignment[p] == b]].min()) if counts[b] else None,
            str(proj_date[[p for p in projects if assignment[p] == b]].max()) if counts[b] else None)
        for b in order
    }
    return out, counts, date_ranges


# ------------------------------------------------------------- paired accuracy

def _paired_accuracy(df_test: pd.DataFrame, proba_test: np.ndarray) -> dict:
    """Among test-split before/after twins (source == 'before_after_twin',
    grouped by file_change_id + method_name), what fraction of pairs score
    the vulnerable (label=1) half above its own clean (label=0) twin?"""
    d = df_test.copy()
    d["_proba"] = proba_test
    twins = d[d["source"] == "before_after_twin"]
    pairs_checked = 0
    pairs_correct = 0
    for _, g in twins.groupby(["file_change_id", "method_name"]):
        vuln = g[g["label"] == 1]["_proba"]
        clean = g[g["label"] == 0]["_proba"]
        if len(vuln) == 0 or len(clean) == 0:
            continue
        pairs_checked += 1
        if vuln.max() > clean.max():
            pairs_correct += 1
    return {
        "pairs_evaluated": pairs_checked,
        "paired_accuracy": round(pairs_correct / pairs_checked, 4) if pairs_checked else None,
    }


# ------------------------------------------------------------- taint-feature ablation

def _quick_pr_auc(X_tr, y_tr, X_val, y_val, scale_pos_weight: float) -> float:
    import xgboost as xgb
    model = xgb.XGBClassifier(
        n_estimators=300, max_depth=5, learning_rate=0.1, eval_metric="logloss",
        random_state=42, scale_pos_weight=scale_pos_weight,
    )
    model.fit(X_tr, y_tr)
    proba = model.predict_proba(X_val)[:, 1]
    return float(average_precision_score(y_val, proba))


def _ablate_taint_features(base_feats_tr, taint_feats_tr, y_tr, base_feats_val, taint_feats_val, y_val,
                            base_order: list[str], scale_pos_weight: float, verbose: bool) -> dict:
    """One-pass forward selection: each taint column is kept only if adding
    it ALONE to the base feature set beats the base-only validation PR-AUC.
    Returns {"order": [...kept columns, in TAINT_FEATURE_ORDER's order...],
    "baseline_pr_auc": ..., "candidates": [{feature, pr_auc, kept}, ...]}."""
    X_base_tr = np.array([[f[k] for k in base_order] for f in base_feats_tr])
    X_base_val = np.array([[f[k] for k in base_order] for f in base_feats_val])
    baseline = _quick_pr_auc(X_base_tr, y_tr, X_base_val, y_val, scale_pos_weight)
    if verbose:
        print(f"  taint ablation baseline (base features only) val PR-AUC = {baseline:.4f}")

    candidates = []
    kept = []
    for col in TAINT_FEATURE_ORDER:
        X_tr_plus = np.hstack([X_base_tr, np.array([[f[col]] for f in taint_feats_tr])])
        X_val_plus = np.hstack([X_base_val, np.array([[f[col]] for f in taint_feats_val])])
        try:
            pr_auc = _quick_pr_auc(X_tr_plus, y_tr, X_val_plus, y_val, scale_pos_weight)
        except Exception as e:
            if verbose:
                print(f"  taint feature {col}: ablation fit failed ({e}), dropping")
            candidates.append({"feature": col, "pr_auc": None, "kept": False, "error": str(e)})
            continue
        is_kept = pr_auc > baseline
        candidates.append({"feature": col, "pr_auc": round(pr_auc, 4), "kept": is_kept})
        if verbose:
            print(f"  taint feature {col}: val PR-AUC {pr_auc:.4f} "
                  f"({'KEPT' if is_kept else 'dropped'}, baseline {baseline:.4f})")
        if is_kept:
            kept.append(col)

    return {"baseline_pr_auc": round(baseline, 4), "candidates": candidates, "order": kept}


# ------------------------------------------------------------- smoke fixture

def _tiny_smoke_fixture(lang: str) -> pd.DataFrame:
    """From-scratch, self-contained fixture - what --smoke uses when the
    real CVEfixes parquet isn't present (e.g. in CI). Every project
    contains both labels (so grouped_chronological_split can't produce a
    single-class split), and includes matched before/after twin pairs
    (same file_change_id + method_name) so paired-accuracy has something
    to evaluate even on 8 tiny projects."""
    if lang == "python":
        unsafe = [
            "def run{i}(cmd):\n    import os\n    os.system('echo ' + cmd)\n    return 1",
            "def load{i}(data):\n    import pickle\n    return pickle.loads(data)",
            "def calc{i}(expr):\n    return eval(expr)",
        ]
        safe = [
            "def run{i}(cmd):\n    return len(cmd)",
            "def load{i}(data):\n    return data.decode('utf-8')",
            "def calc{i}(expr):\n    return int(expr) + 1",
        ]
    else:
        unsafe = [
            "function run{i}(cmd) {{ eval('echo ' + cmd); return 1; }}",
            "function load{i}(data) {{ return new Function(data)(); }}",
            "function calc{i}(expr) {{ return eval(expr); }}",
        ]
        safe = [
            "function run{i}(cmd) {{ return cmd.length; }}",
            "function load{i}(data) {{ return JSON.parse(data); }}",
            "function calc{i}(expr) {{ return parseInt(expr) + 1; }}",
        ]
    rows = []
    i = 0
    n_projects = 15   # enough projects, each a small share of the total, that the
                       # grouped+chronological split reliably lands rows in all of
                       # train/val/test instead of one bucket swallowing everything
    for p in range(n_projects):
        project = f"fixture-project-{p}"
        for k in range(12):
            # template (and so method_name) keyed on the PAIR index (k // 2),
            # not k itself, so both halves of a before/after pair get the
            # same name - exactly what _paired_accuracy groups on
            template_idx = (k // 2) % len(unsafe)
            name = ["run", "load", "calc"][template_idx]
            file_change_id = p * 100 + k // 2   # pairs share a file_change_id
            date = f"20{10 + p:02d}-01-01"
            if k % 2 == 0:
                func = unsafe[template_idx].format(i=i)
                label = 1
            else:
                func = safe[template_idx].format(i=i)
                label = 0
            rows.append({
                "func": func, "label": label, "project": project,
                "cve_id": f"CVE-fixture-{i}", "cwe": "CWE-0",
                "commit_hash": f"fixture{i}", "author_date": date,
                "source": "before_after_twin", "file_change_id": file_change_id,
                # shared across the vulnerable/clean pair (same method, before
                # vs after the fix) - matches how real CVEfixes rows pair up,
                # and is what _paired_accuracy groups on
                "method_name": f"{name}_{file_change_id}",
            })
            i += 1
    return pd.DataFrame(rows)


# ------------------------------------------------------------- main training entry point

def train(lang: str, smoke: bool = False, seed: int = 42, verbose: bool = True) -> dict:
    if lang not in ("python", "javascript"):
        raise SystemExit(f"train_cvefixes supports python/javascript, not {lang!r}.")
    t0 = time.time()
    data_path = PROCESSED_DIR / f"cvefixes_{lang}.parquet"

    if smoke and not data_path.exists():
        if verbose:
            print(f"{data_path} not found - using a tiny self-contained fixture for this smoke "
                  f"run (no download needed).")
        df = _tiny_smoke_fixture(lang)
    elif not data_path.exists():
        raise SystemExit(
            f"{data_path} not found. Run `python -m app.ml.data.prepare_cvefixes` first "
            f"(see that module's docstring for why this is a large, slow, resumable download). "
            f"Not falling back to synthetic data - {lang} stays on its current model until this "
            f"is actually trained and its metrics reviewed."
        )
    else:
        df = pd.read_parquet(data_path)
        if smoke and len(df) > SMOKE_SAMPLE:
            df = df.sample(min(SMOKE_SAMPLE, len(df)), random_state=seed).reset_index(drop=True)

    if verbose:
        print(f"Loaded {len(df)} {lang} functions ({int(df['label'].sum())} vulnerable, "
              f"{int((df['label'] == 0).sum())} clean) from {df['project'].nunique()} projects")

    df, split_counts, date_ranges = grouped_chronological_split(df)
    if verbose:
        print(f"Grouped+chronological split: {split_counts}")
        print(f"  date ranges: {date_ranges}")

    if verbose:
        print("Extracting AST + taint features ...")
    base_order = BASE_ORDER[lang]
    base_feats: list[dict] = []
    taint_feats: list[dict] = []
    valid_idx: list[int] = []
    for i, func_text in enumerate(df["func"]):
        extracted = _extract_one(lang, func_text)
        if extracted is None:
            continue
        base, taint = extracted
        base_feats.append(base)
        taint_feats.append(taint)
        valid_idx.append(i)
    dropped = len(df) - len(valid_idx)
    df = df.iloc[valid_idx].reset_index(drop=True)
    if verbose and dropped:
        print(f"  dropped {dropped} rows that didn't parse into a recognisable function")

    y = df["label"].to_numpy()
    split = df["split"].to_numpy()
    tr_mask, val_mask, te_mask = split == "train", split == "val", split == "test"

    if len(set(y[tr_mask])) < 2 or len(set(y[val_mask])) < 2 or len(set(y[te_mask])) < 2:
        raise SystemExit("A split ended up with only one class present - the grouped+chronological "
                         "split can do this on small/skewed real data; this run cannot be evaluated "
                         "honestly as-is. Inspect split_counts/date_ranges above before retrying.")

    scale_pos_weight = float((y[tr_mask] == 0).sum() / max((y[tr_mask] == 1).sum(), 1))
    if verbose:
        print(f"train={tr_mask.sum()} val={val_mask.sum()} test={te_mask.sum()}  "
              f"scale_pos_weight(train)={scale_pos_weight:.2f}")

    base_tr = [base_feats[i] for i in range(len(base_feats)) if tr_mask[i]]
    base_val = [base_feats[i] for i in range(len(base_feats)) if val_mask[i]]
    taint_tr = [taint_feats[i] for i in range(len(taint_feats)) if tr_mask[i]]
    taint_val = [taint_feats[i] for i in range(len(taint_feats)) if val_mask[i]]

    if verbose:
        print("Ablating taint-style features on validation PR-AUC ...")
    ablation = _ablate_taint_features(base_tr, taint_tr, y[tr_mask], base_val, taint_val, y[val_mask],
                                      base_order, scale_pos_weight, verbose)
    final_order = base_order + ablation["order"]
    if verbose:
        print(f"  final feature order ({len(final_order)} features): "
              f"{base_order} + taint {ablation['order']}")

    def _vec(i: int) -> list[float]:
        merged = {**base_feats[i], **taint_feats[i]}
        return [float(merged.get(k, 0.0)) for k in final_order]

    X = np.array([_vec(i) for i in range(len(base_feats))])
    X_tr, y_tr = X[tr_mask], y[tr_mask]
    X_val, y_val = X[val_mask], y[val_mask]
    X_te, y_te = X[te_mask], y[te_mask]

    # ---- hyperparameter selection on VALIDATION ONLY ----
    comparison = []
    best_overall = None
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

    calibrated = CalibratedClassifierCV(FrozenEstimator(winner_model), method="isotonic")
    calibrated.fit(X_val, y_val)
    proba_val_cal = calibrated.predict_proba(X_val)[:, 1]
    winner_thr = _best_threshold(y_val, proba_val_cal)
    if verbose:
        print(f"Threshold re-picked on calibrated validation probabilities: {winner_thr}")

    # ---- touch TEST exactly once ----
    from sklearn.metrics import brier_score_loss
    proba_test_raw = winner_model.predict_proba(X_te)[:, 1]
    proba_test_cal = calibrated.predict_proba(X_te)[:, 1]
    pred_test = (proba_test_cal >= winner_thr).astype(int)
    test_metrics = _metrics(y_te, pred_test, proba_test_cal)
    test_brier_before = round(float(brier_score_loss(y_te, proba_test_raw)), 4)

    df_test = df.iloc[np.where(te_mask)[0]].reset_index(drop=True)
    paired = _paired_accuracy(df_test, proba_test_cal)

    per_project = (
        df_test.assign(_pred=pred_test, _label=y_te)
        .groupby("project")
        .apply(lambda g: pd.Series({
            "n": len(g), "vulnerable": int(g["_label"].sum()),
            "accuracy": round(float((g["_pred"] == g["_label"]).mean()), 4),
        }), include_groups=False)
        .reset_index()
        .to_dict("records")
    )

    feature_importance = []
    feature_importance_note = None
    if hasattr(winner_model, "feature_importances_"):
        ranked = sorted(zip(final_order, winner_model.feature_importances_.tolist()), key=lambda kv: -kv[1])
        feature_importance = [{"feature": k, "importance": round(v, 5)} for k, v in ranked]
    else:
        feature_importance_note = (f"{winner_name} has no feature_importances_-style ranking "
                                   f"comparable across unstandardized features; see the Random "
                                   f"Forest / XGBoost entries in validation_comparison instead.")

    out_dir = MODELS_DIR / lang / ("_smoke_test" if smoke else "v1_cvefixes")
    out_dir.mkdir(parents=True, exist_ok=True)
    if winner_name == "XGBoost":
        winner_model.save_model(str(out_dir / "xgb_model.json"))
        model_file = "xgb_model.json"
    else:
        import pickle
        with open(out_dir / "model.pkl", "wb") as fh:
            pickle.dump({"model": winner_model, "calibrated": calibrated}, fh)
        model_file = "model.pkl"
    (out_dir / "feature_order.json").write_text(json.dumps(final_order))
    (out_dir / "feature_importance.json").write_text(json.dumps(feature_importance, indent=2))

    report = {
        "model": winner_name,
        "model_file": model_file,
        "best_params": winner_params,
        "threshold": winner_thr,
        "task": f"function-level vulnerability prediction ({lang})",
        "dataset": {
            "source": "CVEfixes v1.0.8 (Bhandari, Naseer, Moonen, PROMISE '21) - real CVE-fixing "
                      "commits; before-fix functions labelled vulnerable, their own after-fix twin "
                      "plus untouched same-file functions labelled clean",
            "total": int(len(y)), "vulnerable": int(y.sum()), "clean": int(len(y) - y.sum()),
            "projects": int(df["project"].nunique()),
            "split_method": "grouped by project AND chronological (oldest projects -> train, "
                            "newest -> test; see grouped_chronological_split)",
            "split_sizes": {"train": int(tr_mask.sum()), "val": int(val_mask.sum()), "test": int(te_mask.sum())},
            "split_date_ranges": date_ranges,
            "dropped_unparseable_rows": dropped,
        },
        "features": len(final_order),
        "base_feature_order": base_order,
        "taint_feature_ablation": ablation,
        "validation_comparison": comparison,
        "test": test_metrics,
        "test_brier_before_calibration": test_brier_before,
        "test_brier_after_calibration": test_metrics["brier"],
        "paired_accuracy": paired,
        "per_project_test_breakdown": per_project,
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
        "test_brier_before_calibration": test_brier_before,
        "test_brier_after_calibration": test_metrics["brier"],
        "threshold_repicked_after_calibration": True,
        "test_reliability_curve": _calibration_curve(y_te, proba_test_cal),
    }
    (out_dir / "calibration.json").write_text(json.dumps(calibration_report, indent=2))

    if not smoke:
        manifest = {
            "dataset_name": "CVEfixes",
            "dataset_citation": "Bhandari, Naseer, Moonen, \"CVEfixes: Automated Collection of "
                                "Vulnerabilities and Their Fixes from Open-Source Software\", "
                                "PROMISE 2021",
            "dataset_version": "v1.0.8 (Zenodo record 13118970)",
            "licence": "Code under MIT, data under CC BY 4.0",
            "source_urls": ["https://zenodo.org/records/13118970",
                           "https://github.com/secureIT-project/CVEfixes"],
            "prep_script": "app/ml/data/prepare_cvefixes.py",
            "processed_file": f"data/processed/cvefixes_{lang}.parquet",
            "processed_file_sha256": hashlib.sha256(data_path.read_bytes()).hexdigest() if data_path.exists() else None,
            "row_counts": report["dataset"],
            "split_method": report["dataset"]["split_method"],
            "seed": seed,
            "code_commit_at_training": subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=Path(__file__).resolve().parents[3],
                capture_output=True, text=True).stdout.strip() or None,
            "training_script": "app/ml/train_cvefixes.py",
            "training_command": f"python -m app.ml.train_cvefixes --lang {lang}",
        }
        (out_dir / "data_manifest.json").write_text(json.dumps(manifest, indent=2))
        try:
            from . import model_card
            model_card.write(lang, out_dir.name)
        except Exception as e:
            print(f"(model_card generation skipped: {e})")

    if verbose:
        print(json.dumps({k: v for k, v in report.items()
                          if k not in ("feature_importance", "validation_comparison", "per_project_test_breakdown")},
                         indent=2))
        print(f"\ndone in {report['training_seconds']}s")
    return report


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", required=True, choices=["python", "javascript"])
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    train(args.lang, smoke=args.smoke, seed=args.seed)
