# Deployment — CodeGuardian AI

## Phase 8 verification status - read this before trusting "it builds"

Docker was **not installed** in the environment this phase was built in
(no `docker`, `podman`, or `colima` binary, no Docker Desktop app) - so the
Dockerfiles and `docker-compose.yml` below were written and carefully
reviewed, but **`docker build` / `docker compose up` were never actually
executed.** What WAS verified, as the closest available substitute:

- `backend/requirements-lock.txt` installs cleanly into a completely fresh
  venv (not reusing any existing environment), and the full backend test
  suite (309 tests) passes against that fresh install - the same
  dependency-resolution step the backend Dockerfile's builder stage does.
- Every tree-sitter-* package (the one native-extension dependency in this
  stack) ships prebuilt manylinux/musllinux wheels on PyPI for both amd64
  and arm64, checked directly against PyPI's file listing - this is why
  the Dockerfile's builder stage installs no C toolchain.
- `frontend`: `npm ci` + `npm run build` (the exact commands the frontend
  Dockerfile runs) were run directly and succeed.
- `docker-compose.yml` parses as valid YAML with the expected three
  services (verified with Python's `yaml` module, since no `docker compose
  config` was available to validate it the normal way).

**NOT verified, because Docker itself wasn't available:** that the images
actually build end-to-end, that the non-root user/`chown` layout works at
runtime, that nginx correctly serves the SPA and proxies `/api/`, that the
Docker healthchecks fire correctly, or that the `backend-runner` hardened
profile's `read_only`/`tmpfs`/`cap_drop` settings actually work together
without Docker refusing to start the container (a real risk with
`read_only: true` combinations - this specific combination has not been
exercised). **Run `docker compose up --build` yourself before relying on
this** - if anything fails, the two most likely culprits are a missing
directory `chown` in the Dockerfile or a `read_only`/tmpfs path the app
actually needs that isn't covered yet.

The Playwright screenshots in `docs/screenshots/v2/phase8/` were captured
against the **local dev servers** (`uvicorn`/`vite dev`), not containers,
for the same reason - they prove the application-level behavior (the
`CG_ENABLE_RUN_CODE=false` notice, `/api/health/ready`'s new field) is
correct, not that the container packaging is.

## Local: Docker Compose (the fastest path to "it's running somewhere")

```bash
cp .env.example .env    # fill in whatever optional vars you want - every one has a safe default
docker compose up --build
```

- Frontend: http://localhost:5173
- Backend: http://localhost:8000 (docs at /docs, readiness at /api/health/ready)
- Both images are built locally by this command - nothing is pulled from a
  registry, nothing is pushed anywhere.

Run Code enabled, in the hardened container (optional, see docs/SECURITY.md):

```bash
docker compose --profile hardened up backend-runner
```

## One concrete real target: backend on Render, frontend on Vercel

Picked because both have a genuinely free tier, both build directly from
a Dockerfile (no platform-specific build magic to maintain in parallel
with docker-compose), and the split (stateless frontend CDN + one
long-lived backend process) matches this app's actual architecture.

### Backend → Render (Web Service, Docker)

1. Push this repo to a GitHub remote **you control** (this project's own
   automation never does this - see the standing rule in CLAUDE.md).
2. Render dashboard → New → Web Service → connect the repo → set
   **Root Directory: `backend`**, Render auto-detects the `Dockerfile`.
3. Environment variables (Render's dashboard, not committed): everything
   in `.env.example`'s Phase 8 section, plus `GITHUB_TOKEN`/`LLM_API_KEY`
   if you want those features live. At minimum for a safe public demo:
   ```
   CG_CORS_ORIGINS=https://<your-vercel-app>.vercel.app
   CG_ENABLE_RUN_CODE=false
   CG_RATE_LIMIT_PER_MINUTE=60
   CG_MAX_REQUEST_BYTES=2000000
   ```
4. **Health check path**: `/api/health/ready` (not `/api/health`) - this is
   the endpoint that actually re-attempts loading every registered model,
   so Render won't route traffic to an instance whose model files failed
   to come along in the image.
5. **Persistent disk**: attach a Render Disk mounted at `/app/data` if you
   want scan history to survive restarts/redeploys (otherwise SQLite
   starts fresh each time the container is recreated - a free-tier
   instance usually doesn't have a disk, which is a fine tradeoff for a
   demo, worth knowing about for anything else).
6. Note your service URL (`https://codeguardian-api.onrender.com`-style) -
   the frontend needs it next.

### Frontend → Vercel (static)

1. Import the repo, **Root Directory: `frontend`**, framework preset Vite.
2. Build command `npm run build`, output directory `dist` (Vercel's Vite
   preset already defaults to this).
3. One environment variable, set in Vercel's project settings **before**
   building (Vite env vars are inlined into the static bundle at build
   time, not read later): `VITE_API_BASE_URL=https://<your-render-url>`
   (`frontend/src/api.js`'s `BASE` constant reads this; empty/unset means
   same-origin, which is what docker-compose's nginx proxy uses instead).
4. Deploy. Vercel's own CDN/HTTPS/custom-domain handling covers the rest -
   nothing else to configure for a static SPA.

### Rolling back a model registry version

No redeploy needed for this specifically: `app/models/registry.json` is
what `predictor.py` reads to decide which version directory to load per
language. To roll back:

1. Edit `registry.json`'s `"active"` field for the affected language back
   to the previous version string (the old version's directory is still
   on disk/in the image as long as you haven't deleted it).
2. Redeploy (or, for a non-containerized dev server, just restart the
   process - `Predictor()` re-reads the registry on every process start,
   not lazily at some later point).
3. `GET /api/health/ready` confirms which version actually loaded.

This is why Phase 7 built the registry as versioned directories instead of
overwriting one fixed path per language - a bad model is a one-line config
edit to undo, not a code revert.

## Database: SQLite today, Postgres path (documented, not implemented)

Current schema (`app/storage.py`, SQLite via the stdlib, no ORM): three
tables, `scans`, `repositories`, `file_cache` (an older doc round
mistakenly said "two tables" - it's three as of the repository-scan
caching work). No `user_id`/`owner` column anywhere - **confirmed**: scan
history has no per-user concept at all today. Deploying this publicly
without adding auth means every visitor sees every other visitor's scan
history (see "Auth", below).

**Why SQLite is fine for now**: single backend process, modest write
volume (one row per analysis/scan), file-based so it needs zero
additional infrastructure for the demo/single-instance deployment this
project targets.

**When to move to Postgres**: the moment you run more than one backend
process/instance (SQLite's file-level locking does not coordinate across
separate containers/machines), or want real per-user data isolation (the
auth work below naturally wants a real `users` table with foreign keys,
which is exactly what a relational server does well and SQLite's
file-per-deployment model doesn't).

**Concrete migration approach, when that day comes:**

1. Add `psycopg[binary]` (or `asyncpg` if the API moves to async DB calls)
   to `requirements.txt`/`requirements-lock.txt`.
2. `app/storage.py`'s `_conn()` is the ONE place that opens a connection -
   swap it for a Postgres connection (reading `DATABASE_URL` instead of
   `CG_DB_PATH`) behind the same function signature; every caller in this
   file already goes through `_conn()`/`init()`, so this is a contained
   change, not a rewrite of the calling code.
3. Translate the three `CREATE TABLE IF NOT EXISTS` statements to Postgres
   DDL - straightforward, since nothing here uses SQLite-specific types
   (`INTEGER PRIMARY KEY AUTOINCREMENT` → `SERIAL PRIMARY KEY` /
   `GENERATED ALWAYS AS IDENTITY`; `*_json TEXT` columns → `JSONB`, which
   also unlocks querying into them instead of just storing opaque blobs).
4. The one existing migration pattern in this file (`ALTER TABLE
   repositories ADD COLUMN commit_sha TEXT`, guarded by a
   `PRAGMA table_info` check) should become a real migration tool at this
   point - Alembic is the standard choice for a SQLAlchemy/psycopg stack,
   and would also finally give this project down-migrations, which the
   current ad hoc `ALTER TABLE` approach doesn't have.
5. If adding auth at the same time (see below), add the `users` table and
   a `user_id` foreign key on `scans`/`repositories` as part of this same
   migration, not a separate one - retrofitting ownership onto rows that
   were never scoped to anyone is the part of this migration actually
   worth planning for, not the SQL dialect differences.

## Auth: not implemented, concrete plan if this is ever made public

Simplest viable option: a single **API key** checked via a FastAPI
dependency on every route (`Authorization: Bearer <key>`, compared against
`CG_API_KEY` env var with `secrets.compare_digest` to avoid a timing
side-channel) - enough to stop anonymous internet traffic from hitting a
demo instance, without building real user accounts. This is a few hours of
work: one dependency function, one env var, update the frontend to send
the header (read from a build-time env var, same pattern as the backend
URL above).

If real multi-user separation is ever needed (not just "keep randoms
out"): a proper login (e.g. a managed auth provider - Clerk/Auth0/Supabase
Auth - rather than hand-rolling password storage) issuing a JWT, verified
the same way as the API key above, PLUS the Postgres `users` table and
`user_id` foreign keys from the migration plan above. Scan history
(`storage.history()`, `storage.repository_history()`) would then filter by
the authenticated user's id - today those functions have no such filter
and will keep returning every row that exists.

## CI (`.github/workflows/`)

Three jobs, all config-only in this repo - **not connected to a real
GitHub remote** (see this project's standing rule: no pushes, no remote
automation triggered by this assistant):

- `codeguardian` - the pre-existing self-scan quality gate.
- `ml-smoke` (Phase 7) - trains every language on a tiny fixture, runs the
  model-registry parity tests.
- `backend-tests` / `frontend-tests` / `docker-build` (Phase 8) - the full
  pytest suite, the full Vitest suite + Vite build, and a build of both
  Dockerfiles (not a push to any registry) - fails the workflow on any
  regression in any of the three.
