# CodeGuardian AI — Upgrade Implementation Plan

> Companion to the v2.0 upgrade specification. Living document: statuses update as
> phases complete. Rule: **Correctness > Security > Explainability > Performance > UI polish.**

## 1. Feature inventory — existing vs. required

| # | Spec feature | Status before upgrade | Reused / extended | New modules |
|---|---|---|---|---|
| F1 | One-click intelligent correction (Explain→Fix→Apply→Verify) | Partial — static fix *snippets* in explainer catalog, not applied patches | `ml/explainer.py`, findings API | `analysis/repair.py`, `analysis/verify_fix.py`, `api/fix_routes.py`, Findings UI fix workflow |
| F2 | Hotspot engine (rich metrics + bars + sortable/filterable table) | Partial — prob/complexity/lines/params/reasons | `pipeline.py` hotspots, `Hotspots.jsx` | extra metrics (variables, branches), UI sort/filter |
| F3 | AI autocomplete (2-level) | **Missing** | — | `api/complete.py` (local engine + provider stub), Editor suggestion UI |
| F4 | High-end code intelligence (quality score, tech debt, smells, deps, arch graph) | Partial — raw metrics only | `feature_extractor.py` | `core/quality.py`, `core/deps.py` (manifest-based, no fabricated CVEs) |
| F5 | Sandboxed Run Code | **Missing** | — | `api/runner.py` (rlimits + static screen + timeout; container = documented prod path) |
| F6 | Full GitHub repo analysis (metadata, languages, tree) | Partial — flat file list | `api/github_scan.py` | repo store + tree + language stats |
| F7 | File viewer w/ masking + actions | **Missing** | — | repo file contents API + viewer UI, `core/redact.py` |
| F8 | Bug prediction engine + model comparison | Partial — XGBoost only | `ml/train.py` | `ml/compare.py` (LogReg vs RF vs XGBoost, full metrics) |
| F9 | Explainable AI (what/why/where/impact/fix + feature importance) | Partial — explanations exist, no per-finding importance | `ml/explainer.py` | feature-importance attribution per hotspot |
| F10 | CodeGuardian chatbot (intent router + action agents) | **Missing** | — | `api/chat.py` (deterministic router; LLM provider abstraction) |
| F11 | Repair agent (minimal patches + diff) | **Missing** | — | `analysis/repair.py` (deterministic, rule-aware minimal patches) |
| F12 | Fix verification agent (before/after, verified/rejected) | **Missing** | — | `analysis/verify_fix.py` |
| F13 | CI/CD + thresholds + SARIF | Partial — CLI gate + workflow, fixed thresholds | `cli.py`, workflow | `--min-score`, env thresholds, SARIF export |
| F14 | VS Code extension upgrade | Basic diagnostics | `ide-extension/` | quick actions (explain/fix via API) |
| F15 | Unified risk engine (transparent formula, configurable) | Implicit in `predictor.py` | `predictor.py` | explicit `core/risk.py` with documented weights |
| F16 | Before/after code health | **Missing** | — | verification payload powers UI |
| F17 | Project health report + exports | **Missing** | — | `api/report.py` (JSON/PDF-ready/SARIF) |
| F18 | Scan history | **Missing** | — | `storage.py` (SQLite, retention config) |
| F19 | Priority engine (severity×exploitability×confidence) | Partial — sorted by severity | `security_rules.py` | priority score in pipeline |
| F20 | DB/storage models | **Missing** | — | `storage.py` |

## 2. Phases (spec §31) — execution status

| Phase | Scope | Status |
|---|---|---|
| 1 | Stabilization — repo verified, 12/12 tests, FE build green | ✅ done (pre-upgrade) |
| 2 | Core intelligence — quality engine, risk engine, model comparison, priority engine, hotspot metrics | ✅ this release |
| 3 | AI — repair agent (minimal patches + diffs), chatbot with intent router, LLM provider abstraction | ✅ this release |
| 4 | Verification — re-analysis pipeline, before/after health, verified/rejected decision | ✅ this release |
| 5 | Developer tools — Run Code sandbox, autocomplete L1, repo explorer + file viewer + secret masking, history | ✅ this release (L2 AI completion = provider stub, documented) |
| 6 | Ecosystem — CI thresholds via env, SARIF export, VS Code quick actions | ✅ this release |
| 7 | Research — model comparison experiments + metrics tables in `ML.md` | ✅ this release |

## 3. Honest limitations (never fake functionality)

* **LLM provider**: `core/llm_provider.py` is an abstraction. With no key configured the
  chatbot/repair run on the **deterministic engine** (rule-aware, verifiable). A real LLM
  (OpenAI-compatible) plugs in via `LLM_API_KEY` + `LLM_BASE_URL` env vars.
* **Sandbox**: `api/runner.py` uses process isolation (rlimits: CPU/memory/timeout,
  scrubbed env, `-I` isolated interpreter, temp cwd) + a static danger screen. **Full
  container isolation (no-network namespace) is the production path** — documented in
  `SECURITY.md`; the runner interface (`run_isolated()`) is container-ready.
* **No fabricated CVE data**: dependency analysis reports manifest facts + pin hygiene;
  vulnerability feed integration is a documented extension point.
* **GNN**: not claimed anywhere. Model comparison covers Logistic Regression,
  Random Forest, XGBoost on the real trained dataset.
