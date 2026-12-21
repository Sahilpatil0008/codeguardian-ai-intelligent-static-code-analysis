# Machine Learning — CodeGuardian AI 2.0

## Phase 7: model registry + real Python/JS data (complete)

Models now live under a **registry**: `backend/app/models/<lang>/<version>/`
(model file, `metrics.json`, `feature_order.json`, `calibration.json`,
`data_manifest.json`, `model_card.md`), with `backend/app/models/registry.json`
pinning which version is actually loaded per language (`predictor.py` reads
it; rolling back a bad model is "edit the pinned version, restart", not a
code change). `python -m app.ml.train --lang python|javascript|c` is the one
reproducible entrypoint (fixed seed, `--smoke` mode that never touches the
production model). A `tests/test_model_registry.py` suite fails the build if
a shipped `feature_order.json` ever drifts from the extractor's own
canonical order, and proves a fixture function produces an IDENTICAL
feature vector through the training path and the inference path.

CVEfixes (see below - the real data source for Python/JS) is a 12.7GB
single-archive download; `app/ml/data/prepare_cvefixes.py` downloads it
resumably, extracts Python/JS method-level before/after pairs into Parquet,
then deletes the raw SQL dump. **Phase 7b has run**: both `python/v1_cvefixes`
and `javascript/v1_cvefixes` are trained, evaluated, and registered in
`registry.json`'s `versions` list - but neither is `active`. Python stays on
`v1_synthetic` and JavaScript stays heuristic-only, by deliberate decision
after reviewing the real numbers (see "Phase 7b" below for why). The Models
page shows the new versions as read-only "candidate, not promoted" cards so
the real metrics are visible without serving them. See
`docs/DEEP_MODEL_PLAN.md` for the (written, not yet run) plan to go further
with a fine-tuned transformer.

## Research contribution (not an LLM wrapper)

```
Tree-sitter AST → 45+ structural/graph features → bug-injection dataset
→ model comparison (LogReg / RF / XGBoost) → function-level defect probability
→ transparent quality & risk engines → explainable findings
```

## Dataset — self-supervised bug injection (`ml/dataset.py`)

* **53** hand-written clean Python functions (comprehensions, IO, parsing,
  concurrency-safe patterns, logging idioms…)
* **13 mutation operators**: off-by-one ranges, bare `except:`, exception
  swallowing, resource leaks (with→open), removed guards, flipped boolean
  operators, removed returns, infinite loops, `== None`, builtin shadowing,
  unreachable code, missing break, flipped comparisons
* **Clean augmentations** (rename, comments, import hoisting) teach invariance
  to incidental style — kills feature shortcuts (e.g. `n_imports`)
* ~530 labeled function-level samples, reproducible from code (seed=42)

## Features (`core/feature_extractor.py`)

Complexity (McCabe), branches/loops/try-except structure, returns/raises,
calls, logging calls, pass statements, with-statements, comprehensions,
magic numbers, nesting depth, params, mutable defaults, eval/exec/shell call
flags, **AST-as-graph topology** (nodes, internal/leaf ratio, max/avg fan-out
— the scalar distillation of what a GNN would aggregate), identifier stats.

## Production model — XGBoost

`ml/train_python.py` (via `python -m app.ml.train --lang python`) -> `app/models/python/v1_synthetic/xgb_model.json` + metrics.
Held-out 20% (stratified): see `app/models/python/v1_synthetic/metrics.json` (regenerate with
`python -m app.ml.train --lang python`).

## Model comparison experiment (`ml/compare.py`)

Same split + 5-fold CV (ROC-AUC). Latest run (`app/models/python/v1_synthetic/comparison.json`):

| Model | Accuracy | Precision | Recall | F1 | ROC-AUC | CV-AUC |
|---|---|---|---|---|---|---|
| Logistic Regression | 0.689 | 0.692 | 0.926 | 0.792 | 0.622 | 0.590±0.020 |
| Random Forest | 0.557 | 0.672 | 0.603 | 0.636 | 0.576 | 0.648±0.031 |
| XGBoost | 0.623 | 0.780 | 0.574 | 0.661 | 0.676 | 0.685±0.041 |

