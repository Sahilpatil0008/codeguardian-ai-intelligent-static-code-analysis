# CodeGuardian AI: master prompt for Claude Code (VS Code)

Paste this whole file as your first message in Claude Code, with the project root `codeguardian-ai/` open. Work phase by phase. After each phase, stop, show me the results, and commit.

---

## 0. Who I am and what this is

I am a final-year B.Tech (AI & ML) student finishing **CodeGuardian AI – Intelligent Static Code Analysis and Bug Prediction System**. It is a FastAPI + React/Vite app that parses Python/JavaScript/C with Tree-sitter, extracts AST features, runs a rule-based security engine, predicts function-level defect probability with XGBoost, scores code quality, scans public GitHub repos, explains findings, suggests verified fixes, and has a restricted code runner. SQLite stores scans and repos.

An external examiner will compare the report, the demo and the source code, so **everything must be real, working and honestly described**.

## 1. Ground rules (apply to every phase)

1. **Inspect before changing.** Read the relevant files first. Do not rewrite working modules without a reason. Preserve existing API contracts unless you update the frontend and tests in the same change.
2. **Never fabricate.** No invented metrics, test results, dataset sizes or features. Every number in docs, UI or README must come from a generated artifact (metrics JSON, test output, a script).
3. **Tests stay green.** Baseline: `cd backend && python -m pytest -q` gives 119 passed on Python 3.13. Run it after every phase. Add tests for every new behaviour.
4. **Commit per phase** with a clear message. Do not add Co-Authored-By or any Claude credit to commits.
5. **Windows/macOS/Linux friendly.** No bash-only scripts without a Python equivalent.
6. **Explain simply.** After each phase, give a short "how to explain this in the viva" note (5–8 lines) in `docs/VIVA_NOTES.md`.
7. Keep scope realistic for a B.Tech project: no external paid services, and everything must run on a laptop (CPU only). Any download or training step must be re-runnable with one command.

## 2. Known facts from my audit (verify, don't trust blindly)

- Backend tests: 119 pass. Frontend builds with `npm run build`.
- **The README claims "70 tests" in one place and "34 tests" in another. Real count: 119.**
- Rule inventory: `security_rules.py` has 18 checks (10 security, 5 bug, 3 quality); `rules_c.py` has 11; `rules_js.py` has 9; `rules_correctness.py` has 6. Docs wrongly say 16 or 35 rules. Fix by generating the table from code (Phase 6).
- SQLite has only two tables, `scans` and `repositories`, with no foreign keys. The six-entity ER/class diagram in the report is a *logical* design.
- The XGBoost model is trained only on **synthetic bug-injection** data (about 526 samples, 45 AST features). Test accuracy is about 64%, ROC-AUC about 0.69, against about 91% training accuracy (overfit). `metrics.json` (526 samples) and `comparison.json` (527 samples) disagree. Python is the only language on the trained model; JS and C use heuristic risk.
- No GNN is implemented. Do not claim one.
- `frontend/package.json` does **not** include Tailwind, although the docs say Tailwind CSS. Styling is a hand-written `styles.css` (about 1000 lines). Either adopt Tailwind properly in Phase 4 or correct the docs.
- The Run Code panel says "sandboxed". The runner is process-level only (rlimits, timeout, scrubbed env, static screen). Rename UI/docs to "restricted execution" and offer a Docker-based mode.
- Three bugs I already found and patched, so confirm the patches are present (if not, re-apply):
  1. `frontend/src/App.jsx`: `onClick={runRepoScan}` passed the React click event as `resumeAfter`, which caused "Converting circular structure to JSON". `runRepoScan` must accept only a string resume token.
  2. `frontend/src/api.js`: `scanRepositoryStream` ignored its 4th argument, so resume never reached the backend. It must send `resume_after`.
  3. `backend/app/ml/explainer.py`: the AI review text said "8 critical, 8 high, 8 medium" (it used the total for every severity), showed random filler under "WHY IT MATTERS", and left a literal `{fn}` placeholder. These are fixed; add regression tests for all three.

## 3. Phase plan

### Phase 1: Baseline and safety net
- Run backend tests and `npm run build`; record results in `docs/BASELINE.md`.
- Confirm the three patches above; add regression tests (backend: summary counts per severity, no `{fn}` left in any explanation for every rule in the catalog; frontend: see Phase 4 testing).
- Add `scripts/check_all.py` that runs backend tests, frontend build and lint, and prints one pass/fail summary.

### Phase 2: Real data and a properly evaluated model (most important technical phase)

**Goal:** stop relying only on synthetic data. Train and honestly evaluate models on real labelled vulnerability/defect datasets, and wire them into the predictor with graceful fallbacks.

Candidate datasets (verify availability, licence and format when you download; adapt if a link changed):
- **CVEfixes**: function/method-level before-fix (vulnerable) vs after-fix code from real CVE fixes, multiple languages including Python, JavaScript and C. Primary source for Python and JS.
- **DiverseVul**: large C/C++ function-level vulnerability dataset.
- **Big-Vul** and **Devign** (the Devign split is in CodeXGLUE defect detection): C/C++ function-level labels.
- Optional for classic defect metrics: PROMISE/NASA-style CSVs, as a secondary comparison only.

