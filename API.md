# API Reference — CodeGuardian AI 2.0

Base URL: `http://localhost:8000` · Interactive docs: `/docs` (Swagger)

## Analysis (v1 — unchanged contracts)

### `POST /api/analyze`
```json
{ "code": "def f(): ...", "filename": "x.py", "language": null }
```
→ full report: `summary` (risk, security score, counts, ai_summary),
`quality` (5 dimensions + formula), `risk` (overall + components + formula),
`metrics`, `findings[]` (with `priority`, explanation, fix), `hotspots[]`,
`model`. Language auto-detected from filename (python/js/c).

### `POST /api/analyze/file` — multipart upload (`file=@path.py`)
### `POST /api/analyze/github` — `{ "url": "https://github.com/o/r", "max_files": 40 }`
→ repository scan (languages %, avg scores, per-file findings, `stored_id`)
### `GET /api/languages` · `GET /api/samples` · `GET /api/health`

## Platform (v2)

### `POST /api/fix/generate`
```json
{ "code": "...", "filename": "db.py", "rule_id": "CG-S104", "line": 2 }
```
→ `{ decision: "VERIFIED"|"REJECTED", reasons[], before{}, after{},
changed_lines, description, patch_edits, fixed_code }`
(before/after: security, quality, bug_probability, findings, overall)

### `POST /api/fix/verify` — same request → re-verification verdict

### `POST /api/chat`
```json
{ "message": "fix the sql injection", "context": { "code": "...", "filename": "db.py", "report": {...} } }
```
→ `{ reply, agent, actions[], needs_confirmation? }`
Agents: repair · security · risk · explain · execution · repository · help

### `POST /api/code/run`
```json
{ "code": "print('hi')", "timeout": 5 }
```
→ `{ ok, blocked, stdout, stderr, exit_code, duration_s, memory_mb, error?{type,message,line} }`
Static screen blocks: subprocess/socket/os/eval/exec/file-IO imports.

### `POST /api/autocomplete` — `{ "code": "...", "cursor": 42 }`
→ `{ suggestions: [{ label, kind, score, insert? }], level: "L1" }`

### `GET /api/history?limit=50` — SQLite scan history (scores only, no source)
### `GET /api/repository/{id}` — stored repo scan (+ redacted file map)
### `GET /api/repository/{id}/file?path=src/app.py` — viewer content (secrets masked)
### `POST /api/export/sarif` — `{ "report": {...} }` → SARIF 2.1.0
### `GET /api/model/info` — metrics + feature importance + comparison experiment

## CLI (CI/CD)

```bash
python -m app.cli scan src/ --fail-on HIGH --min-score 75 --format sarif
# exit 0 = pass, 1 = gate breached, 2 = error
# env overrides: CG_FAIL_ON, CG_MIN_SCORE
```

## Configuration (`.env`, see `.env.example`)

`LLM_API_KEY/BASE_URL/MODEL` (optional) · `GITHUB_TOKEN` (optional) ·
`CG_FAIL_ON/CG_MIN_SCORE` · `CG_RISK_WEIGHTS` · `CG_QUALITY_WEIGHTS` ·
`CG_DB_PATH` · `CG_HISTORY_KEEP`
