import React from 'react'
import { useAppState } from '../state/AppStateContext.jsx'
import { Button } from './ui/Button.jsx'

/**
 * "Auto-Fix All" trigger + busy/error/result status, shared by Analyze and
 * Issues. Always operates on the whole file (the backend's /api/fix/all has
 * no "only these findings" parameter) - the button is intentionally never
 * presented as scoped to a selection.
 */
export function FixAllButton({ disabled }) {
  const { fixAllState, runFixAll, isStale, report } = useAppState()
  return (
    <button
      className="fixall-btn"
      onClick={runFixAll}
      disabled={disabled || fixAllState?.busy || !report?.findings?.length || isStale}
      title="Generate + verify fixes for every finding in the file, then apply"
    >
      {fixAllState?.busy ? '◌ Auto-fixing…' : '⚡ Auto-Fix All'}
    </button>
  )
}

export function FixAllStatus() {
  const { fixAllState, runFixAll, applyFixAll, setFixAllState } = useAppState()

  if (fixAllState?.busy) {
    return (
      <div className="panel fixall-panel">
        <div className="fixall-busy"><span className="spin" /> Repair Agent: generating &amp; verifying patches for every finding…</div>
      </div>
    )
  }
  if (fixAllState?.error) {
    return (
      <div className="panel fixall-panel">
        <div className="fixall-head">⚠ Auto-fix failed</div>
        <div className="detail-text">{fixAllState.error}</div>
        <Button variant="primary" className="mt-2" onClick={runFixAll}>↻ Retry</Button>
      </div>
    )
  }
  if (fixAllState?.result) {
    const r = fixAllState.result
    return (
      <div className="panel fixall-panel">
        <div className="fixall-head">⚡ Auto-Fix complete — {r.fixed} fixed · {r.skipped} need review</div>
        <div className="fixall-ba">
          <span>Security <b>{r.before.security}</b> → <b className="okv">{r.after.security}</b></span>
          <span>P(defect) <b>{Math.round(r.before.bug_probability * 100)}%</b> → <b className="okv">{Math.round(r.after.bug_probability * 100)}%</b></span>
          <span>Findings <b>{r.before.findings}</b> → <b className="okv">{r.after.findings}</b></span>
        </div>
        <div className="fixall-list">
          {r.results.map((row) => (
            <div key={row.rule_id + row.line} className="fixall-row">
              <span className={`sev-tag sev-${(row.status === 'VERIFIED' || row.status === 'VERIFIED_WITH_WARNINGS') ? 'low' : 'medium'}`}>
                {(row.status === 'VERIFIED' || row.status === 'VERIFIED_WITH_WARNINGS') ? 'fixed' : 'review'}
              </span>
              <span className="fixall-title">{row.title}</span>
              <span className="fixall-meta">L{row.line} · {row.rule_id}</span>
            </div>
          ))}
        </div>
        {r.fixed > 0 && (
          <Button variant="primary" onClick={applyFixAll}>
            ✔ Apply {r.fixed} Fix{r.fixed > 1 ? 'es' : ''} to Editor &amp; Re-analyze
          </Button>
        )}
        <button className="act-btn" style={{ marginTop: 8 }} onClick={() => setFixAllState(null)}>Dismiss</button>
      </div>
    )
  }
  return null
}
