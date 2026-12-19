# Security — CodeGuardian AI

Honest, specific answers about what this app's security posture actually
is, not a generic checklist. Written for Phase 8 (deployment readiness),
and should be kept in sync with `app/core/middleware.py` and
`app/api/runner.py` rather than drifting into aspiration.

## Run Code: "restricted execution", not a hard sandbox

The Run Code feature (`app/api/runner.py`) executes user-submitted Python
in a **separate OS process** with:

- `RLIMIT_CPU` / `RLIMIT_FSIZE` / `RLIMIT_NPROC` (and `RLIMIT_AS` on Linux -
  macOS's kernel refuses to lower it, so a polling RSS watchdog thread
  enforces the memory cap there instead; see the module docstring)
- a wall-clock timeout
- a scrubbed environment (no inherited secrets)
- no network access (enforced by a static AST screen that blocks
  `socket`, `urllib`, `requests`, `subprocess`, and similar modules/calls -
  see `BLOCKED_IMPORTS`/`BLOCKED_CALLS` in `runner.py`)
- a disposable temp workspace, deleted after the run

**This is process-level isolation, not a VM or a true sandbox.** It does
not use seccomp, gVisor, or a container boundary by itself - a
sufficiently creative Python sandbox-escape (there's a long public history
of these) could, in principle, defeat the static import/call screen. This
project is explicit about that distinction in its own UI copy ("restricted
execution", never "sandboxed").

### Production default: disabled

`CG_ENABLE_RUN_CODE` (default **true**, for local dev/demo convenience)
gates both `/api/code/run` and the Assistant's `run_code` tool (the same
check, `app.core.middleware.run_code_enabled()` - there's no way to reach
the runner through chat when the direct endpoint is disabled). Set
`CG_ENABLE_RUN_CODE=false` before exposing this app to anyone you don't
fully trust. The UI (`RunPanel.jsx`) shows a plain, calm notice - not an
alarming error - when the backend reports Run Code disabled, so this is
never a confusing dead button.

### If you need Run Code enabled: the hardened container path

`docker-compose.yml` includes an **optional** `backend-runner` service
(`docker compose --profile hardened up backend-runner`) - the same image
as `backend`, but with container-level hardening Docker itself enforces:

- `read_only: true` (root filesystem is read-only; the one writable path
  the app needs, `/app/data`, is a size-capped tmpfs instead)
- `cap_drop: ["ALL"]` - every Linux capability removed
- `security_opt: ["no-new-privileges:true"]`
- `pids_limit`, `mem_limit`, `cpus` - hard ceilings Docker enforces at the
  cgroup level, on top of (not instead of) `runner.py`'s own rlimits

**This is a separately deployable instance, not automatic request
routing.** Nothing in this compose file inspects a request and forwards
`/api/code/run` specifically to `backend-runner` - you'd configure that at
your reverse proxy (route that one path to `backend-runner:8000`, keep
everything else on `backend` with `CG_ENABLE_RUN_CODE=false`), or simply
run `backend-runner` as your *only* backend if the whole deployment is
meant to allow Run Code. Documenting this precisely, rather than implying
a request-splitting feature that doesn't exist, matters more than looking
more finished than it is.

**Further hardening not implemented here, if you need it:** gVisor
(`runsc`) as the container runtime, or a seccomp profile tighter than
Docker's default - both are host/runtime configuration outside what a
Dockerfile or compose file controls, and neither is set up in this repo.
If Run Code is ever exposed to genuinely adversarial users, treat the
above as a floor, not a ceiling.

## Network-facing hardening (Phase 8)

- **CORS**: `CG_CORS_ORIGINS` (default `*`, fine for local/compose use on
  one machine) - set to your real frontend origin(s) before any public
  exposure.
- **Request size limit**: `CG_MAX_REQUEST_BYTES` (default: no limit) -
  rejects oversized bodies before they're parsed (413).
- **Per-IP rate limit**: `CG_RATE_LIMIT_PER_MINUTE` (default: no limit) -
  an in-memory sliding window (429 + `Retry-After: 60`). Single-process
  only; see `app/core/middleware.py`'s docstring for the multi-instance
  caveat (needs a shared store like Redis, not implemented here).
- **Outbound call timeouts**: every outbound HTTP call this app makes
  (GitHub API in `github_scan.py`, LLM calls in `llm_provider.py`) already
  has an explicit timeout - verified present before Phase 8 started, not
  newly added.
- **Structured logs**: JSON lines to stdout (`app/core/middleware.py:
  configure_logging()`), level via `CG_LOG_LEVEL` - a container log driver
  can ship/parse these directly.

## Prediction monitoring: what is and isn't logged

`app/core/monitoring.py` logs, per model prediction: a timestamp, the
language, the probability the model produced, and inference latency -
**never code content, filenames, finding text, or any other request
data.** Disable entirely with `CG_DISABLE_MONITORING=1`.

## Authentication: there isn't any (today)

Every API route is open - no login, no API key check. That's acceptable
for local use and a controlled demo, and is explicitly **not** acceptable
for a public deployment. See docs/DEPLOYMENT.md's "Auth" section for the
concrete, not-yet-implemented plan (API key first, since it's the smallest
real change) and for confirmation of what's already true today: scan
history (`storage.py`) has no per-user concept at all, so if this were
deployed publicly without adding auth, every visitor would see every other
visitor's scan history. That is a real gap, stated plainly rather than
glossed over.

## Dependency pinning

`backend/requirements-lock.txt` pins exact versions for container builds
(`requirements.txt` stays the loose `>=` spec for local dev). This exists
because an unbounded `tree-sitter>=0.23` pin already caused a real,
reproduced behavior change mid-project (see
`tests/test_thread_safety.py`'s docstring) - a production build must not
be able to silently drift like that between builds.
