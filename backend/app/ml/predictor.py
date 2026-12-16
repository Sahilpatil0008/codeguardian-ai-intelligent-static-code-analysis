"""
CodeGuardian AI - Inference wrapper.

Loads the trained XGBoost booster and exposes:
  * predict_function(features) -> bug probability for one function
  * predict_file(function_probs, findings, metrics) -> aggregated file risk

Falls back to a transparent heuristic score when the model artifact is
missing so the API never hard-fails.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from ..analysis.security_rules import Finding, SEVERITY_ORDER

MODELS_DIR = Path(__file__).resolve().parent.parent / "models"


class Predictor:
    def __init__(self):
        self.model = None
        self.feature_order: list[str] = []
        self.metrics: dict = {}
        self.importance: list[dict] = []
        self._load()

        # Per-language real model (currently: C, trained on DiverseVul - see
        # app/ml/train_c.py). Loaded independently of the Python model above;
        # a missing/corrupt C model file never affects Python, and vice versa.
        self.c_model = None
        self.c_kind: str | None = None   # "xgboost" | "sklearn"
        self.c_feature_order: list[str] = []
        self.c_metrics: dict = {}
        self._load_c()

    def _load(self) -> None:
        try:
            import xgboost as xgb

            model_path = MODELS_DIR / "xgb_model.json"
            order_path = MODELS_DIR / "feature_order.json"
            if model_path.exists() and order_path.exists():
                booster = xgb.Booster()
                booster.load_model(str(model_path))
                self.model = booster
                self.feature_order = json.loads(order_path.read_text())
            metrics_path = MODELS_DIR / "metrics.json"
            if metrics_path.exists():
                self.metrics = json.loads(metrics_path.read_text())
            imp_path = MODELS_DIR / "feature_importance.json"
            if imp_path.exists():
                self.importance = json.loads(imp_path.read_text())
        except Exception:
            self.model = None

    def _load_c(self) -> None:
        try:
            c_dir = MODELS_DIR / "c"
            order_path = c_dir / "feature_order.json"
            metrics_path = c_dir / "metrics.json"
            if not (order_path.exists() and metrics_path.exists()):
                return
            feature_order = json.loads(order_path.read_text())
            metrics = json.loads(metrics_path.read_text())
            model_file = metrics.get("model_file")
            model_path = c_dir / (model_file or "")
            if not model_path.exists():
                return
            if model_file == "xgb_model.json":
                import xgboost as xgb
                booster = xgb.Booster()
                booster.load_model(str(model_path))
                self.c_model, self.c_kind = booster, "xgboost"
            elif model_file == "model.pkl":
                import pickle
                with open(model_path, "rb") as fh:
                    obj = pickle.load(fh)
                self.c_model = obj.get("calibrated") or obj.get("model")
                self.c_kind = "sklearn"
            else:
                return
            self.c_feature_order = feature_order
            self.c_metrics = metrics
        except Exception:
            self.c_model = None
            self.c_kind = None

    @property
    def available(self) -> bool:
        return self.model is not None

    @property
    def c_available(self) -> bool:
        return self.c_model is not None

    def predict_c_function(self, features: dict) -> float:
        """P(vulnerable) for one C function via the trained DiverseVul model.
        Caller must check `c_available` first - no heuristic fallback here
        (pipeline.py falls back to core.languages.generic_hotspots instead,
        which has its own transparent heuristic, same as JS/C++ today)."""
        import numpy as np

        vec = np.array([[float(features.get(k, 0.0)) for k in self.c_feature_order]])
        if self.c_kind == "xgboost":
            import xgboost as xgb
            proba = float(self.c_model.predict(xgb.DMatrix(vec))[0])
        else:
            proba = float(self.c_model.predict_proba(vec)[0, 1])
        if proba != proba or proba in (float("inf"), float("-inf")):
            return 0.5
        return min(1.0, max(0.0, proba))

    def predict_batch(self, features_list: list[dict]) -> list[float]:
        """One DMatrix for the whole file - critical for large-file performance."""
        if self.available and features_list:
            import numpy as np
            import xgboost as xgb
            mat = [ [float(f.get(k, 0.0)) for k in self.feature_order] for f in features_list ]
            dmatrix = xgb.DMatrix(np.array(mat))
            return [min(1.0, max(0.0, float(v))) for v in self.model.predict(dmatrix)]
        return [self._heuristic(f) for f in features_list]

    def predict_function(self, features: dict) -> float:
        """P(bug) for one function via the trained model; heuristic fallback."""
        if self.available:
            import numpy as np

            vec = [float(features.get(k, 0.0)) for k in self.feature_order]
            # xgboost 2.x Booster.predict accepts DMatrix; order matches training
            import xgboost as xgb

            dmatrix = xgb.DMatrix(np.array([vec]))
            proba = float(self.model.predict(dmatrix)[0])
            # deterministic, bounded [0,1] - never NaN/Infinity
            if proba != proba or proba == float('inf') or proba == float('-inf'):
                return self._heuristic(features)
            return min(1.0, max(0.0, proba))
        return self._heuristic(features)

    @staticmethod
    def _heuristic(features: dict) -> float:
        """Transparent risk proxy used only when the model file is absent."""
        score = 0.05
        score += 0.10 * min(features.get("complexity", 1) / 10.0, 1.0)
        score += 0.08 * min(features.get("n_loops", 0) / 5.0, 1.0)
        score += 0.06 * min(features.get("max_nesting", 1) / 12.0, 1.0)
        score += 0.15 * features.get("has_mutable_default", 0)
        score += 0.15 * min(features.get("n_except", 0), 2) / 2.0
        score += 0.10 * min(features.get("n_params", 0) / 6.0, 1.0)
        return min(score, 0.95)

    # -------------------------------------------------- aggregation

    def aggregate_file(
        self,
        function_probs: list[tuple[str, int, float, int]],   # (name, line, prob, weight=lines)
        findings: list[Finding],
        has_syntax_errors: bool,
    ) -> dict:
        probs = [p for _, _, p, w in function_probs if w > 0]
        weights = [w for _, _, p, w in function_probs if w > 0]

        if probs and weights:
            structural = sum(p * w for p, w in zip(probs, weights)) / sum(weights)
        else:
            structural = 0.15

        sev_hits = {"critical": 0, "high": 0, "medium": 0, "low": 0}
        for f in findings:
            sev_hits[f.severity] = sev_hits.get(f.severity, 0) + 1

        finding_pressure = (
            0.30 * min(sev_hits["critical"], 3) / 3
            + 0.20 * min(sev_hits["high"], 3) / 3
            + 0.10 * min(sev_hits["medium"], 4) / 4
            + 0.05 * min(sev_hits["low"], 5) / 5
        )
        if has_syntax_errors:
            finding_pressure += 0.10

        bug_probability = min(0.98, max(0.02, 0.65 * structural + 0.35 * min(finding_pressure, 1.0)))

        # risk thresholds (tunable): security findings force the level up,
        # the ML probability alone must clear a higher bar
        if sev_hits["critical"] > 0 or bug_probability >= 0.8:
            risk = "CRITICAL"
        elif sev_hits["high"] > 0 or bug_probability >= 0.6:
            risk = "HIGH"
        elif sev_hits["medium"] > 0 or bug_probability >= 0.45:
            risk = "MEDIUM"
        else:
            risk = "LOW"

        security_score = 100
        security_score -= 25 * sev_hits["critical"]
        security_score -= 15 * sev_hits["high"]
        security_score -= 6 * sev_hits["medium"]
        security_score -= 2 * sev_hits["low"]
        security_score -= 5 * (len(probs) and int(bug_probability > 0.6))
        security_score = max(0, min(100, security_score))

        grade = "A" if security_score >= 90 else "B" if security_score >= 75 else "C" if security_score >= 60 else "D" if security_score >= 40 else "F"
        if grade in {"A", "B"} and bug_probability > 0.6:
            grade = "C"

        return {
            "bug_probability": round(bug_probability, 3),
            "risk_level": risk,
            "security_score": security_score,
            "grade": grade,
            "counts": {
                "critical": sev_hits["critical"],
                "high": sev_hits["high"],
                "medium": sev_hits["medium"],
                "low": sev_hits["low"],
                "total": sum(sev_hits.values()),
            },
        }
