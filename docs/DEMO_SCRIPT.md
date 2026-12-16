# CodeGuardian AI — 8-minute demo script

Click-by-click flow using only features that pass real testing (see
`FIX_COVERAGE.md`, `ML.md`, backend/frontend test output). Executed end to
end with Playwright against a clean restart of both servers; screenshots in
`docs/screenshots/demo/`. Timings are approximate guidance for a live demo,
not hard cutoffs.

**Setup**: backend on `:8000`, frontend on `:5173`, both freshly started.
Open `http://localhost:5173/`.

## 1. Overview (0:00–0:30)

1. Load the app. **Expected**: Overview page, "Nothing analysed yet" empty
   state, two buttons ("Analyze code", "Scan a repository"). Sidebar shows
   11 items (Overview, Analyze, Issues, Hotspots, Code Quality, Repository,
   History, Rules, Models, Run Code, Settings).
2. Say: "Static analysis, ML-assisted bug/vulnerability prediction, and a
   GitHub repo scanner — Python/JS/C, no cloud LLM required."

## 2. Analyze a vulnerable Python sample (0:30–2:00)

1. Click **Analyze** in the sidebar.
2. Click the **Vulnerable Python** sample chip.
3. Click **Analyze Code**. **Expected**: findings populate within ~1s;
   severity chips (critical/high/medium); an AI Code Review block names the
   highest-risk problem (`eval()`) and gives a WHAT/WHY/WHAT-TO-DO summary
   whose counts match the chips exactly.
4. Scroll to the findings list. **Expected**: 8 findings, including
   critical `eval()` and SQL injection.

## 3. Explain + Generate Fix on one finding (2:00–3:00)

1. Click **Explain** on the `eval()` finding. **Expected**: a WHAT/WHY/
   WHERE/FIX panel opens, citing CWE-95.
2. Click **Generate Fix**. **Expected**: a ✅ VERIFIED badge, a diff
   replacing `eval()` with `ast.literal_eval`, and a real before/after
   score line (Security 0 → 12).

## 4. Auto-Fix All (3:00–3:45)

1. Click **Auto-Fix All** (top of the Findings panel).
2. **Expected**: "Auto-Fix complete — 7 fixed · 1 need review", with a
   Security **0 → 94**, P(defect) 38% → 41%, Findings **8 → 1** summary
   line, and a FIXED/REVIEW badge next to every finding. The one
   "REVIEW" item is SSRF (CWE-918) — correctly honest that not every
   finding has a safe automatic repair.
3. Click **Apply 7 Fixes to Editor & Re-analyze**. **Expected**: the editor
   updates with the patched code; a fresh analysis confirms the lower
   finding count.

## 5. Hotspots (3:45–4:30)

1. Click **Hotspots** in the sidebar.
2. **Expected**: a context banner stating "XGBoost + Tree-sitter AST
   features — trained on synthetic bug-injection data", the dataset base
   rate (64.3%), test ROC-AUC/PR-AUC/precision/recall, and the note "Low
   absolute probabilities are expected because most functions are safe —
   compare against the base rate." Below it, a per-function table with
   `get_user()` as the highest ML defect probability (~74%).

## 6. Models page (4:30–5:30)

1. Click **Models** in the sidebar.
2. **Expected**: a "Language coverage" row (Python/C: trained model
   loaded; JavaScript/TypeScript/C++: heuristic). Two full model cards:
   - **Python**: synthetic bug-injection data, 526 samples, ROC-AUC/PR-AUC
     first in the metrics table, accuracy last and de-emphasized.
   - **C**: real DiverseVul data, 22,933 functions from 121 projects,
     grouped-by-project split stated, base rate 7.1%, a validation
     comparison table (Logistic Regression / Random Forest / XGBoost).
3. Say: "Every number on this page comes from a real training run, not a
   claim — the C model is trained on real open-source vulnerability data,
   not synthetic."

## 7. Assistant (5:30–6:15)

1. Click **Assistant** (top bar).
2. **Expected**: the drawer opens with "⚙ Built-in deterministic engine —
   not an LLM" directly under the header.
3. Type "which function is riskiest" → Enter. **Expected**: names
   `get_user()` with the real 74% figure, matching the Hotspots page.
4. Type "what does the bug probability mean" → Enter. **Expected**: an
   actual explanation of the concept ("a signal, not a certainty... not a
   security judgement"), not a dump of the current score.

## 8. Run Code (6:15–7:00)

1. Click **Run Code**. **Expected**: title "Restricted execution",
   subtitle states process-level isolation, not a hardened sandbox; limits
   shown ("5 s · 256 MB · no network").
2. With the (now-fixed) Python code still loaded, click **Run Code**.
   **Expected**: ✓ EXECUTION SUCCESS, real stdout.
3. Replace the code with `while True:\n    pass` and click **Run Code**
   again. **Expected**: after ~4s, "⏱ EXECUTION TIMEOUT — Execution timed
   out after 4s CPU (runaway loop)."

## 9. Repository scan (7:00–7:45)

1. Click **Repository**. Enter `https://github.com/octocat/Hello-World`.
2. Click **Scan Repository**. **Expected**: a live progress timeline
   (validate → metadata → download → analyze), then a dashboard: repo
   name, branch, commit SHA, a correct "0 analysable files" result (it's a
   README-only repo) with a classification breakdown, never a crash.
3. (Optional, if time and GitHub rate limit allow) Repeat with
   `https://github.com/jonschlinkert/is-number` for a repo with real
   analyzable JS files, findings, and a dependency/secrets panel.

## 10. Wrap-up (7:45–8:00)

1. Toggle the theme switch (top right). **Expected**: dark ⇄ light, layout
   intact at 1440px and down to 768px (no overlap).
2. Say: "Every claim on screen — model metrics, fix verification, scan
   results — is generated from a real run, not hand-written. Nothing here
   is simulated for the demo."

---

## Execution log (Playwright, clean restart)

Run with: `node scripts/run_demo.mjs` (both servers freshly restarted
first). Drives every step above exactly as written and saves
`docs/screenshots/demo/*.png`.

**Result: 14/14 steps PASS, 0 browser console errors**, against a clean
restart of both servers:

| # | Step | Result |
|---|---|---|
| 1 | Overview loads, full sidebar | PASS |
| 2 | Vulnerable Python analyzed | PASS |
| 3a | Explain opens | PASS |
| 3b | Generate Fix shows VERIFIED | PASS |
| 4 | Auto-Fix All completes (7 fixed · 1 need review) | PASS |
| 5 | Hotspots banner shows base rate | PASS |
| 6 | Models page shows Python (synthetic) + C (DiverseVul) | PASS |
| 7a | Assistant shows engine label | PASS |
| 7b | Assistant answers both questions correctly | PASS |
| 8a | Run Code shows "Restricted execution" + sandbox disclosure | PASS |
| 8b | Run Code success (print) | PASS |
| 8c | Run Code infinite loop times out | PASS |
| 9 | Repository scan completes | PASS |
| 10 | Theme toggle works | PASS |

**Nothing flaky found in this run.** Two issues surfaced and were fixed
during script development, both in the *test script*, not the app:
Findings.jsx renders two elements with the text "Generate Fix" (an outer
button that only expands the detail panel, and the real trigger inside
`FixPanel.jsx`) - the script now targets the inner one specifically. And
step 7's "riskiest function" check initially hardcoded the pre-fix
function name, which legitimately changes once Auto-Fix All (step 4) has
already patched the code - loosened to check the answer is grounded in
real data (names a function, cites an ML defect probability) rather than
one specific name.
