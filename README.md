# 🛡️ CodeGuardian AI

**An Intelligent Static Code Analysis, Bug Prediction & Automated Repair Platform**

> Predicts software bugs and security vulnerabilities **before code execution** by combining
> Tree-sitter AST parsing, machine-learning defect prediction, a CWE security rule engine,
> explainable AI findings, **verified automated repair**, sandboxed execution, a context-aware
> assistant, GitHub repository scanning and CI/CD quality gates — across Python, JavaScript and C.

**v3.0 highlights:** GitHub reliability overhaul (structured errors, SSE progress, default-branch detection, partial scans, repo explorer with tree + file viewer) · correctness engine (division-by-zero, unreachable code…) · CWE-22 & CWE-918 detectors · hotspots separate ML defect probability from security risk + model confidence · 70 tests.

**v2.0 highlights:** one-click verified fixes (before/after diff) · quality engine (5 transparent
dimensions) · unified risk engine + priority ranking · model comparison (LogReg/RF/XGBoost) ·
CodeGuardian Assistant chatbot (intent-routed agents) · isolated Run Code sandbox · editor
autocomplete · scan history & health trend · SARIF export · repo explorer with secret redaction.
Docs: [ARCHITECTURE.md](ARCHITECTURE.md) · [API.md](API.md) · [ML.md](ML.md) · [SECURITY.md](SECURITY.md) · [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md)

Final Year B.Tech (AIML) Project — Team `AIML_(E)R_75`
| PRN | Name |
|---|---|
| 22358020036 | Sahil Tanaji Patil |
| 22358020029 | Yash Pradip Kutal |
| 22358020039 | Yash Sanjay Pawar |
| 22358020027 | Sumit Sanjay Kondamangle |

---

## ✨ What it does

Paste code (Python · JavaScript · C), load a sample, or scan a public **GitHub repository** → CodeGuardian AI:

1. **Parses** it into an Abstract Syntax Tree with **Tree-sitter** (no execution).
2. **Extracts 45+ structural & complexity features** per function (cyclomatic complexity, nesting, branching topology / graph statistics of the AST, identifier stats, exception structure…).
3. **Predicts** a defect probability per function with a trained **XGBoost** model — highlighting *ML hotspots*.
4. **Detects** concrete vulnerabilities & bug patterns with a **35-rule engine** across languages (SQL injection, eval/exec, XSS, command injection, buffer overflows, memory leaks, TLS bypass, hardcoded secrets, bare excepts, mutable defaults, infinite loops…).
5. **Explains** every finding in natural language with **fix recommendations and patched code snippets** (offline template-based "LLM-style" engine — deterministic, no API key needed; pluggable for a real LLM later).
6. **Scores** the file: bug probability, security score (0–100), letter grade, risk verdict, and a narrative AI review summary.

### Project scope — fully implemented ✅

| Scope item (from project presentation) | Status |
|---|---|
| Early detection of bugs & vulnerabilities **before execution** | ✅ static AST analysis, code never runs |
| AI + static analysis + ASTs for intelligent bug prediction | ✅ Tree-sitter → 45+ features → XGBoost |
| Explainable AI insights + code-fix recommendations | ✅ every finding has explanation + patched code |
| **IDE integration** | ✅ VS Code extension (`ide-extension/`) — findings in the Problems panel, analyze-on-save |
| **GitHub repository integration** | ✅ `POST /api/analyze/github` + dashboard "GitHub Repo" tab |
| **CI/CD pipelines** | ✅ CLI quality gate (`python -m app.cli scan`) + `.github/workflows/codeguardian.yml` |
| **Multiple programming languages** | ✅ Python (full ML), JavaScript & C (AST rules + heuristic risk); pluggable registry for more |
| Real-time code review / enterprise use | 🔜 roadmap (VS Code on-save covers interactive use) |

## 🏗️ Architecture

