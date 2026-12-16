# Implementation Audit — CodeGuardian AI (pre-v3)

Audited: frontend/, backend/app/, ide-extension/, .github/, tests/, all docs.

| Feature | Current implementation | Files | API | Status | Missing / required changes |
|---|---|---|---|---|---|
| Editor + presets | textarea editor, 5 language presets, finding line highlights | `Editor.jsx`, `App.jsx` | `/api/samples` | ✅ | — |
| Autocomplete L1 | keywords/builtins/file symbols/snippets, debounced | `api/complete.py`, `Editor.jsx` | `/api/autocomplete` | ✅ | L2 AI (provider stub exists) |
| AST parsing | Tree-sitter py/js/c, walkers, function extraction | `core/ast_parser.py`, `core/languages.py` | — | ✅ | more languages = registry entries |
| Features | 45+ AST/graph features | `core/feature_extractor.py` | — | ✅ | — |
| Security rules | 35 CWE-mapped rules | `security_rules.py`, `rules_js.py`, `rules_c.py` | — | ✅ partial | CWE-22, CWE-918, CWE-434 missing; correctness engine missing |
| Bug prediction | XGBoost + heuristic fallback, model comparison | `ml/*` | `/api/model/info` | ✅ | probability/confidence labeling |
| Hotspots | per-function P(bug), complexity, reasons | `pipeline.py`, `Hotspots.jsx` | `/api/analyze` | ⚠ | **ML probability vs security risk vs overall not separated**; no model confidence |
| Quality/Risk | 5-dim quality + weighted risk + priority | `core/quality.py`, `core/risk.py` | — | ✅ | risk "why" reasons list |
| XAI findings | what/why/impact/fix + refs + confidence | `ml/explainer.py` | — | ✅ | structured WHERE (function); key feature signals |
| Repair agent | 24 deterministic patch generators | `analysis/repair.py` | `/api/fix/generate` | ✅ | — |
| Verification | re-analysis gate, VERIFIED/REJECTED | `analysis/verify_fix.py` | `/api/fix/verify` | ✅ | — |
| Before/After | diff + health deltas | `FixPanel.jsx` | — | ✅ | fixed/remaining/introduced counts |
| Runner | static screen + rlimits + timeout | `api/runner.py` | `/api/code/run` | ✅ | error → fix wiring exists; runtime agent |
| Assistant | 6 agents, deterministic router | `api/chat.py`, `Assistant.jsx` | `/api/chat` | ⚠ | runtime/hotspot/verify/dependency agents |
| History | SQLite scans + trend | `storage.py`, `HistoryPanel.jsx` | `/api/history` | ⚠ | fixes generated/verified/rejected not tracked |
| **GitHub scan** | tarball download, flat file list, raw errors | `api/github_scan.py`, `RepoResults.jsx` | `/api/analyze/github` | ❌ **fragile** | see below |
| Repo explorer | stored contents, redaction | `storage.py` | `/api/repository/{id}` | ⚠ | no tree UI, no file viewer |
| CI/CD | CLI gate + thresholds + SARIF | `app/cli.py`, workflow | — | ✅ | — |
| VS Code ext | diagnostics + on-save | `ide-extension/` | — | ⚠ | quick-fix commands |
| Tests | 34 passing | `tests/` | — | ✅ | GitHub failure-mode tests |

## Why the GitHub feature fails today (root causes)

1. **Raw errors leak / crash UX** — `_download_tarball` raises `RuntimeError(str(exc))`
   → route returns `502 "repository scan failed: <raw exception>"`. No error taxonomy.
2. **No metadata call** — default branch never detected (assumes HEAD), no private-repo
   detection, no size pre-check → giant repos download fully before limits apply.
3. **No token support** — private repos return opaque 404s.
4. **No rate-limit handling** — 403s surface as generic failures.
5. **No progress UI** — single long request; users see only "Scanning…" and assume death.
6. **Timeouts unstructured** — 30 s urlopen cap → RuntimeError, no retryable flag.
7. **Partial scans not reported** as partial (cap silently truncates).

## v3 fix plan (GitHub first)

Structured failure contract `{success:false, error_type, message, retryable, hint}`
for every path; URL normalization + host whitelist (SSRF); metadata-first workflow
(default branch, size, private flag); GITHUB_TOKEN support (never surfaced);
rate-limit & 404 & timeout taxonomies; size limits → partial scan with counts;
binary/generated-file skipping; **SSE progress stream** with real stages; repo
**tree** + **file viewer**; zip-slip-safe (stream extraction, never on disk);
tests for all mandated failure modes (mocked network).


