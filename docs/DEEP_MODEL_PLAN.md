# Deep model plan: fine-tuning a pretrained code transformer

**Status: written and ready to run, NOT executed.** This document and the
companion notebook (`docs/notebooks/deep_model_finetune.ipynb`) are a
Phase 7 deliverable in their own right — a documented, reproducible path to
a stronger model than the current AST-feature + XGBoost baseline. Nothing
in this plan is wired into the product. The registry's active models stay
exactly what they are (`c/v1`, `python/v1_synthetic`, and whatever Phase 7b
trains for `javascript`) until someone actually runs this notebook, reviews
its real metrics, and makes a deliberate decision to add a new registry
version from them.

## Why this is worth trying

The shipped models use ~28-45 hand-designed structural/AST features per
function. That's cheap, fast, fully interpretable (every feature has a
name), and honest about being "structural signal, not semantic
understanding" — but it genuinely cannot see things like "this string is
attacker-controlled and flows into `eval()` three calls later." A model
pretrained on hundreds of millions of real functions (UniXcoder, CodeBERT)
already has *some* representation of what code does, not just what shape
it has. Fine-tuning that representation on the same real labelled data
(CVEfixes, DiverseVul) this app already prepares is a natural next step —
and because it's evaluated with the exact same protocol as the existing
baseline (same splits, same paired-accuracy check, same "touch test once"
discipline), its numbers are directly comparable, not a separate claim in
a vacuum.

## What this is NOT

- Not a GNN. (The AST-as-graph scalar features in
  `core/feature_extractor.py` are explicitly *not* a trained graph neural
  network — see `docs/VIVA_NOTES.md`. This plan doesn't build one either;
  UniXcoder/CodeBERT are token-sequence transformers, not graph models.)
- Not guaranteed to win. Real vulnerability datasets at this scale (tens
  of thousands of functions, heavy class imbalance) are genuinely hard for
  deep fine-tuning to clearly beat a well-regularized gradient-boosted
  baseline on PR-AUC — published results in this space are mixed. This
  plan is an honest experiment with a real evaluation protocol, not a
  predetermined upgrade.
- Not a product change this phase. See "Status" above.

## Data

Reuses exactly what Phase 7's data pipeline already produces — no new
dataset, no new licensing question:

| Language | Source | Prep script | Output |
|---|---|---|---|
| Python, JavaScript | CVEfixes v1.0.8 | `app/ml/data/prepare_cvefixes.py` | `data/processed/cvefixes_{python,javascript}.parquet` |
| C | DiverseVul | `app/ml/data/prepare_diversevul.py` | `data/processed/diversevul_c.parquet` |

Each row is already a single function string (`func`) with a binary label,
a `project` column (for grouped splits), and — for CVEfixes rows — a
commit/author date (for the chronological split) and a CWE where known.

## Model choice

| | UniXcoder (`microsoft/unixcoder-base`) | CodeBERT (`microsoft/codebert-base`) |
|---|---|---|
| Pretraining objective | Unified cross-modal (code/AST/NL), encoder usable standalone | Masked LM + replaced-token detection on code/docstring pairs |
| Published code-understanding benchmarks | Generally stronger (CodeXGLUE defect detection, clone detection) | Strong baseline, slightly behind on several tasks |
| Size | ~125M params | ~125M params |
| License | Apache 2.0 | MIT |

**Recommendation: UniXcoder as the primary candidate, CodeBERT as the
fallback/sanity-check baseline** — both are small enough to fine-tune on a
single free Colab T4 GPU in well under the session time limit for a
dataset this size (tens of thousands of functions, a few epochs).

## Fine-tuning approach

- Tokenize each function with the model's own tokenizer, truncate/pad to a
  fixed max length (512 tokens — covers the large majority of real
  function bodies; longer ones are truncated, which is an honest,
  documented limitation, not hidden).
- A linear classification head (2 classes) on top of the pooled/[CLS]
  representation, fine-tuning the full encoder (not frozen) — with this
  little data, freezing most layers and only training the head is the
  fallback if full fine-tuning overfits on validation.
- Binary cross-entropy with `pos_weight` set from the TRAIN split's own
  class imbalance (mirrors `scale_pos_weight` in `train_c.py` — same
  imbalance-handling philosophy, different model).
