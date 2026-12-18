# AUDIT_V2 — Phase 0 (no code changes)

Date: 2026-12-18. Scope: Phase 0 of the "CodeGuardian AI master rebuild prompt V3". Audit only — nothing in this repo was modified while producing this document. All claims below are backed by a command, a file:line citation, or a live request/response captured during this audit.

## Missing inputs (blocks faithful V1-of-V3 execution)

The V3 prompt requires three inputs that **do not exist anywhere in this repository or its git history**:

- `docs/SPEC_PRODUCT.md` — not found (`find . -iname "*SPEC*"` returns only third-party `.venv` noise; no commit ever added it).
- `docs/SPEC_UI_V2.md` — not found, same check.
- `design-reference/` (ui2.html + two PNGs) — directory does not exist.

Per instruction from the user (confirmed interactively before this audit started): **proceed without them**. Consequence: every V3 instruction that cites a specific numbered part of these documents is **unverifiable: source spec missing**, and is marked as such below rather than guessed. This includes, non-exhaustively:

- "SPEC_PRODUCT Part 48" (old failures to reproduce)
- "SPEC_PRODUCT Part 34, test cases 1–6" (fixture suite)
- "SPEC_PRODUCT Part 46" (end-to-end acceptance test)
- "SPEC_PRODUCT Parts 2, 10, 13, 14, 18–22, 22, 23, 24, 25, 26, 32, 34, 39, 46, 47, 48, 49" generally
- "SPEC_UI_V2.md" visual target: graphite palette, 56px icon rail shell, "Code City" chart, the "no purple" grep check, Quality Gate banner spec, area-chart gradient rules

What this audit used instead: the **V3 prompt's own inline text** (which restates concrete acceptance criteria for the 7 reported bugs and the phase list in enough detail to act on) plus **the live code and live backend as ground truth**, since the old V1 `CLAUDE.md` narrative (119 tests, two DB tables, 16 rules, etc.) is stale and contradicted by the current tree (see below).

**Before Phase 1 can follow the full V3 prompt, the user needs to supply `SPEC_PRODUCT.md` and `SPEC_UI_V2.md` (and design-reference assets if they exist elsewhere).** Absent that, Phase 1 (P0 bugs) and Phase 2 (UI redesign) can still proceed against the bug list and reasonable design defaults, but anything tied to a specific spec part number cannot be graded against the original intent.

## 1. Baseline

```
cd backend && python -m pytest -q
→ 173 passed, 1 deselected, 1 warning in 24.90s
```
(The 1 deselected test is the `@pytest.mark.network`-marked live test, correctly skipped by default — this matches the V3 requirement to keep one optional live test.)

Note: this is already far above the V1 `CLAUDE.md` baseline of "119 passed" — the project has moved on substantially since that document was written. The V1 rule-count and DB-table claims in `CLAUDE.md` are also stale (see §3).

```
cd frontend && npm test -- --run
→ Test Files 11 passed (11), Tests 79 passed (79)

cd frontend && npm run build
→ vite build succeeded, 2961 modules transformed, dist/ produced (862.98 kB JS, 91.83 kB CSS)
```

Backend starts cleanly: `uvicorn app.main:app` → `GET /api/health` → `{"status":"ok","service":"codeguardian-ai","version":"2.0","model_loaded":true}`.

**Conclusion: the safety net (tests + build) is solid and green.** Phase 1 work can proceed without first fixing a broken baseline.

## 2. The 7 reported P0 bugs — reproduced against live code

### Bug 1 — Run Code is separate from the editor, clumsy input: **STILL PRESENT (partially)**

- Run Code is a standalone page/route, not embedded under the Analyze editor: `frontend/src/App.jsx:33` (`<Route path="/run" element={<RunCode />} />`), nav entry at `frontend/src/shell/LeftNav.jsx:20` (`{ to: '/run', ... label: 'Run Code' }`), separate from `/analyze` at `LeftNav.jsx:12`. `frontend/src/pages/Analyze.jsx` has zero references to `RunPanel`/`RunCode`/`PROGRAM INPUT` (`grep` returned nothing). So the single biggest ask in bug 1 — put Run Code directly under the Analyze editor, collapsible/resizable — is not done.
- Stdin handling itself is already well built, contrary to what the old narrative implies: `backend/app/api/runner.py` has a dedicated `input_required` / `input_error` status model (`runner.py:24-25`, `:114-124`), a `uses_stdin()` pre-scan for `input(`/`sys.stdin` (`runner.py:78-84`), and the frontend shows a "⌨ INPUT REQUIRED" / "✕ INPUT ERROR" banner with an explicit Program Input textarea (`frontend/src/components/RunPanel.jsx:6-7, 21, 82-88`). This already satisfies "PROGRAM INPUT REQUIRED instead of EOFError."
- **The exact symptom in the bug report reproduces live.** Live call to `POST /api/code/run` with the square-root program and stdin `"7\n"`:
  ```
  code: n = float(input("Enter a number: ")); import math; print(f"The square root of {n} is {math.sqrt(n)}")
  stdin: "7\n"
  → stdout: "Enter a number: The square root of 7.0 is 2.6457513110645907\n"
  ```
  Prompt and output are concatenated on one line exactly as described, because `input()`'s prompt has no trailing newline and the supplied stdin value is never echoed back (no PTY) — so there is no separate "prompt / supplied input / output" rendering, just raw `stdout` dumped into a `<pre>` (`RunPanel.jsx:146`: `{output.stdout && <pre className="run-out">{output.stdout}</pre>}`). exit_code, execution_time, memory_mb are present in the response, matching the metadata requirement.
