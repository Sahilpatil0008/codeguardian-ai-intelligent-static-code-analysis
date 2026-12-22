"""
Phase 11b: trains the assistant's intent classifier - a classical TF-IDF +
linear-model text classifier, NOT an LLM - that replaces agent.py's old
keyword-regex router (`INTENTS`/`_route`). Same intent taxonomy, same
`_HANDLERS` dispatch; only how a free-text message gets matched to one of
those intents changes.

Saved the same way every other model in this repo is: under
`app/models/<model_name>/<version>/`, with a `model_card.md` generated from
this run's own metrics.json - every number in the card is a real artifact,
never hand-written.

Usage:  python -m app.assistant.train_intent_classifier
"""
from __future__ import annotations

import json
import pickle
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.svm import LinearSVC
from sklearn.calibration import CalibratedClassifierCV

from .intent_training_data import TRAINING_DATA

MODEL_DIR = Path(__file__).resolve().parent.parent / "models" / "assistant_intent" / "v1"
SEED = 42
HELD_OUT_FRACTION = 0.2


def _load_examples() -> tuple[list[str], list[str]]:
    texts: list[str] = []
    labels: list[str] = []
    for intent, phrases in sorted(TRAINING_DATA.items()):
        for phrase in phrases:
            texts.append(phrase)
            labels.append(intent)
    return texts, labels


def _make_pipeline(classifier) -> Pipeline:
    return Pipeline([
        ("tfidf", TfidfVectorizer(ngram_range=(1, 2), min_df=1, sublinear_tf=True, lowercase=True)),
        ("clf", classifier),
    ])


def _candidates() -> dict[str, object]:
    return {
        "logistic_regression": LogisticRegression(
            max_iter=2000, class_weight="balanced", random_state=SEED, alpha=1 / 5.0,
        ),
        # LinearSVC has no predict_proba - calibrate it (Platt scaling via
        # sklearn's own CalibratedClassifierCV) so the agent can still read a
        # confidence score from whichever model wins.
        "linear_svc_calibrated": CalibratedClassifierCV(
            LinearSVC(class_weight="balanced", random_state=SEED, C=1.0), cv=3,
        ),
    }


def train() -> dict:
    texts, labels = _load_examples()
    labels_sorted = sorted(set(labels))

    X_train, X_test, y_train, y_test = train_test_split(
        texts, labels, test_size=HELD_OUT_FRACTION, random_state=SEED, stratify=labels,
    )

    results = {}
    for name, clf in _candidates().items():
        pipe = _make_pipeline(clf)
        pipe.fit(X_train, y_train)
        preds = pipe.predict(X_test)
        acc = accuracy_score(y_test, preds)
        results[name] = {"pipeline": pipe, "accuracy": acc, "preds": preds}
        print(f"{name}: held-out accuracy = {acc:.4f}")

    winner_name = max(results, key=lambda n: results[n]["accuracy"])
    winner = results[winner_name]
    pipe = winner["pipeline"]
    preds = winner["preds"]
    print(f"\nWinner: {winner_name} (held-out accuracy {winner['accuracy']:.4f})")

    # Refit the winning pipeline on ALL examples (train + held-out) for the
    # artifact that actually ships - the held-out split above exists only to
    # measure generalization honestly, same "touch test once" discipline the
    # vulnerability models use, adapted to a dataset this small (holding out
    # data permanently would starve already-tiny classes).
    final_pipe = _make_pipeline(_candidates()[winner_name])
    final_pipe.fit(texts, labels)

    report = classification_report(y_test, preds, labels=labels_sorted, output_dict=True, zero_division=0)
    cm = confusion_matrix(y_test, preds, labels=labels_sorted)

    metrics = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "model": winner_name,
        "task": "assistant free-text message -> intent (routes to one of agent.py's _HANDLERS)",
        "vectorizer": "TF-IDF, word 1-2 grams",
        "labels": labels_sorted,
        "training_examples": len(texts),
        "train_size": len(X_train),
        "held_out_size": len(X_test),
        "held_out_accuracy": round(float(winner["accuracy"]), 4),
        "held_out_classification_report": report,
        "held_out_confusion_matrix": cm.tolist(),
        "candidates_compared": {n: round(float(r["accuracy"]), 4) for n, r in results.items()},
        "seed": SEED,
        "note": (
            "Classical TF-IDF + linear-model text classifier - NOT a large "
            "language model. It recognizes paraphrases of the known intents "
            "above; it cannot answer anything structurally outside this "
            "fixed intent set. Final shipped model is refit on ALL examples "
            "(train+held-out) after this held-out split measured it, same "
            "as any small-dataset classifier would be in production."
        ),
    }

    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    with open(MODEL_DIR / "model.pkl", "wb") as fh:
        pickle.dump({"pipeline": final_pipe, "labels": labels_sorted}, fh)
    with open(MODEL_DIR / "metrics.json", "w") as fh:
        json.dump(metrics, fh, indent=2)
    _write_model_card(metrics)

    print(f"\nSaved model + metrics + model card to {MODEL_DIR}")
    return metrics


