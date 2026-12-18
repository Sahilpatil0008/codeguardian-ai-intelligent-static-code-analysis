import React, { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { analyzeCode, fetchSamples, scanRepositoryStream, cancelRepositoryScan, detectLang, fixAll, normalizeError } from '../api.js'
import { useSettings } from './useSettings.js'
import { addRecentRepo } from '../lib/recentRepos.js'

/**
 * Single source of truth for the editor/analysis/repository-scan state that
 * used to live entirely inside App.jsx. Routed pages (Analyze, Issues,
 * Hotspots, Quality, Repository, Run Code...) all read/write the same
 * analysis, so this context is what lets them stay in sync without prop
 * drilling through the route tree. No behaviour changed from the original
 * App.jsx - this is a verbatim move.
 */
const AppStateContext = createContext(null)

export function AppStateProvider({ children }) {
  const [samples, setSamples] = useState([])
  const [activeSample, setActiveSample] = useState(null)
  const [code, setCode] = useState('')
  const [filename, setFilename] = useState('snippet.py')
  const [report, setReport] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [modelOk, setModelOk] = useState(true)
  const [jumpLine, setJumpLine] = useState(null)
  const [activeFindingId, setActiveFindingId] = useState(null)
  const [activeFinding, setActiveFinding] = useState(null)
  const [runtimeFinding, setRuntimeFinding] = useState(null)
  const [fixAllState, setFixAllState] = useState(null)
  const [codeHash, setCodeHash] = useState(null)
  const [repoUrl, setRepoUrl] = useState('')
  const [repoReport, setRepoReport] = useState(null)
  const [repoLoading, setRepoLoading] = useState(false)
  const [scanStages, setScanStages] = useState({})
  const [scanError, setScanError] = useState(null)
  const [fixAttempts, setFixAttempts] = useState([])
  const { settings } = useSettings()

  useEffect(() => {
    fetchSamples()
      .then((s) => {
        setSamples(s)
        if (s.length) loadSample(s[0])
      })
      .catch(() => setError('Could not reach the API — is the backend running on :8000?'))
    fetch('/api/health').then((r) => r.json()).then((h) => setModelOk(!!h.model_loaded)).catch(() => setModelOk(false))
  }, [])

  const loadSample = (s) => {
    setActiveSample(s.id)
    setCode(s.code)
    setFilename(s.filename)
    setReport(null)
    setError(null)
  }

  const runRepoScan = useCallback(async (resumeArg) => {
    // onClick/onRetry pass a React event; only a string is a valid resume token
    const resumeAfter = typeof resumeArg === 'string' ? resumeArg : undefined
    if (!repoUrl.trim()) { setError('Enter a GitHub repository URL.'); return }
    setRepoLoading(true)
    setError(null); setScanError(null)
    if (!resumeAfter) { setScanStages({}); setRepoReport(null) }
    try {
      const r = await scanRepositoryStream(repoUrl.trim(), settings.repoMaxFiles, (evt) => {
        setScanStages((s) => ({ ...s, [evt.stage]: evt }))
      }, resumeAfter, {
        includeTests: settings.repoIncludeTests,
        maxFileSizeKb: settings.repoMaxFileSizeKb,
      })
      setRepoReport((prev) => {
        if (!prev || !resumeAfter) return r
        const seen = new Set(prev.files.map((f) => f.file))
        const merged = [...prev.files, ...r.files.filter((f) => !seen.has(f.file))]
        return { ...r, files: merged, files_scanned: merged.length }
      })
      addRecentRepo({
        url: repoUrl.trim(), repo: r.repository, stored_id: r.stored_id,
        risk_level: r.risk_level, files_scanned: r.files_scanned,
      })
    } catch (e) {
      setScanError({ message: normalizeError(e), errorType: e.errorType, hint: e.hint, retryable: e.retryable })
    } finally {
      setRepoLoading(false)
    }
  }, [repoUrl, settings.repoMaxFiles, settings.repoIncludeTests, settings.repoMaxFileSizeKb])

  const cancelRepoScan = useCallback(() => {
    const scanId = scanStages.validate?.scan_id
    if (scanId) cancelRepositoryScan(scanId).catch(() => {})
  }, [scanStages])

  const analyzeWith = useCallback(async (codeToAnalyze, fname) => {
    setLoading(true)
    setError(null)
    try {
      const r = await analyzeCode(codeToAnalyze, fname || filename)
      setReport(r)
      setRuntimeFinding(null)
    } catch (e) {
      setError(normalizeError(e))
    } finally {
      setLoading(false)
    }
  }, [filename])

  const runAnalysis = useCallback(async () => {
    if (!code.trim()) { setError('Paste some Python code first.'); return }
    await analyzeWith(code, filename)
  }, [code, filename, analyzeWith])

  const runAnalysisWith = (fixedCode) => analyzeWith(fixedCode, filename)

  /**
   * Session-only log of fix attempts (generated and/or applied), keyed by
   * rule_id + the line it applied to at the time. Powers the Issues page's
   * "fixed this session" status and the detail pane's Activity tab. Never
   * persisted - a page refresh clears it, same as the rest of the session.
   */
  const recordFixAttempt = useCallback((entry) => {
    setFixAttempts((prev) => [...prev, { ...entry, attemptId: `${entry.rule_id}:${entry.line}:${Date.now()}:${prev.length}` }])
  }, [])

  const runFixAll = useCallback(async () => {
    if (!code.trim() || fixAllState?.busy) return
    setFixAllState({ busy: true })
    try {
      const r = await fixAll(code, filename)
      setFixAllState({ busy: false, result: r })
    } catch (e) {
      setFixAllState({ busy: false, error: normalizeError(e, 'Auto-fix failed. The original code was not changed.') })
    }
  }, [code, filename, fixAllState])

  const applyFixAll = () => {
    const fixed = fixAllState?.result?.fixed_code
    if (!fixed) return
    const byKey = new Map((report?.findings || []).map((f) => [`${f.rule_id}:${f.line}`, f]))
    for (const r of fixAllState.result.results || []) {
      if (r.status !== 'VERIFIED' && r.status !== 'VERIFIED_WITH_WARNINGS') continue
      const orig = byKey.get(`${r.rule_id}:${r.line}`)
      recordFixAttempt({
        ...(orig || {}),
        rule_id: r.rule_id, line: r.line, title: r.title,
        fixStatus: r.status, applied: true, reasons: r.reasons,
        timestamp: Date.now(), source: 'fix-all',
      })
    }
    setFixAllState(null)
    setCode(fixed); setActiveSample(null)
    analyzeWith(fixed, filename)
  }

  // source-version consistency: hash editor content, compare with analyzed hash
  useEffect(() => {
    let cancelled = false
    ;(async () => {
      const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(code)).catch(() => null)
      if (!cancelled && digest) {
        setCodeHash(Array.from(new Uint8Array(digest)).slice(0, 8).map((b) => b.toString(16).padStart(2, '0')).join(''))
      }
    })()
    return () => { cancelled = true }
  }, [code])

  useEffect(() => {
    const onKey = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') { e.preventDefault(); runAnalysis() }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [runAnalysis])

  const jump = (f) => {
    setActiveFindingId(f.rule_id + f.line)
    setActiveFinding(f)
    setJumpLine({ line: f.line, ts: Date.now() })
  }

  const explainFinding = (f) => { setActiveFinding(f) }

  const isStale = !!(report && codeHash && report.source_hash && report.source_hash !== codeHash)

  const value = {
    samples, activeSample, setActiveSample, loadSample,
    code, setCode, filename, setFilename,
    report, loading, error, setError,
    modelOk, jumpLine, setJumpLine,
    activeFindingId, activeFinding, runtimeFinding, setRuntimeFinding,
    fixAllState, setFixAllState,
    fixAttempts, recordFixAttempt,
    runRepoScan, cancelRepoScan, repoUrl, setRepoUrl, repoReport, setRepoReport, repoLoading, scanStages, scanError,
    runAnalysis, runAnalysisWith, runFixAll, applyFixAll,
    jump, explainFinding, isStale,
    language: detectLang(filename),
  }

  return <AppStateContext.Provider value={value}>{children}</AppStateContext.Provider>
}

export function useAppState() {
  const ctx = useContext(AppStateContext)
  if (!ctx) throw new Error('useAppState must be used inside <AppStateProvider>')
  return ctx
}