- **Verdict: layout/placement bug fully present; stdin plumbing mostly present; output-ordering bug reproduces exactly as reported.**

### Bug 2 — Shallow analysis for the square-root program: **STILL PRESENT**

Live `POST /api/analyze` on the identical snippet returns:
```
summary.counts = {critical:0, high:0, medium:0, low:0, total:0}
security_score: 100, grade: A, bug_probability: 0.098
findings: []
```
i.e. zero findings for a function with an unguarded `float(input(...))` (ValueError on bad input) and an unchecked `math.sqrt` argument (ValueError on negative input). Rule inventory check confirms the gap: `backend/app/analysis/rules_correctness.py:189` (`RULES = [...]`) only registers `_rule_division_by_zero`, `_rule_unreachable_code`, `_rule_range_len`, `_rule_string_concat_loop`, `_rule_undefined_lookup`, `_rule_param_division` (lines 28, 67, 89, 104, 124, 157) — there is no rule for unguarded `int()/float()` conversion of `input()`, no rule for unchecked `math.sqrt`/`math.log`, no unused-import/unused-variable rule. "Undefined lookup" exists but is a different check (reads before assignment within a scope, not general undefined-name detection). **All of the specific rule gaps named in the V3 bug report are confirmed missing.**

### Bug 3 — Syntax errors silently handled, no finding with line/column: **STILL PRESENT, and worse than described**

Live `POST /api/analyze` on `if n > 3\n    print("big")` (missing colon):
```
parse_ok: false
syntax_error_lines: [2]
findings: []
summary: {counts: all 0, security_score: 100, grade: "A", bug_probability: 0.133,
          ai_summary: ["WHAT — No security or correctness issues were detected..."]}
```
`backend/app/analysis/pipeline.py:154` sets `has_syntax_errors=result.had_errors` into the aggregator and `pipeline.py:196` surfaces `syntax_error_lines` at the top level of the report — so the raw signal exists — **but it never becomes a `Finding`**, and nothing downstream reads it to suppress the "clean" narrative. The practical effect is worse than "no finding": **a file that does not even parse is graded `security_score: 100, grade: A` with an AI summary that says "no issues were detected."** There is also no column, only a line number (`syntax_error_lines: [2]`, a list of ints, not `{line, column}`).

### Bug 4 — GitHub repo section incomplete: **PARTIALLY PRESENT, PARTIALLY FIXED**

What already works (confirmed by reading `frontend/src/components/RepoExplorer.jsx`):
- Honest per-file classification exists: `backend/app/api/github_scan.py:297-319` `classify_file()` returns one of `ignored directory / ignored (lock file) / ignored (minified/generated) / asset / large file (N KB...) / source / configuration / documentation / data / unsupported format`, explicitly commented "Never pretends a doc is analyzed" (`:298`).
- Clicking any viewable file (`source`/`configuration`/`documentation`/`data`) does fetch and open real source via `fetchRepoFile` (`RepoExplorer.jsx:136-148`), and the UI distinguishes "SOURCE AVAILABLE · not analyzed (…)" (`RepoExplorer.jsx:285-289`) from "No stored content for this file type" (`:282-284`) — i.e. content-availability and analysis-state are *not* conflated here, contrary to the bug report's premise.
- Per-finding "Explain" works in the repo viewer (`RepoExplorer.jsx:298`, opens `IssueDetailPane`).

