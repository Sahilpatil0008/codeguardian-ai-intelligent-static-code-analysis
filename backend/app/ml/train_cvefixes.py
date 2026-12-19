"""
CodeGuardian AI - Python/JavaScript bug-prediction model training on real
data (CVEfixes). Phase 7b - NOT YET RUN.

Shared training protocol for both languages (the C model's own real-data
protocol, app/ml/train_c.py, is the template this will follow): grouped
split by project AND a chronological split by CVE/commit date, AST +
taint-style structural features (dangerous sinks reachable from
parameters, string-concat-into-call, input() flowing into int()/eval),
class-weighted XGBoost baseline compared against Logistic Regression and
Random Forest, isotonic calibration fit on validation only, PR-AUC/MCC/
ROC-AUC/calibration curve/Brier score plus PAIRED accuracy (does the
vulnerable half of a before/after twin score above its own fixed twin) -
never a headline plain-accuracy number.

Requires `backend/data/processed/cvefixes_<lang>.parquet`
(app/ml/data/prepare_cvefixes.py) to exist first. Raises rather than
silently training on nothing or falling back to synthetic data.
"""
from __future__ import annotations

from pathlib import Path

PROCESSED_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "processed"


def train(lang: str, smoke: bool = False, seed: int = 42, verbose: bool = True) -> dict:
    if lang not in ("python", "javascript"):
        raise SystemExit(f"train_cvefixes supports python/javascript, not {lang!r}.")
    data_path = PROCESSED_DIR / f"cvefixes_{lang}.parquet"
    if not data_path.exists():
        raise SystemExit(
            f"{data_path} not found. Run `python -m app.ml.data.prepare_cvefixes` first "
            f"(see that module's docstring for why this is a large, slow, resumable download). "
            f"Not falling back to synthetic data - {lang} stays on its current model until this "
            f"is actually trained and its metrics reviewed."
        )
    raise NotImplementedError(
        f"Phase 7b: real-data {lang} training is not yet implemented. The processed dataset "
        f"exists at {data_path} - implement grouped+chronological splits, AST+taint features, "
        f"and the evaluation protocol described in this module's docstring, writing to "
        f"app/models/{lang}/v1_cvefixes/."
    )


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", required=True, choices=["python", "javascript"])
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    train(args.lang, smoke=args.smoke, seed=args.seed)