```
┌──────────────────────────┐        ┌─────────────────────────────────┐
│  React Dashboard (Vite)  │  /api  │        FastAPI Backend          │
│  editor · gauges ·       │ ─────► │  ┌───────────────────────────┐  │
│  findings · hotspots     │  JSON  │  │ 1. Tree-sitter AST parse  │  │
└──────────────────────────┘        │  │ 2. Feature extraction     │  │
                                    │  │ 3. XGBoost prediction     │  │
                                    │  │ 4. Security rule engine   │  │
                                    │  │ 5. LLM-style explainer    │  │
                                    │  │ 6. Report aggregation     │  │
                                    │  └───────────────────────────┘  │
                                    └─────────────────────────────────┘
```

**Pipeline** (matches the methodology in the project presentation):
`Code input → Tree-sitter AST → Feature extraction → ML analysis (XGBoost) → Rule engine → AI explanations → Results dashboard`

## 📁 Project structure

```
codeguardian-ai/
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI app
│   │   ├── api/routes.py            # REST endpoints
│   │   ├── api/github_scan.py       # GitHub repository scanning
│   │   ├── core/ast_parser.py       # Tree-sitter parsing & walkers
│   │   ├── core/feature_extractor.py# 45+ AST/graph features
│   │   ├── core/languages.py        # multi-language registry (py/js/c)
│   │   ├── analysis/security_rules.py   # 16 Python rules
│   │   ├── analysis/rules_js.py     # 9 JavaScript rules
│   │   ├── analysis/rules_c.py      # 10 C rules (incl. memory leaks)
│   │   ├── analysis/pipeline.py     # full analysis orchestration
│   │   ├── ml/dataset.py            # self-supervised bug-injection dataset
│   │   ├── ml/train.py              # XGBoost training + metrics
│   │   ├── ml/predictor.py          # inference + risk aggregation
│   │   ├── ml/explainer.py          # LLM-style explanations & fixes
│   │   ├── cli.py                   # CI/CD CLI (build quality gate)
│   │   ├── samples.py               # demo samples (py/js/c)
│   │   └── models/                  # trained artifacts (committed)
│   ├── tests/test_api.py            # 12 tests (pytest)
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/
│   ├── src/…                        # React dashboard (editor + GitHub scan tabs)
│   ├── Dockerfile                   # Vite build → nginx
│   └── nginx.conf
├── ide-extension/                   # VS Code extension (Problems panel)
├── .github/workflows/codeguardian.yml  # CI quality gate
├── .vscode/                         # launch.json, tasks.json — ready for VS Code
└── docker-compose.yml
```

## 🚀 Quick start

### Option A — run locally (2 terminals)

```bash
# Terminal 1 — backend (Python 3.11+)
cd backend
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000

# Terminal 2 — frontend (Node 18+)
cd frontend
npm install
npm run dev            # → http://localhost:5173
```

The model artifacts ship with the repo. To retrain from scratch:

```bash
cd backend
python -m app.ml.train    # rebuilds dataset + model + metrics in app/models/
```

### Option B — VS Code (recommended for the team)

1. Open the `codeguardian-ai` folder in VS Code (extensions will be recommended automatically).
2. `Terminal → Run Task…`
   - **1. Install backend dependencies**
   - **2. Train ML model** *(optional — artifacts included)*
   - **3. Run API server**
   - **5. Frontend: install & dev server**
3. Or press **F5** → "CodeGuardian API (FastAPI)" to debug the backend with breakpoints.

### Option C — Docker

```bash
docker compose up --build
# dashboard → http://localhost:5173   |   API → http://localhost:8000/docs
```

## 🔌 API

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/analyze` | Analyze a snippet/file: `{ "code": "...", "filename": "x.py" }` — language auto-detected |
| `POST` | `/api/analyze/github` | Scan a public repo: `{ "url": "https://github.com/owner/repo", "max_files": 40 }` |
| `GET` | `/api/languages` | Supported language packs (python · javascript · c) |
| `GET` | `/api/samples` | Demo samples (vulnerable/buggy Python, vulnerable JS, vulnerable C, clean) |
| `GET` | `/api/model/info` | Training metrics + feature importance |
| `GET` | `/api/health` | Service + model status |

Interactive docs: `http://localhost:8000/docs` (Swagger UI).

