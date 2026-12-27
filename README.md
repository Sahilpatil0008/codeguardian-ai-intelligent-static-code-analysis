# 🛡️ CodeGuardian AI

**Intelligent Static Code Analysis, Bug Prediction & Verified AI-Powered Code Repair**

Final Year B.Tech (AI & ML) Project — Team `AIML_(E)R_75`

---

## 🌐 Live Demo

- **App:** https://codeguardian-frontend-liard.vercel.app
- **Backend API:** https://codeguardian-backend-k4dl.onrender.com (interactive docs at `/docs`)

The AI Assistant's local-LLM responses depend on the maintainer's own machine staying online (it runs a local model behind a private tunnel, not a cloud LLM provider). When that machine is offline, the Assistant **gracefully falls back to a fast, fully deterministic built-in engine** — with no loss of core functionality: static analysis, ML risk scoring, security findings and auto-fix all work identically either way.

> The backend runs on Render's free tier and spins down after inactivity — the first request after a quiet period can take 30–50s to wake up.

## What this is

CodeGuardian AI is a static-analysis and bug-prediction platform for **Python, JavaScript, C and C++**. It parses source with real Tree-sitter grammars (code is never executed to analyze it), extracts 45+ structural/AST features per function, runs a CWE-mapped security and correctness rule engine, predicts per-function defect probability with a trained model, scores overall code quality across five transparent dimensions, and explains every finding in plain language with a concrete, **verified** auto-fix. It analyzes a single file/snippet or an entire public GitHub repository, and ships a context-aware assistant that can run on a local LLM (e.g. via Ollama) or fall back to a deterministic engine with zero network dependency.

## Features

- **Multi-language static analysis** — Python (29 rules), JavaScript (9), C (12), C++ (5 C++-specific rules plus the full C ruleset) — 55 distinct rules / 60 registered checks, generated from code, never hand-counted (`docs/RULES.md`).
- **ML defect prediction** — per-function bug probability from a trained model per language, honestly labelled where it's trained on synthetic bug-injection data vs. real-world data, with a real-data (DiverseVul) model active for C (`ML.md`).
- **Code quality scoring** — five transparent dimensions (security, reliability, maintainability, complexity, documentation) combined into a letter grade, with the formula shown in the UI.
- **Explainable findings + verified auto-fix** — every finding gets a plain-language explanation; auto-fix re-parses the result, confirms the finding is actually gone, and confirms no new findings or score regression before ever offering the fix (`docs/FIX_COVERAGE.md` lists exactly which rules have one).
- **GitHub repository scanning** — scan any public repo with caching, resumable partial scans, a secrets scan across all text files, and OSV.dev dependency checks (`GITHUB.md`).
- **Restricted code execution** — process-level isolation to actually run small snippets with real stdout, honestly labelled "restricted execution" rather than a hard sandbox (`SECURITY.md`).
- **AI Assistant** — a deterministic tool-calling agent by default; optionally backed by a local LLM (e.g. Ollama) with no cloud API key required, with a transparent per-message badge showing which engine actually answered.

## Screenshots

<table>
<tr>
<td width="50%">

**Overview dashboard** — quality gate, score grades, findings trend
<img src="docs/screenshots/v2/phase9/06-bug6-ui-shell.png" width="100%">

</td>
<td width="50%">

**Analyze** — single-file findings, ML bug probability, run code
<img src="docs/screenshots/v2/phase9/02-bug2-correctness-rules.png" width="100%">

</td>
</tr>
<tr>
<td width="50%">

**Repository scan** — repo-wide risk dashboard
<img src="docs/screenshots/v2/phase12/04_after_auto_reanalyze_dashboard.png" width="100%">

</td>
<td width="50%">

**Fix-All** — real before/after finding counts, downloadable patch bundle
<img src="docs/screenshots/v2/phase13e/02_fix_all_result_modal.png" width="100%">

</td>
</tr>
<tr>
<td width="50%">

**Assistant** — explains the score formula, built-in engine badge
<img src="docs/screenshots/v2/phase6/01-why-is-my-score-low.png" width="100%">