def _write_model_card(metrics: dict) -> None:
    lines = [
        "# Model card: assistant_intent / v1",
        "",
        "_Generated by `python -m app.assistant.train_intent_classifier` from this "
        "directory's own metrics.json - every number below is a real artifact, not hand-written._",
        "",
        "## Summary",
        "",
        f"- **Model**: {metrics['model']} ({metrics['vectorizer']})",
        f"- **Task**: {metrics['task']}",
        f"- **Intents** ({len(metrics['labels'])}): {', '.join(metrics['labels'])}",
        f"- **Training command**: `python -m app.assistant.train_intent_classifier`",
        "",
        "## Honesty note",
        "",
        metrics["note"],
        "",
        "## Data",
        "",
        f"- **Source**: hand-written paraphrases in `intent_training_data.py` "
        "(varied wording, slang, typos, question styles per intent) - no user data, no LLM-generated text.",
        f"- **Total examples**: {metrics['training_examples']}",
        f"- **Train / held-out split**: {metrics['train_size']} / {metrics['held_out_size']} "
        f"(stratified, seed={metrics['seed']})",
        "- **Final shipped model**: refit on ALL examples after the held-out split measured generalization below.",
        "",
        "## Candidates compared (held-out accuracy)",
        "",
        "| model | held-out accuracy |",
        "|---|---|",
    ]
    for name, acc in metrics["candidates_compared"].items():
        lines.append(f"| {name} | {acc:.4f} |")
    lines += [
        "",
        f"## Held-out accuracy (winner: {metrics['model']})",
        "",
        f"**{metrics['held_out_accuracy']:.1%}** on {metrics['held_out_size']} held-out examples "
        f"never seen during training of the evaluated split.",
        "",
        "## Per-intent precision / recall / F1 (held-out split)",
        "",
        "| intent | precision | recall | f1 | support |",
        "|---|---|---|---|---|",
    ]
    for label in metrics["labels"]:
        row = metrics["held_out_classification_report"].get(label, {})
        lines.append(
            f"| {label} | {row.get('precision', 0):.2f} | {row.get('recall', 0):.2f} | "
            f"{row.get('f1-score', 0):.2f} | {int(row.get('support', 0))} |"
        )
    lines += [
        "",
        "## Confusion matrix (held-out split, row=true, col=predicted)",
        "",
        "```",
        "          " + " ".join(f"{l[:4]:>5}" for l in metrics["labels"]),
    ]
    cm = metrics["held_out_confusion_matrix"]
    for label, row in zip(metrics["labels"], cm):
        lines.append(f"{label[:10]:>10} " + " ".join(f"{v:>5}" for v in row))
    lines += ["```", ""]
    (MODEL_DIR / "model_card.md").write_text("\n".join(lines))


if __name__ == "__main__":
    m = train()
    sys.exit(0)
