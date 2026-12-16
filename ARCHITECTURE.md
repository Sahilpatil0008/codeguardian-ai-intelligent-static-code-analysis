# Architecture — CodeGuardian AI 2.0

```
                     ┌────────────────────────────────────────┐
                     │        React Dashboard (Vite)          │
                     │ editor+autocomplete · fix workflow ·   │
                     │ run console · assistant · history ·    │
                     │ repo scanner · quality/hotspots        │
                     └───────────────┬────────────────────────┘
                                     │ /api (JSON)
                     ┌───────────────▼────────────────────────┐
                     │           FastAPI (routes.py)          │
                     │ analyze · fix/generate · chat · run ·  │
                     │ autocomplete · history · repos · SARIF │
                     └──────┬───────────┬───────────┬─────────┘
                            │           │           │
        ┌───────────────────▼──┐ ┌──────▼─────┐ ┌───▼──────────────┐
        │ Language registry    │ │ ML core    │ │ Platform services│
        │ (py · js · c packs)  │ │ XGBoost    │ │ repair+verify    │
        │ Tree-sitter parsers  │ │ compare    │ │ runner (sandbox) │
        │ generic extractors   │ │ explainer  │ │ chat router      │
        └───────────┬──────────┘ └──────┬─────┘ │ autocomplete L1  │
                    │                   │       │ storage (SQLite) │
        ┌───────────▼───────────────────▼───┐   └──────────────────┘
        │ Analysis pipeline                  │
        │ AST → features → ML prediction     │
        │ → rules (CWE) → priority → quality │
        │ → risk engine → explanations       │
        └────────────────────────────────────┘
```

## Module map

| Concern | Module | Notes |
|---|---|---|
| Parsing | `app/core/ast_parser.py` | Tree-sitter walkers, function extraction |
| Multi-language | `app/core/languages.py` | registry: python/javascript/c; generic metrics + hotspots |
| Features | `app/core/feature_extractor.py` | 45+ AST/graph features (Python ML path) |
| Rules | `analysis/security_rules.py`, `rules_js.py`, `rules_c.py` | 35 CWE-mapped rules |
| Pipeline | `analysis/pipeline.py` | orchestrates everything, adds quality/risk/priority |
| Quality | `core/quality.py` | 5 dimensions + transparent weighted overall |
| Risk | `core/risk.py` | unified risk + priority engine (env-configurable) |
| ML | `ml/dataset.py`, `train.py`, `predictor.py`, `compare.py` | bug-injection dataset, XGBoost, model comparison |
| Explain | `ml/explainer.py` | deterministic LLM-style explanations |
| Repair | `analysis/repair.py` | minimal deterministic patches (rule-aware) |
| Verification | `analysis/verify_fix.py` | re-analysis gate → VERIFIED/REJECTED |
| Assistant | `api/chat.py` | intent router + 6 action agents |
| Execution | `api/runner.py` | static screen + rlimited subprocess sandbox |
| Autocomplete | `api/complete.py` | L1 local engine (L2 = LLM provider stub) |
| Storage | `app/storage.py` | SQLite history + repo store (redacted, capped) |
| GitHub | `api/github_scan.py` | tarball scan + persistence for explorer |
| CLI/CI | `app/cli.py`, `.github/workflows/` | quality gate, SARIF, env thresholds |
| IDE | `ide-extension/` | VS Code diagnostics + quick actions |
| LLM | `core/llm_provider.py` | optional OpenAI-compatible enhancement |

## Fix verification pipeline (never trust generated fixes)

```
finding → repair.py (minimal patch) → apply to copy → re-analyze
        → checks: parses · target gone · no new findings · security ↑ · P(bug) ↓
        → VERIFIED (offer Apply) / REJECTED (reasons)
```

## Data flow guarantees

* Analysis is deterministic and side-effect free (no user code execution).
* Execution only via `runner.run_isolated()` (static screen + rlimits + timeout).
* Secrets redacted (`core/redact.py`) before any storage or viewer output.
* v1 API contracts unchanged; v2 only adds fields/endpoints.