Accuracy is never used alone: F1 / ROC-AUC / confusion matrices are reported
per model, with the class-imbalance ratio stated.

## Real-data model — C only (`ml/train_c.py`, DiverseVul)

Python and JavaScript above are trained **entirely on synthetic bug-injection
data**. C is different: it is trained on **DiverseVul** (Chen et al., RAID
2023), a real-world dataset of ~330k functions from ~800 open-source C/C++
projects with ground-truth vulnerable/clean labels from real commit history.

**Why C first?** DiverseVul is mirrored on Hugging Face as ~310MB of
pre-split Parquet — practical to download and process on a laptop CPU in
minutes, so it shipped first. CVEfixes (the primary source for Python/JS
real data) has only ONE public distribution: a single **12.7GB** Zenodo
archive (the full SQL dump of every changed file across 12k+ commits, not
just isolated functions) — large enough that it needed its own resumable
downloader (`app/ml/data/prepare_cvefixes.py`, Phase 7) rather than being
pulled in alongside DiverseVul. See the Phase 7 note at the top of this
file for current status - this is being actively closed, not deferred
indefinitely.

**Data provenance honesty:** the original DiverseVul repository has no
LICENSE file; it is used here for non-commercial academic/educational
purposes consistent with the dataset's stated research intent, not under a
verified open licence — documented rather than glossed over.

**Pipeline** (`app/ml/data/prepare_diversevul.py` → `app/ml/train_c.py`):

1. Download all three DiverseVul splits (train/val/test) and merge them —
   this project does its own split, not the upstream one.
2. **C-only filter**: the dataset has no language column (it spans C, C++,
   and others). A row is kept only if it parses with the app's own
   tree-sitter-c grammar into at least one `function_definition` with
   under 5% ERROR/MISSING nodes — a content-based filter, not a filename
   check (the dataset has no filenames).
3. Length filter (20–20,000 chars) and exact/whitespace-normalized dedup.
4. **Capped at 20,000 rows** (project-level sampling — see
   `prepare_diversevul.py --cap`), chosen so feature extraction and the full
   train/compare/calibrate run finish in well under a minute on a laptop CPU
   (measured: ~12s end-to-end for the real run below).
5. **Grouped split by project** (greedy target-starved bucket allocation,
   ~70/15/15) — a project's functions can never straddle train/val/test,
   unlike a random per-function split which would leak near-duplicate
   functions from the same codebase across the split boundary.
6. Separate **28-feature** C-specific extractor (`core/feature_extractor_c.py`)
   — different feature set from Python's 45 (C has no exceptions,
   decorators, or comprehensions; it adds pointer/cast/`sizeof` and a
   domain-specific `unsafe_calls`/`memory_calls` count for
   `strcpy`/`gets`/`malloc`/`free`-style APIs).
