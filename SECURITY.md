# Security Architecture — CodeGuardian AI 2.0

## Threat model

Inputs (code snippets, uploads, repository URLs) are **untrusted**. The system
never executes analyzed code; the only execution path is the isolated runner.

## Controls

| Risk | Control |
|---|---|
| Arbitrary code execution | Analysis is AST-only. `Run Code` uses `api/runner.py`: (1) static screen blocks OS/network/subprocess/eval imports & calls, (2) separate `python -I -S` process, (3) RLIMIT_CPU/AS/NPROC/FSIZE, (4) 5–15 s timeout, (5) scrubbed env + temp working dir |
| Container isolation | **Production path**: run the same `run_isolated()` inside a container (`--network none`, read-only FS, seccomp). The interface is container-ready; process-level sandboxing ships as the default |
| Path traversal | Repository scans never extract to disk paths from archive names; contents are read from the tar stream |
| Repo size abuse | MAX_FILES=40, MAX_FILE_BYTES=200 KB, tarball fetched once with 30 s timeout |
| SSRF | GitHub URL regex whitelists `github.com` hosts; downloads go to `codeload.github.com` only |
| Secret leakage | `core/redact.py` masks credential literals before storage/viewer; `CG-*` reports show line snippets only |
| Prompt/LLM abuse | LLM is optional and read-only; deterministic engine is default; LLM output never auto-applied |
| Fix safety | Every patch passes `verify_fix.py` (re-parse, finding-gone, no-new-findings, score regression checks). Unverified fixes are never applied |
| Rate/DoS | Input size caps on all endpoints; autocomplete debounced + cached; analysis is CPU-bounded (AST) |
| Secrets in config | `.env` only (`.env.example` documents keys); nothing hard-coded |

## CI/CD gate

`python -m app.cli scan <paths> --fail-on HIGH --min-score 75` exits `1` on
breach. Thresholds configurable via `CG_FAIL_ON` / `CG_MIN_SCORE` env — never
hard-coded. SARIF output integrates with GitHub Code Scanning.

## Honest limitations

* The runner's static screen is allow-list based — a determined coder can
  craft evasive code; the container path is the real boundary.
* Dependency vulnerability reporting requires a feed (OSV/GHSA) — we report
  manifest facts only and **do not fabricate CVE data**.
* No authentication layer in the OSS build (add a gateway/OAuth proxy for
  multi-tenant deployments).