## 🐙 GitHub repository scanning

Dashboard → **GitHub Repo** tab → paste any public repo URL (e.g. `karpathy/micrograd`).
The backend downloads the tarball, analyzes up to 40 source files across all supported
languages, and aggregates: repository risk verdict, average security score, per-file
breakdown with expandable findings and fixes.

```bash
curl -X POST http://localhost:8000/api/analyze/github \
  -H "Content-Type: application/json" \
  -d '{"url": "https://github.com/karpathy/micrograd"}'
```

## 🔁 CI/CD integration (quality gate)

The CLI scans files/directories and **fails the build** when risk crosses a threshold —
works in GitHub Actions, GitLab CI, Jenkins or any pipeline:

```bash
cd backend
python -m app.cli scan ../src --fail-on HIGH      # exit 1 = build blocked
python -m app.cli scan . --format json            # machine-readable output
```

A ready-made GitHub Actions workflow ships in `.github/workflows/codeguardian.yml`
(add it to any repo that contains the `backend/` folder, or call your hosted API).

## 🧩 VS Code extension (IDE integration)

`ide-extension/` — analyzes the active file through your local API and renders
findings in the **Problems** panel with AI explanations on hover. Analyze-on-save
is enabled by default.

```bash
# quickest: open ide-extension/ in VS Code and press F5 (Extension Development Host)
# or install permanently:
npm install -g @vscode/vsce && cd ide-extension && vsce package
code --install-extension codeguardian-ai-1.1.0.vsix
```

Settings: `codeguardian.apiUrl` (default `http://127.0.0.1:8000`), `codeguardian.analyzeOnSave`.

## 🌍 Multi-language support

| Language | AST grammar | Analysis |
|---|---|---|
| **Python** | tree-sitter-python | Full: 45+ features + XGBoost defect prediction + 16 rules |
| **JavaScript** | tree-sitter-javascript | AST rules (eval, XSS, child_process, secrets, …) + structural hotspots |
| **C** | tree-sitter-c | AST rules (gets/strcpy/sprintf, system, **memory-leak detection**) + structural hotspots |

Adding a language = register a `LanguagePack` in `app/core/languages.py` + a rule module —
the pipeline, dashboard, GitHub scanner, CLI and VS Code extension pick it up automatically.

Example:

```bash
curl -X POST http://localhost:8000/api/analyze \
  -H "Content-Type: application/json" \
  -d '{"code": "def f(x=[]):\n    x.append(1)\n    return x", "filename": "t.py"}'
```

## 🤖 How the ML works

**Dataset — self-supervised bug injection.** A corpus of 53 hand-written *clean* Python functions
is systematically mutated by 13 bug-injecting operators (off-by-one ranges, bare `except: pass`,
exception swallowing, resource leaks, removed guards, wrong boolean operators, removed returns,
infinite loops, `== None`, builtin shadowing, unreachable code, missing break, flipped
comparisons). Clean augmentations (renames, comments, import hoisting) teach the model that
incidental style is *not* a bug signal. Result: **~530 labeled function-level samples**,
fully reproducible from code (`app/ml/dataset.py`).

**Features (45+).** Per-function: complexity, branches, loops, try/except structure, returns,
calls, logging calls, pass statements, with-statements, comprehensions, magic numbers, nesting
depth, parameter count, mutable defaults, plus **graph statistics of the AST as a directed
graph** (node count, internal/leaf ratio, max/avg fan-out — the same topology a GNN aggregates,
distilled to scalars for fast, dependency-light inference) and identifier statistics.

**Model.** XGBoost gradient-boosted trees (700 estimators, depth 6). Current metrics
(held-out 20%, see `app/models/metrics.json` — refresh with `python -m app.ml.train`):