What is still missing, confirmed by code and by explicit UI copy:
- **No explicit status enum** matching `ANALYZED/AVAILABLE/UNSUPPORTED/BINARY/TOO_LARGE/IGNORED/ERROR` — the backend emits free-text classification strings instead (see above), and nothing distinguishes "source file that was skipped because the file cap was hit" from "source file that was analyzed" other than `counts.total > 0`, which is indistinguishable from "analyzed and clean."
- **No per-file Generate Fix / Apply Fix / Reject buttons.** `grep -rn "Generate Fix\|Apply Fix\|Reject" frontend/src/pages/Repository*.jsx frontend/src/components/Repo*.jsx frontend/src/components/repository/*.jsx` returns nothing. This is explicit by design, not an oversight: `frontend/src/components/RepoExplorer.jsx:296` passes `readOnly` to the `Editor`, `:343` passes `editable={false}` to `IssueDetailPane`, and `frontend/src/components/issues/IssueDetailPane.jsx:69` literally renders *"Interactive fix generation is only available from the Analyze page."* when `editable` is false.
- **No per-file "Analyze this file" action for skipped files** — `grep -rn "Analyze this file\|analyzeFile\|analyze_file"` across the repo components returns nothing.

### Bug 5 — Assistant gives irrelevant answers: **PARTIALLY FIXED, not the architecture V3 asks for**

- `backend/app/api/chat.py` is an intent router (`route_intent`, `:44`) dispatching to ~15 hand-written `_agent_*` functions (`_agent_security`, `_agent_repair`, `_agent_execution`, `_agent_repository`, `_agent_risk`, `_agent_explain`, `_agent_hotspot`, `_agent_verify`, `_agent_whatiswrong`, `_agent_cwedetail`, `_agent_whyrejected`, `_agent_beginner`, etc., `chat.py:93-372`), each given real `report`/`code`/`filename`/`selected` context and returning real UI actions wired to the app (`frontend/src/components/Assistant.jsx:12` — "actions are REAL buttons wired to the app via onAction"). It does cite real data from the current analysis rather than canned filler, and the response always carries an honest `engine` label (`chat.py:79`, defaults to `"deterministic"`).
- However this is still fundamentally a **fixed template router**, not the V3 Phase 6 architecture: there is no agent loop, no LLM tool-calling, and no callable tool surface (`list_findings`, `generate_fix`, `apply_fix`, `run_code`, `analyze_repository`, etc. as invokable tools). `backend/app/core/llm_provider.py` (60 lines) is a single one-shot `llm_chat(system, user)` text completion used only to *enhance prose*, with no tool/function-calling support — e.g. `_agent_execution` (`chat.py:164-171`) replies with text telling the user to click Run Code; it does not itself invoke the runner.
- **Verdict:** the irrelevant-answer / `{fn}`-placeholder class of bug from the old audit appears fixed, but Phase 6 of V3 ("agent loop" with real tool calls) has not been built yet — this phase's scope is still fully open.

### Bug 6 — UI quality: **cannot be judged against the missing spec; described factually**

- Shell exists: `frontend/src/shell/AppShell.jsx`, `LeftNav.jsx`, `TopBar.jsx`, `CommandPalette.jsx`, `ThemeToggle.jsx`, `Breadcrumbs.jsx`.
- A shared `ui/` component library exists: `Badge, Button, Card, Checkbox, Dialog, Drawer, EmptyState, Kbd, Progress, RatingBadge, Select, Skeleton, Table, Tabs, Tooltip` (`frontend/src/components/ui/`), plus a `DesignSystem.jsx` page.
- Both a dark and light theme exist via `frontend/src/theme.css` + `useTheme.js`, with `docs/screenshots/*_dark.png` / `*_light.png` pairs already captured for most pages (overview, analyze, issues, hotspots, quality, repository, history, rules, models, run, settings, design_system).
- Pages cover: Overview, Analyze, Issues, Hotspots, Quality, Repository (+RepositoryDetail), History, Rules, Models, RunCode, Settings — i.e. most of the SPEC_PRODUCT page list already has a home, independent of whether it matches SPEC_UI_V2's exact visual language (unknown, spec missing).
- No judgment is made here on palette/purple/"Code City"/gradient rules since `SPEC_UI_V2.md` was never available to check against.

### Bug 7 — Model deployability: **PARTIALLY PRESENT**

- No versioned model registry. Current layout is flat: `backend/app/models/{metrics.json, feature_order.json, comparison.md, comparison.json, xgb_model.json, feature_importance.json}` for Python, and `backend/app/models/c/{metrics.json, feature_order.json, model.pkl, feature_importance.json}` for C. Neither matches the requested `backend/app/models/<lang>/<version>/` layout, and there is no `model_card.md` or `data_manifest.json` anywhere (`find backend -iname "*model_card*" -o -iname "*data_manifest*"` → empty).
- Deployment scaffolding already exists and should be reused, not rebuilt: `backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml` (backend + frontend services, backend healthcheck wired to `/api/health`), and `.github/workflows/codeguardian.yml` (one CI workflow file; contents not audited in depth here — Phase 8 should verify what it actually runs).

