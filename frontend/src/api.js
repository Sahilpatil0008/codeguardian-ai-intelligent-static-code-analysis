// Empty by default: the app assumes it's served from the same origin as
// the backend (true for the nginx.conf /api/ proxy in docker-compose, and
// for local dev via Vite's own proxy). Set VITE_API_BASE_URL at BUILD time
// (it's inlined into the static bundle, like any Vite env var - setting it
// after a Vercel-style static build does nothing) for a split-origin
// deployment, e.g. frontend on Vercel, backend on a separate host.
const BASE = import.meta.env.VITE_API_BASE_URL || ''

/** Single source of truth for error messages. NEVER render an error object directly. */
export function normalizeError(error, fallback = 'An unexpected error occurred.') {
  if (error == null) return fallback
  if (typeof error === 'string') return error
  if (error instanceof Error) return error.message || fallback
  if (typeof error === 'object') {
    const d = error
    const found = d?.response?.data?.detail || d?.response?.data?.message ||
      d?.data?.detail || d?.data?.message || d.detail || d.message ||
      d.error_message || d.reasons?.[0] || d.error
    if (typeof found === 'string' && found.trim()) return found
    if (Array.isArray(found) && found.length && typeof found[0] === 'object') {
      // pydantic validation errors: [{loc, msg}]
      return found.map((v) => v.msg || JSON.stringify(v)).join('; ').slice(0, 300)
    }
    if (typeof found === 'object' && found !== null) return normalizeError(found, fallback)
    try { const s = JSON.stringify(found); return s && s !== '{}' ? s.slice(0, 300) : fallback }
    catch { return fallback }
  }
  return fallback
}

export async function analyzeCode(code, filename) {
  const res = await fetch(`${BASE}/api/analyze`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ code, filename }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || `Analysis failed (${res.status})`)
  }
  return res.json()
}

export async function fetchSamples() {
  const res = await fetch(`${BASE}/api/samples`)
  if (!res.ok) throw new Error('Could not load samples')
  const data = await res.json()
  return data.samples
}

export async function fetchModelInfo() {
  const res = await fetch(`${BASE}/api/model/info`)
  if (!res.ok) throw new Error('Could not load model info')
  return res.json()
}

export async function fetchLanguages() {
  const res = await fetch(`${BASE}/api/languages`)
  if (!res.ok) throw new Error('Could not load language list')
  return (await res.json()).languages
}

export async function fetchRules() {
  const res = await fetch(`${BASE}/api/rules`)
  if (!res.ok) throw new Error('Could not load rule inventory')
  return (await res.json()).rules
}

export async function fetchFixCoverage() {
  const res = await fetch(`${BASE}/api/fix/coverage`)
  if (!res.ok) throw new Error('Could not load fix coverage')
  return (await res.json()).fixable_rule_ids
}

export async function scanRepository(url, maxFiles = 40) {
  const res = await fetch(`${BASE}/api/analyze/github`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ url, max_files: maxFiles }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || `Repository scan failed (${res.status})`)
  }
  return res.json()
}

export function detectLang(filename) {
  const f = (filename || '').toLowerCase()
  if (f.endsWith('.js') || f.endsWith('.mjs') || f.endsWith('.cjs') || f.endsWith('.jsx')) return 'javascript'
  if (f.endsWith('.ts') || f.endsWith('.mts') || f.endsWith('.cts')) return 'typescript'
  if (f.endsWith('.tsx')) return 'tsx'
  if (f.endsWith('.cpp') || f.endsWith('.cc') || f.endsWith('.cxx') || f.endsWith('.hpp') ||
      f.endsWith('.hh') || f.endsWith('.hxx') || f.endsWith('.ipp')) return 'cpp'
  if (f.endsWith('.c') || f.endsWith('.h')) return 'c'
  return 'python'
}

// ------------------------------------------------- v2 platform APIs

export async function generateFix(code, filename, ruleId, line) {
  let res
  try {
    res = await fetch(`${BASE}/api/fix/generate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code, filename, rule_id: ruleId, line }),
    })
  } catch (e) {
    const err = new Error('Cannot reach the CodeGuardian API — is the backend running on :8000?')
    err.code = 'NETWORK'
    throw err
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    const detail = body.detail || body.error?.message || body.message
    const why = res.status === 404 ? 'Finding not found at that location — re-analyze first (the code may have changed).'
      : res.status === 422 ? 'Invalid fix request — the finding reference was malformed.'
      : res.status === 429 ? 'Rate limited — wait a moment and retry.'
      : res.status >= 500 ? 'The analysis backend failed while generating the fix.'
      : 'Fix generation failed.'
    const err = new Error(`${why}${detail && detail !== why ? ` (${detail})` : ''}`)
    err.code = `HTTP_${res.status}`
    throw err
  }
  const data = await res.json().catch(() => null)
  if (!data || typeof data !== 'object' || !('status' in data)) {
    throw new Error('The backend returned an unexpected response format for the fix.')
  }
  return data
}

export async function runCode(code, timeout = 5, stdin = null, language = 'python') {
  let res
  try {
    res = await fetch(`${BASE}/api/code/run`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(stdin === null ? { code, timeout, language } : { code, timeout, stdin, language }),
    })
  } catch {
    throw new Error('Cannot reach the CodeGuardian API — is the backend running on :8000?')
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    if (res.status === 403 && body.status === 'disabled') {
      // a plain, expected deployment state (CG_ENABLE_RUN_CODE=false) -
      // not an error, so it flows through as a normal result for RunPanel
      // to render calmly instead of as a thrown exception.
      return body
    }
    throw new Error(normalizeError(body.detail || body, 'Execution failed — the backend returned an error.'))
  }
  const data = await res.json().catch(() => null)
  if (!data || typeof data !== 'object' || !('status' in data)) {
    throw new Error('Execution failed — the backend returned an unexpected response.')
  }
  return data
}

export async function sendChat(message, context) {
  const res = await fetch(`${BASE}/api/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message, context }),
  })
  if (!res.ok) throw new Error('Assistant unavailable')
  return res.json()
}