7. Logistic Regression / Random Forest / XGBoost compared; hyperparameters
   **and the decision threshold** chosen on the validation split only; the
   winner is isotonic-calibrated on validation (`sklearn.frozen.FrozenEstimator`,
   never re-fit on validation's labels, never touches test); test is touched
   **exactly once**, with the final calibrated model and validation-chosen
   threshold.

**Latest real run** (`app/models/c/v1/metrics.json`, regenerate with
`python -m app.ml.train_c`): 22,933 functions from 121 projects, 1,623
vulnerable / 21,310 clean (~13:1 imbalance). Winner: **Logistic Regression**
(simplest model won — plausible given the weak/noisy structural signal and
small positive-class count; Random Forest and XGBoost are reported
alongside it, not hidden). Test split (3,084 samples, never touched before
the final run): accuracy 0.889, precision 0.164, recall 0.378, F1 0.229,
ROC-AUC 0.749, PR-AUC 0.125, MCC 0.197, Brier 0.040 (down from 0.178
pre-calibration). These are **modest, honest numbers** — real above-chance
signal (ROC-AUC) but weak precision/recall, consistent with published
results on structural-feature-only vulnerability detection. Not a claim of
a reliable vulnerability detector.

`--smoke` mode (`python -m app.ml.train_c --smoke`) runs the full pipeline
on 500 samples in well under a second, for CI/pipeline sanity checks — it
never writes to the real `app/models/c/v1/` artifacts (a separate `app/models/c/_smoke_test/`
subdirectory), so a smoke run can never silently clobber the shipped model.

**Routing & fallback** (`ml/predictor.py`, `analysis/pipeline.py`): C files
route through this model when its artifacts are present and loadable;
if they're missing or fail to load for any reason, C transparently falls
back to the same heuristic structural scoring JS/C++/TypeScript already
use — never a crash, never a silently-degraded claim of ML backing.
`/api/model/info` and `/api/languages` report the real, live
`available`/`ml_available` state per language, and the Models page shows
each language's real card (synthetic vs. real-data vs. heuristic) side by
side rather than one global number.

## Phase 7b — Python/JS on real CVEfixes data (completed, not promoted)

The Phase 7 journey end to end: **heuristic structural scoring** (JS/C++ at
launch) → **synthetic bug-injection training** (Python's `v1_synthetic`,
~530 hand-injected-mutation samples - easy, structurally obvious bugs) →
**real-world data for C** (`v1`, DiverseVul, ~23k real functions - modest
but genuinely above-chance signal, ROC-AUC 0.749) → **real-world data for
Python/JS** (`v1_cvefixes`, CVEfixes before/after-fix pairs - real data,
an honest *negative* result, kept registered but inactive). Python's
real-data model (11,702 rows, 417 projects) scores ROC-AUC 0.606 / PR-AUC
0.253 / MCC 0.141; JavaScript's (14,064 rows, 551 projects) scores ROC-AUC
0.510 / PR-AUC 0.188 / MCC 0.009 - essentially no better than chance. Both
also show an **inverted paired accuracy** (Python 5.9%, JavaScript 10.9%:
see each version's `model_card.md` for the diagnosis - structural features
read a fix's added validation/error-handling as "riskier" than the
vulnerability it replaced). Decision: keep `v1_synthetic`/heuristic active
for both languages rather than promote a real-data model that underperforms
the current fallback; `python/v1_cvefixes` and `javascript/v1_cvefixes`
stay registered as reviewable, non-serving candidates. This progression -
not any single model's accuracy number - is the actual research
contribution: a reproducible, honestly-evaluated comparison across
heuristic, synthetic, and two independent real-world vulnerability
datasets, with a negative result reported as such rather than hidden.

## Explainability

Per-finding: WHAT/WHY/WHERE/IMPACT/FIX (`ml/explainer.py`) + confidence.
Per-function hotspot: complexity/nesting/structure reasons + ML probability.
Feature importance: `app/models/python/v1_synthetic/feature_importance.json` (dashboard: Model info).

## Repair evaluation metrics (spec §30)

`analysis/verify_fix.py` emits before/after: security score, bug probability,
findings count → Fix Success Rate / Verified-Fix Rate / vulnerability
reduction are computable from any batch run (see `tests/test_platform.py`
for per-rule verified cases: SQLi, eval, mutable default, C gets).

## Remaining real-data gap & GNN

C is served from real data (DiverseVul). Python and JavaScript were both
*trained* on real data too (CVEfixes, Phase 7b above) but still *serve*
from synthetic bug-injection data / a pure heuristic respectively, by
deliberate decision - the real-data versions underperformed and are kept
as inactive candidates, not silently dropped. `app/models/registry.json`
is the single source of truth for what's actually active per language.
GNN roadmap: PyTorch Geometric Graph Attention network over the AST with
XGBoost as ensemble baseline (we do not claim a trained GNN today) - see
`docs/DEEP_MODEL_PLAN.md` for the nearer-term stronger-model path
(fine-tuned UniXcoder/CodeBERT), which is written and ready to run but not
yet executed.