- AdamW, learning rate 2e-5–5e-5, linear warmup, 3–5 epochs, early stopping
  on **validation PR-AUC** (not loss, and never on test).
- Batch size as large as GPU memory allows (16–32 on a T4 at 512 tokens).

## Evaluation protocol — IDENTICAL to `train_c.py`'s, so results are comparable

1. **Two splits, both reported**: grouped by `project` (never random
   per-function — a function and its near-duplicate fixed twin must never
   straddle train/test), AND a chronological split (older CVEs/commits
   train, newest test) — the spec's explicit ask, and a meaningfully
   different (usually harder) generalization test than a random split.
2. Hyperparameters and the decision threshold chosen on **validation
   only**; test is touched **exactly once**, with the final model and the
   validation-chosen threshold — same discipline as every other model in
   this repo.
3. Metrics reported for test (never accuracy alone, per the project's
   standing rule): accuracy, precision, recall, F1, ROC-AUC, **PR-AUC**,
   **MCC**, confusion matrix, Brier score, and a calibration curve.
4. Calibration: **temperature scaling** (a single learned scalar dividing
   the logits before softmax, fit on validation) — the standard calibration
   method for neural classifiers, in place of the isotonic regression used
   for the tree-based C model (isotonic needs more validation data than a
   single scalar, and temperature scaling is what the calibration
   literature recommends for this class of model).
5. **Paired accuracy** (the spec's explicit ask, and the single most
   intuitive sanity check for a before/after-fix dataset): for every
   vulnerable/fixed twin pair that survived the split together — which,
   given the grouped split, should be rare, but CVEfixes' "unchanged
   function in the same file" extra negatives and any same-split pairs are
   checked — does the model actually score the vulnerable half higher than
   its own fixed twin? This is reported as its own number, separate from
   the aggregate test metrics, because a model could have a mediocre
   ROC-AUC overall while still reliably getting easy pairs right, or vice
   versa.
6. Per-project and per-CWE breakdowns of test performance (same spirit as
   `train_c.py`'s per-project reporting), so a single very common CWE or a
   single large project can't quietly dominate the headline numbers.

## Export: ONNX + int8 quantization

A fine-tuned 125M-parameter transformer is too slow for the product's
"analyze on every keystroke-adjacent action, CPU only" constraint without
work:

1. Export the fine-tuned PyTorch model to ONNX (`torch.onnx.export`, or
   `optimum`'s ONNX exporter for a cleaner HuggingFace-aware export).
2. Dynamic int8 quantization (`onnxruntime.quantization.quantize_dynamic`)
   — weights-only quantization needs no calibration dataset and is the
   standard first step; static (activation-aware) quantization is a
   documented stretch goal if dynamic quantization's accuracy drop (always
   measured, never assumed zero) turns out too large.
3. Re-run the FULL evaluation protocol above on the quantized ONNX model,
   not just the original — the whole point of measuring is catching a
   quantization-induced accuracy regression before anyone would ship it.
4. Report model size and single-function inference latency, before vs.
   after quantization, on CPU (the realistic deployment target) — this
   number is what would actually decide whether this is viable for the
   product's restricted-execution, no-GPU-in-production constraint.

## If this works: how it would plug into the registry (future work, not built this phase)

The current registry format (`feature_order.json` + an XGBoost/sklearn
model file) assumes a fixed-length numeric feature vector. A transformer
model doesn't have one — it needs the tokenizer config and the ONNX graph
instead. A real integration would add:

- `app/models/<lang>/<version>/model.onnx` (quantized) +
  `tokenizer/` (the HF tokenizer files) in place of `feature_order.json`.
- A `predictor.py` loading path that detects which shape a version
  directory has (`feature_order.json` present -> XGBoost path exactly as
  today; `model.onnx` + `tokenizer/` present -> a new ONNXRuntime
  inference path) and routes accordingly — additive, not a rewrite of the
  existing path.
- The SAME honesty rules apply without exception: `/api/model/info` would
  show the real model name/version/dataset/metrics for this version like
  any other, with the same "ML signal, not proof of a bug" note.

This integration is explicitly **not** part of this phase — the notebook
and this document are the complete Phase 7 deliverable for the deep-model
path.
