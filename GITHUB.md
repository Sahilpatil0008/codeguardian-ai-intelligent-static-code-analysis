# GitHub Repository Scanning (v3)

## Why v2 failed and how v3 fixes it
Structured error taxonomy (INVALID_URL / BLOCKED_HOST / NOT_FOUND / AUTH_REQUIRED /
AUTH_FAILED / RATE_LIMIT / CLONE_TIMEOUT / TOO_LARGE / NETWORK / NO_SOURCE) replaces
raw exceptions. Default branch comes from the repo API (never assumes main/master).

## Security
- URL whitelist: github.com only (SSRF-safe); traversal/shell-like names rejected
- Archive read as a stream - never extracted to disk (no zip-slip)
- GITHUB_TOKEN via env only; never appears in UI, logs, errors or reports
- Limits: 40 files / 120 MB archive / 200 KB file / 120 s scan - partial scans are
  labelled PARTIAL with exact counts, never presented as complete
- Binary files detected by extension + null-byte sniff; node_modules/dist/build/venv skipped

## API
- POST /api/repository/validate - URL check before scanning
- POST /api/repository/scan - Server-Sent Events progress stream, then full result
- POST /api/analyze/github - non-streaming (compat)
- GET  /api/repository/{id} - stored scan | GET /api/repository/{id}/file?path= - redacted content

## UI
Live stage checklist (validate/metadata/download/analyze) + structured error cards
with retry; explorer = tree + file viewer with per-file findings; secrets masked.

All 15 mandated failure modes are covered by tests (mocked network): see
`tests/test_github_v3.py`.