Build it like this:
1. `backend/app/ml/data/` with one downloader/prep script per dataset (`prepare_cvefixes.py`, `prepare_diversevul.py`, ...). Each one:
   - downloads to `backend/data/raw/` (git-ignored) or accepts a local path, since some need a manual download; document that clearly;
   - extracts function-level samples with language and label (vulnerable = 1, fixed or clean = 0);
   - **deduplicates** (normalized-whitespace hash) and removes functions that are too long or too short;
   - writes a compact `backend/data/processed/<dataset>_<lang>.parquet` (or CSV);
   - prints counts per class and language.
2. Feature extraction: reuse `core/feature_extractor.py` (45 AST features) so training and inference use the *same* features. Add a few cheap, defensible features only if they help on validation (for example counts of risky API calls, string-concatenation-near-call). Keep `feature_order.json` in sync.
3. **Per-language models**: `xgb_python`, `xgb_javascript`, `xgb_c`, each with its own `feature_order.json`, `metrics.json` and `feature_importance.json` under `backend/app/models/<lang>/`. Keep the old synthetic model as a documented fallback and as a data-augmentation source, labelled as such.
4. **Evaluation protocol (this is what makes it defensible):**
   - Split **by project/commit/CVE**, not randomly per function, to avoid leakage (a function and its fixed twin must never straddle train/test). Use grouped stratified splits.
   - Train/validation/test. Choose hyper-parameters (Optuna or a small grid) and the decision threshold on validation only. Touch the test set once.
   - Compare Logistic Regression, Random Forest, XGBoost (optionally LightGBM). Report accuracy, precision, recall, F1, ROC-AUC, **PR-AUC and MCC**, plus confusion matrix and class balance. Handle imbalance with `scale_pos_weight` or class weights.
   - Calibrate probabilities (isotonic or Platt) and report a calibration curve and Brier score, since the UI shows "bug probability".
   - Write everything to `backend/app/models/<lang>/metrics.json` and one `docs/MODEL_CARD.md` generated by script: data sources, sizes, split method, metrics, known limitations.
   - **Do not promise accuracy.** Function-level vulnerability prediction from structural features is hard; honest results around 60–75% are realistic. If a result is weak, report it as it is.
5. Update `ml/predictor.py` to route by language, load the right model, expose model name, training data, test metrics and confidence through `/api/model/info`. Keep the heuristic path for unsupported languages, clearly labelled in the response.
6. UI: show "Model: <name> · trained on <dataset> · test ROC-AUC <x>" and a clear "ML signal, not proof of a bug" note. Never show a probability without that context.
7. Tests: fast unit tests use tiny fixtures (never the real datasets). Add a `--smoke` flag to training that runs in under 60 seconds on 500 samples. Add `python -m app.ml.train --lang python --dataset cvefixes` as the documented full run.
8. Update `ML.md` from the generated artifacts only.

### Phase 3: GitHub repository section (large overhaul)

Read `api/github_scan.py`, `api/routes.py`, `storage.py`, `RepoExplorer.jsx`, `RepoResults.jsx` and `tests/test_github_v3.py` first. Then:

1. **Input handling:** accept `owner/repo`, full URLs, `.git` suffix, `/tree/<branch>/<subpath>` and `/blob/` URLs; validate and normalise; clear errors for private, missing, empty and rate-limited repos.
2. **GitHub access:** optional `GITHUB_TOKEN` via `.env` (raises rate limits and enables private repos); use the default branch and **record the commit SHA** for every scan; handle 403/429 with a readable message and retry-after.
3. **File selection:** skip `node_modules`, `vendor`, `dist`, `build`, `.git`, minified/bundled/generated files, lock files and binaries. Configurable limits (max files, max file size, include/exclude globs, "include tests" toggle) exposed in the UI. Prioritise files by size/complexity when the cap is hit and tell the user exactly what was skipped and why.
4. **Performance:** analyse files concurrently (thread pool) with SSE progress events (stage, file i/n, elapsed). Cache results by `(repo, commit_sha, file_hash)` so re-scans are fast.
5. **Repository-level analysis:**
   - overall repo score and grade; language breakdown;
   - top risky files and functions (ML probability and security severity kept separate);
   - findings by severity, by rule and by CWE;
   - secrets scan across all text files (not only code files);
   - dependency manifest check for `requirements.txt` and `package.json` against the free OSV.dev API, with graceful offline fallback and a clear label.