</td>
<td width="50%">

**Welcome** — splash screen with a WebGL shader background
<img src="docs/screenshots/v2/welcome-shader/welcome_shader_running.png" width="100%">

</td>
</tr>
</table>

## 🚀 Quick start

### Option A — run locally (2 terminals)

```bash
# Terminal 1 — backend (Python 3.13)
cd backend
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000

# Terminal 2 — frontend (Node 18+)
cd frontend
npm install
npm run dev            # → http://localhost:5173
```

Model artifacts ship with the repo. To retrain:

```bash
cd backend
python -m app.ml.train --lang python   # see ML.md for the full per-language train/eval workflow
```

### Option B — VS Code

Open the project folder in VS Code and use **Terminal → Run Task…**: *Install backend dependencies*, *Train ML model* (optional), *Run API server*, *Run tests*, *Frontend: install & dev server* — or **F5** to debug the backend with breakpoints.

### Option C — Docker

```bash
cp .env.example .env
docker compose up --build
# dashboard → http://localhost:5173   |   API → http://localhost:8000/docs
```

## 📖 Documentation

The rest of the technical detail lives in its own doc rather than duplicated here:

| Doc | Covers |
|---|---|
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | System design, pipeline, component diagram |
| [`API.md`](API.md) | Full REST API reference |
| [`ML.md`](ML.md) | Datasets, features, training/evaluation methodology, per-model metrics |
| [`SECURITY.md`](SECURITY.md) | Threat model, restricted-execution design, what "sandboxed" actually means here |
| [`GITHUB.md`](GITHUB.md) | GitHub repository scanning design |
| [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | Render/Vercel/Docker deployment, env vars, database notes |
| [`docs/RULES.md`](docs/RULES.md) | Full rule inventory, generated from code |
| [`docs/FIX_COVERAGE.md`](docs/FIX_COVERAGE.md) | Exactly which rules have an automatic fix |
| [`docs/FEATURE_CHECKLIST.md`](docs/FEATURE_CHECKLIST.md) | Every feature with an honest working/partial/not-done status and its proof |
| [`docs/VIVA_NOTES.md`](docs/VIVA_NOTES.md) | Honest per-phase talking points and limitations, viva-style |
| [`docs/SPEC_PRODUCT.md`](docs/SPEC_PRODUCT.md) | Original product specification |

## 🧪 Tests & quality gate

```bash
python scripts/check_all.py    # backend tests + frontend lint/tests/build, one pass/fail summary
```

Exact current counts are intentionally not hardcoded here (they drift every phase) — see `docs/FEATURE_CHECKLIST.md` for the real, per-feature test references, and `docs/BASELINE.md` for the last recorded full-suite run.

## ⚠️ Honest limitations

- **ML defect prediction is a structural signal, not proof of a bug** — the UI always frames it that way. The Python model is trained on synthetic bug-injection data; real-data (CVEfixes) Python/JavaScript models were trained and evaluated but **not promoted**, as a documented negative result (see `ML.md`).
- **No GNN or fine-tuned transformer** — `core/feature_extractor.py`'s graph-topology scalars are what a GNN would aggregate, distilled to scalars for fast inference; neither a GNN nor a fine-tuned code model has been implemented (`docs/DEEP_MODEL_PLAN.md` has a written-but-unexecuted plan).
- **Restricted execution, not a hard sandbox** — process-level isolation (rlimits, timeout, scrubbed env); an optional Docker-hardened runner exists but hasn't been verified by an actual container build in this environment (`docs/DEPLOYMENT.md`).
- **Memory-limit enforcement is platform-dependent** — `RLIMIT_AS` is only enforced on Linux; disclosed and `skipif`'d on macOS/Windows.

## 📚 References

- Tree-sitter — https://tree-sitter.github.io/tree-sitter/
- XGBoost — https://xgboost.readthedocs.io/
- FastAPI — https://fastapi.tiangolo.com/
- React — https://react.dev/
- Docker — https://docs.docker.com/