| Split | Accuracy | Precision | Recall | F1 | AUC |
|---|---|---|---|---|---|
| Train | 0.91 | — | — | 0.93 | 0.98 |
| Test | 0.64 | 0.71 | 0.68 | 0.69 | 0.69 |

**Aggregation.** Per-function probabilities are size-weighted into a file-level defect
probability, blended with rule-engine severity pressure → risk level (LOW→CRITICAL), security
score (0–100) and letter grade. Rule findings force the risk level up; the ML probability alone
must clear a higher bar.

## 🧩 Rule catalog (16 rules)

| ID | Severity | Detects | CWE |
|---|---|---|---|
| CG-S101 | critical | `eval` / `exec` / `compile` | CWE-95 |
| CG-S102 | high | unsafe `pickle` deserialization | CWE-502 |
| CG-S103 | high | shell/command injection (`shell=True`, `os.system`) | CWE-78 |
| CG-S104 | critical | SQL injection (direct + taint-lite concat tracking) | CWE-89 |
| CG-S105 | high | `yaml.load` without SafeLoader | CWE-502 |
| CG-S106 | medium | weak hashes (MD5/SHA-1) | CWE-327 |
| CG-S107 | high | TLS verification disabled (`verify=False`) | CWE-295 |
| CG-S108 | high | hardcoded secrets/credentials | CWE-798 |
| CG-B201 | high/med | bare except / swallowed exceptions | CWE-396 |
| CG-B202 | medium | mutable default arguments | — |
| CG-B203 | high | infinite `while True:` without exit | CWE-835 |
| CG-B204 | medium | file opened without context manager | CWE-404 |
| CG-B205 | medium | HTTP request without timeout | CWE-1088 |
| CG-Q301 | low | `== None` comparisons | — |
| CG-Q302 | low | over-long functions (>40 lines) | CWE-1073 |
| CG-Q303 | low | too many parameters (>6) | CWE-1073 |

Every finding ships with: natural-language explanation (what/why/risk), a concrete fixed-code
snippet, CWE/OWASP references, and a confidence score.

## ⚠️ Honest limitations (good viva discussion points)

1. **Synthetic training data** — bug injection learns *patterns of mutation classes*, not the
   full diversity of real-world defects; subtle semantic bugs (off-by-one, flipped comparison)
   remain hard from structure alone. **Upgrade path:** train the same pipeline on real labeled
   datasets such as **Devign** (C) or **CodeXGLUE Defect Detection** (Java).
2. **Single language** — Python only in v1. Tree-sitter makes adding C/Java/JS mostly a matter
   of per-grammar rule packs + retraining.
3. **GNN roadmap** — graph features are currently distilled scalar statistics. Next step:
   a Graph Attention Network (PyTorch Geometric) over the AST with the XGBoost score as a
   baseline ensemble member.
4. **Taint analysis is deliberately shallow** (one-step assignment tracking) to stay fast and
   explainable.
5. **Explanations are template-based** (deterministic, offline). A real LLM can be plugged in
   behind the same interface — the structure already separates findings from explanations.

## 🗺️ Roadmap

- [ ] GitHub PR / CI integration (webhook → `/api/analyze`)
- [ ] C/C++ & Java support (memory leaks, null derefs — per the original abstract)
- [ ] GNN model (PyTorch Geometric) ensembled with XGBoost
- [ ] Real LLM explanations (OpenAI/Gemini) with template fallback
- [ ] VS Code extension + historical trend charts

## 🧪 Tests

```bash
cd backend && python -m pytest -q     # 34 tests: API, multi-language rules, repair+verification,
                                      # chat router, sandbox runner, autocomplete, history, SARIF
```

## 📚 References

- Tree-sitter — https://tree-sitter.github.io/tree-sitter/
- XGBoost — https://xgboost.readthedocs.io/
- PyTorch Geometric (GNN, roadmap) — https://pytorch-geometric.readthedocs.io/
- FastAPI — https://fastapi.tiangolo.com/
- React — https://react.dev/
- Docker — https://docs.docker.com/