export async function fetchHistory(limit = 50) {
  const res = await fetch(`${BASE}/api/history?limit=${limit}`)
  if (!res.ok) throw new Error('Could not load history')
  return (await res.json()).history
}

export async function fetchRepository(repoId) {
  const res = await fetch(`${BASE}/api/repository/${repoId}`)
  if (!res.ok) throw new Error(res.status === 404 ? 'Saved scan not found.' : 'Could not load repository scan')
  return await res.json()
}

export async function cancelRepositoryScan(scanId) {
  const res = await fetch(`${BASE}/api/repository/cancel`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ scan_id: scanId }),
  })
  if (!res.ok) throw new Error('Could not cancel scan')
  return await res.json()
}

export async function fetchRepositoryHistory(url, limit = 20) {
  const res = await fetch(`${BASE}/api/repository/history?url=${encodeURIComponent(url)}&limit=${limit}`)
  if (!res.ok) throw new Error('Could not load repository scan history')
  return (await res.json()).history
}

export async function exportSarif(report) {
  const res = await fetch(`${BASE}/api/export/sarif`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ report }),
  })
  if (!res.ok) throw new Error('SARIF export failed')
  return await res.json()
}

export async function fetchAutocomplete(code, cursor) {
  try {
    const res = await fetch(`${BASE}/api/autocomplete`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code, cursor }),
    })
    if (!res.ok) return { suggestions: [] }
    return await res.json()
  } catch { return { suggestions: [] } }
}


// ------------------------------------------------- GitHub v3 (SSE + explorer)

export async function scanRepositoryStream(url, maxFiles, onEvent, resumeAfter, options = {}) {
  const { includeTests = true, maxFileSizeKb = null } = options
  const res = await fetch(`${BASE}/api/repository/scan`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      url, max_files: maxFiles || 40, resume_after: resumeAfter || null,
      include_tests: includeTests, max_file_size_kb: maxFileSizeKb || null,
    }),
  })
  if (!res.ok) {
    // structured error body (error_type taxonomy)
    const err = await res.json().catch(() => ({}))
    throw Object.assign(new Error(err.message || `Scan failed (${res.status})`), { errorType: err.error_type, hint: err.hint, retryable: err.retryable })
  }
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let final = null
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const frames = buffer.split('\n\n')
    buffer = frames.pop()
    for (const frame of frames) {
      const line = frame.split('\n').find((l) => l.startsWith('data: '))
      if (!line) continue
      const evt = JSON.parse(line.slice(6))
      if (evt.stage === 'done') { final = evt.data }
      else if (evt.stage === 'error') {
        throw Object.assign(new Error(evt.message || 'Scan failed.'), {
          errorType: evt.error_type, hint: evt.hint, retryable: evt.retryable,
        })
      } else { onEvent(evt) }
    }
  }
  if (!final) {
    throw Object.assign(new Error('Scan ended without a result.'), { retryable: true })
  }
  return final
}

export async function retryFailedFiles(repoId, onEvent, scanId) {
  const res = await fetch(`${BASE}/api/repository/${repoId}/retry-failed`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ scan_id: scanId || null }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.message || `Retry failed (${res.status})`)
  }
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let final = null
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const frames = buffer.split('\n\n')
    buffer = frames.pop()
    for (const frame of frames) {
      const line = frame.split('\n').find((l) => l.startsWith('data: '))
      if (!line) continue
      const evt = JSON.parse(line.slice(6))
      if (evt.stage === 'done') { final = evt.data }
      else if (evt.stage === 'error') {
        throw Object.assign(new Error(evt.message || 'Retry failed.'), { errorType: evt.error_type })
      } else { onEvent?.(evt) }
    }
  }
  if (!final) throw new Error('Retry ended without a result.')
  return final
}

// Matches the backend's own default (routes.py's repository_fix_all) -
// this bounds total ATTEMPTS, not just successful fixes, so a low value
// can starve out a real fix sitting behind many NEEDS_REVIEW findings of
// higher severity (observed live: a file's 8 genuinely fixable bare-except
// findings sorted after 10+ unfixable ones, so the old default of 10 here
// found zero fixes in that file even though real ones existed).
export async function repositoryFixAll(repoId, maxFixesPerFile = 25) {
  const res = await fetch(`${BASE}/api/repository/${repoId}/fix-all?max_fixes_per_file=${maxFixesPerFile}`, {
    method: 'POST',
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || err.message || `Repo-wide fix failed (${res.status})`)
  }
  return await res.json()
}

export async function fetchRepoFile(repoId, path) {
  const res = await fetch(`${BASE}/api/repository/${repoId}/file?path=${encodeURIComponent(path)}`)
  if (!res.ok) throw new Error('File not available')
  return (await res.json()).content
}

export async function validateRepoUrl(url) {
  const res = await fetch(`${BASE}/api/repository/validate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ url }),
  })
  return res.json()
}


export async function fixAll(code, filename) {
  let res
  try {
    res = await fetch(`${BASE}/api/fix/all`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code, filename }),
    })
  } catch {
    throw new Error('Cannot reach the CodeGuardian API — is the backend running?')
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new Error(body.detail || `Auto-fix failed (${res.status})`)
  }
  return res.json()
}