## v4 reliability pass — problems fixed (verified)

| # | Problem | Root cause found | Fix | Verified by |
|---|---|---|---|---|
| 1 | Generate Fix missing from main workflow | panel buried at bottom of expanded finding | [ⓘ Explain][⚡ Generate Fix] action buttons on every finding card + staged workflow UI (checklist → diff → before/after → Apply) | UI build + e2e |
| 2 | Assistant fix actions not working | buttons rendered with cursor:default, no handlers | actions wired: open-fix jumps editor, run-code scrolls, fix-all targets top finding; repair agent uses selectedFinding | test_assistant_fix_this_uses_selected_finding |
| 3 | GitHub files/code incomplete | silent 60-file/60KB storage caps; no notices | caps raised to scan limits (100/200KB) + truncation flags + explicit partial-content notice in viewer API | storage flags + viewer notice field |
| 4 | Wrong line jumps | stale findings kept highlighting edited code | source_hash (sha256[:16]) on every report; frontend hashes editor content; stale banner + highlights disabled + re-analyze CTA | hash equality test + UI wiring |
| 5 | Assistant too basic / generic advice | no selected-finding context; generic risk text | selectedFinding context for "fix this"; risk answers cite the actual top finding + point deltas | chat tests |
| 6 | UI unfinished | — | staged fix UI, structured summary sections, action buttons, history comparison | build + render test |
| 7 | Run Code unreliable | sandbox kills (SIGXCPU/SIGKILL) returned silently; JS/C samples disabled run with no explanation | signal-aware reasons; elapsed timer; explicit policy text + disabled reason | runner tests (timeout, CPU-kill, hello, blocked) |
| 8 | AI summary generic | single-paragraph template | 7-section structured review generated from actual data (ANALYZED/RESULT/MOST IMPORTANT/ALSO FOUND/HIGHEST-RISK FUNCTION/RECOMMENDED ORDER/VERIFY) | test_structured_ai_summary |
| 9 | Trust/consistency | — | severity vs confidence kept distinct; model_version exposed; decision-margin confidence documented; no fabricated SHAP | report fields test |
| 10 | State inconsistency | — | hash-based staleness, apply→auto re-analyze, fix workflow disabled when stale | UI wiring + apply flow e2e |

**74/74 tests passing.** Honest limitation kept: shell-fix (os.system→subprocess) may be REJECTED by
verification when the ML flags the rewrite as riskier — correct behavior, surfaced to the user.


## v5 stabilization — root causes found & fixed (all verified)

| Problem | Root cause discovered | Fix | Verified by |
|---|---|---|---|
| "Exception occurred in preexec_fn" (macOS) | `preexec_fn` is unsafe in multithreaded servers; macOS lacks working RLIMIT_AS | **removed preexec_fn entirely** — child applies its own limits via `-c` bootstrap (RLIMIT_CPU everywhere, RLIMIT_AS Linux-only); wall timeout via subprocess | TESTS A–F (hello, 35, NameError+x+line3, ZeroDivisionError, timeout, socket blocked) |
| `c = a + x` → "No findings" | no scope/symbol analysis existed | new `analysis/py_scope.py`: 2-pass scope resolver (defs per scope incl. params/with-as/except-as/imports/for-targets/comprehensions; refs checked vs scope chain + builtins; module-level order enforced). Grammar quirks fixed: `as_pattern` alias field, unstable `id(node)` → `node.id` | TEST C static + 4 no-FP guards (closures, classes, with-as, except-as) |
| literal `10 / 0` missed | div rule only covered len() divisors | literal-zero divisor rule (conf 0.97) | TEST D |
| SQL built from input() w/o execute missed (TEST E) | taint rule required execute() | external-input + interpolation + SQL shape → CWE-89 (high) without execute | TEST E |
| tiny samples scored Documentation 0 (misleading) | comment-ratio ×400 with no evidence | `documentation_evidence: limited|ok` flag surfaced to UI | session test |
| no analysis identity | — | `analysis_id` (uuid12) + `source_hash` on every report; findings bound to session | session test |

**88/88 tests** (14 new mandated acceptance tests). Remaining known limits (honest):
process-level sandbox (container path documented in SECURITY.md); shell-fix (os.system→subprocess)
may be REJECTED by verification when ML flags the rewrite — surfaced, not hidden.