6. **Explorer:** file tree with per-file severity badges, filter/sort/search, a file viewer with inline finding markers and "Explain" / "Generate Fix" per finding.
7. **Export:** JSON, SARIF and a Markdown/HTML report.
8. **History:** store each repo scan with commit SHA; compare two scans of the same repo (new/fixed findings, score trend). Add a migration-safe schema change in `storage.py` (still SQLite; add columns/tables carefully and update the docs that say "two tables").
9. **Resilience:** partial-scan state with a working "Resume" button (the backend supports `resume_after`), per-file error isolation (one bad file never fails the scan), a request timeout and a cancel button.
10. **Tests:** mock the GitHub HTTP layer (no network in CI). Cover URL parsing variants, rate limit, empty repo, huge repo cap, partial plus resume, cache hit, comparison, and the earlier "event passed as resume token" bug. Keep one optional live test marked `@pytest.mark.network`, skipped by default.

### Phase 4: UI redesign (attractive and fully working)

Keep React + Vite and the current API contracts. Goals: a professional, modern, demo-ready developer tool.

1. **Decide the styling stack.** Install and configure Tailwind CSS properly (so the docs become true), or keep the CSS and fix the docs. Prefer Tailwind plus a small design-token layer.
2. **Design language:** a refined dark theme *and* a light theme with a toggle (persisted); consistent spacing, type scale, radius and elevation; accessible contrast (WCAG AA); real icon set (`lucide-react`) instead of emoji; subtle motion; skeleton loaders; helpful empty and error states; responsive down to tablet width.
3. **Screens:**
   - **Overview / Analyze:** Monaco or CodeMirror editor with language auto-detect, inline finding markers and gutter icons, sample chips, drag-and-drop file upload; results as score gauges, severity chips and an explained AI review.
   - **Findings:** filter/sort/group by severity, rule and CWE; expandable detail with Explain / Generate Fix / diff preview.
   - **Hotspots and Quality:** function-level risk chart (Recharts) and the five quality dimensions with the formula shown.
   - **Repository:** the Phase 3 experience: scan form with options, live progress timeline, repo dashboard, file tree and viewer, compare view.
   - **Run Code:** relabel as "Restricted execution"; show limits; stdin input support.
   - **History:** score trend chart, search, re-open a past analysis, compare.
   - **Assistant drawer:** keep it, with working actions.
   - **About / Model info:** model card summary, rule inventory (generated), limitations.
4. **Reliability:** an error boundary per panel, normalised API errors, no raw exception text shown to users, and a `normalizeError` path for every request.
5. **Frontend tests:** add Vitest + React Testing Library. Include a regression test that clicking "Scan Repository" sends `{url, max_files, resume_after: null}` with no event object. Add a Playwright script `scripts/capture_screenshots.mjs` that runs the real app with sample data and saves screenshots of every screen to `docs/screenshots/` for the report.
6. Do not hide limitations: the UI wording must match reality (restricted execution, partial scans, ML = signal).

### Phase 5: Strengthen the partial modules
- **Fix generation and verification:** list which rules have real automatic fixes, add fixes for the most common ones (eval, pickle, shell, SQL concat, yaml.load, weak hash, TLS verify off, mutable default, bare except, requests without timeout), and keep the verify rules (re-parse, target finding gone, no new findings, score not worse). Show before/after in the UI. Add tests per fix.
- **Assistant:** pass the current analysis and the selected finding as context; deterministic answers by default; optional LLM provider via env only. Never claim live-LLM answers when offline.
- **Runner:** keep it, add an optional Docker mode (no network, read-only FS, memory/CPU limits) and document that process mode is not a hard sandbox.
- **CLI/CI:** make sure `cli.py` quality-gate and SARIF output work and are tested; verify the GitHub Actions workflow.

### Phase 6: Documentation and truth sync
- `scripts/rule_inventory.py` prints a table of **every registered rule** (id, language, category, severity, CWE) from the code registry, and writes `docs/RULES.md`. Replace all hand-written rule counts.
- Update README, ARCHITECTURE, API, ML, SECURITY and GITHUB docs from generated artifacts: real test count, real metrics, real rule counts, real DB schema (including any new columns/tables from Phase 3).
- `docs/VIVA_NOTES.md`: 30 likely viva questions with short, honest answers tied to the real code (model limits, synthetic vs real data, why grouped splits, two-table DB vs six-entity design, restricted vs sandbox, no GNN).
- `docs/FEATURE_CHECKLIST.md`: every feature with status (working / partial / not done) and the test or demo that proves it.

## 4. Definition of done

- `python scripts/check_all.py` is green (backend tests, frontend tests, build, lint).
- A fresh clone runs with: `pip install -r requirements.txt`, `npm install`, then two commands to start.
- Model cards, metrics and docs are generated from real artifacts and consistent everywhere.
- A GitHub repo scan works end to end on a real public repo (for example a small Python or JS project), including partial scan and resume.
- Screenshots of every screen exist in `docs/screenshots/`.

## 5. How to report back after each phase

1. What changed (files).
2. How I can verify it (exact commands, plus what I should see in the UI).
3. Test output summary.
4. What is still partial or risky.
5. Viva note for this phase.

**Start with Phase 1 now. Do not begin Phase 2 until I confirm.**