## 3. Source of truth for source code (repo → file → editor)

- **Analyze page** (`frontend/src/pages/Analyze.jsx`) holds its own local `code` string in component/app state, populated from the textarea or a sample; this is the only copy and is authoritative for that page. No sharing with Repository state.
- **Repository flow**: `github_scan.py` streams an SSE scan (`scan_repository_stream`, `github_scan.py:405`) that persists per-file results into SQLite (`backend/app/storage.py`, see tables below) keyed by `(repo, commit_sha, file_hash)`-style caching (`file_cache` table, `storage.py:83`), and returns a `repo.tree` + `repo.files` + `repo.file_classification` payload consumed by `RepoExplorer.jsx`. When a file is selected, `RepoExplorer.jsx:136-148` lazily fetches **actual stored source** via `fetchRepoFile(repo.stored_id, path)` — a second round trip, separate from whatever findings/metadata came back in the initial scan payload. This is a reasonable "lazy content, eager metadata" split, not obviously duplicated/divergent state — but it does mean a file's `findings`/`counts` (from the scan payload) and its `content` (fetched separately, possibly after a delay) are two independent fetches that could in principle race or go stale relative to each other; this audit did not find a concrete repro of that happening, so it is flagged as a **risk to watch in Phase 3**, not a confirmed bug.
- **Where state could contradict itself**: `RepoExplorer.jsx:267` falls back to literal string `'not analyzed'` when `counts.total` is 0 and `cls` is falsy, while `:287` separately renders `'SOURCE AVAILABLE · not analyzed (…)'` for non-source classifications — two different code paths producing overlapping "not analyzed" language from different conditions, which is exactly the kind of "analysis state vs. content state" ambiguity bug 4 warns about, even though it's not a crash or data-loss bug.
- **DB schema is no longer "two tables."** `backend/app/storage.py` defines three: `scans` (`:54`), `repositories` (`:69`), `file_cache` (`:83`). Any doc (including the old `CLAUDE.md`) claiming two tables is stale and should be corrected in Phase 6-equivalent doc sync work.

## 4. What works / what's reusable / what needs refactor

**Works and should be reused as-is:**
- Test/build baseline (173 backend, 79 frontend, build clean).
- Stdin-aware runner (`runner.py`) with `input_required`/`input_error` status modeling — just needs UI relocation (bug 1) and output-formatting fix, not a rewrite.
- Honest per-file classification in `github_scan.py:classify_file` — needs to be *mapped onto* the requested enum, not replaced.
- The three historical V1 patches are confirmed still in place and regression-safe: event-vs-string guard for repo scan resume (`AppStateContext.jsx:58`, `typeof resumeArg === 'string' ? resumeArg : undefined`), `resume_after` correctly sent (`api.js:204-210`), and (not independently re-verified live in this audit, but code present) explainer severity/placeholder fixes referenced by the git log (`7968ab8`, `87d60e5`).
- `ui/` component library, theming, shell, and the broad page set — a solid base for Phase 2 even without the exact SPEC_UI_V2 target.
- Docker/CI scaffolding already exists for Phase 8.

**Confirmed still broken (evidence above):**
- Run Code UX (placement + output interleaving) — bug 1.
- Missing correctness rules for input validation / unchecked math — bug 2.
- Syntax errors produce no finding and actively mislead with a fake "A" grade — bug 3 (this is the highest-value, cheapest fix: suppressing/overriding the summary when `parse_ok` is false should be a small, high-impact change).
- Per-file fix actions and a real status enum in Repository — bug 4.
- No agent/tool-calling architecture for the Assistant — bug 5 (full phase of work, not a quick fix).
- No versioned model registry / model cards / data manifests — bug 7.

**Needs refactor / consolidation:**
- `classify_file`'s free-text return values should become a closed enum shared between backend and frontend (today the frontend re-derives a `TYPE_OF()` mapping from free text in `RepoExplorer.jsx:88-96`, which is fragile — any backend wording change silently breaks frontend classification).
- `pipeline.py` summary generation needs a syntax-error short-circuit before it computes/reports a grade.

## 5. Most important blocker for Phase 1

Two independent blockers, both real:
1. **Process blocker (user-owned):** `SPEC_PRODUCT.md` / `SPEC_UI_V2.md` / `design-reference/` are still missing, so Phase 1 can fix the 7 bugs against the V3 prompt's own bug descriptions, but cannot be graded against the original fixture suite (Part 34) or acceptance test (Part 46) until those files are supplied.
2. **Technical priority (independent of the spec gap):** the syntax-error / fake-"A"-grade issue (bug 3) is the most misleading behavior found — it actively asserts code is clean when it doesn't even parse — and is also one of the cheapest to fix, so it's the recommended first fix in Phase 1.
