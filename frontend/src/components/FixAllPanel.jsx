import React from 'react'
import { useAppState } from '../state/AppStateContext.jsx'
import { Button } from './ui/Button.jsx'
import { downloadBlob } from '../lib/download.js'
import { unifiedDiffText } from '../lib/diff.js'

// Above this, computing a full-file unified diff in the browser (O(n*m) LCS)
// risks a visible stall - "download fixed file" (no diff needed) still works.
const MAX_DIFFABLE_LINES = 4000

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
  const { fixAllState, runFixAll, applyFixAll, setFixAllState, code, filename } = useAppState()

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
              {row.overlaps_with_another_fix && (
                <span className="sev-tag sev-medium" title="This fix's patch span overlapped another finding's in the original file">overlap</span>
              )}
              <span className="fixall-meta">L{row.line} · {row.rule_id}</span>
            </div>
          ))}
        </div>
        {r.overlap_groups?.length > 0 && (
          <div className="fixall-overlap-note">
            ⚠ {r.overlap_groups.length} fix{r.overlap_groups.length > 1 ? 'es' : ''} overlapped another finding's patch span in the original file — each was still verified independently against a fresh re-analysis, but review them individually from the Issues page if anything looks off.
          </div>
        )}
        <div className="fw-decision-actions">
          {r.fixed > 0 && (
            <Button variant="primary" onClick={applyFixAll}>
              ✔ Apply {r.fixed} Fix{r.fixed > 1 ? 'es' : ''} to Editor &amp; Re-analyze
            </Button>
          )}
          {r.fixed_code && (
            <>
              <button className="act-btn" onClick={() => downloadBlob(filename || 'fixed.txt', r.fixed_code, 'text/plain')}>
                ⬇ Download fixed file
              </button>
              <button
                className="act-btn"
                disabled={code.split('\n').length > MAX_DIFFABLE_LINES}
                title={code.split('\n').length > MAX_DIFFABLE_LINES ? 'File too large to diff in-browser — download the fixed file instead' : undefined}
                onClick={() => downloadBlob(
                  `${(filename || 'fix').replace(/\//g, '_')}.diff`,
                  unifiedDiffText(filename, code, r.fixed_code, 1), 'text/plain',
                )}
              >
                ⬇ Download patch (.diff)
              </button>
            </>
          )}
        </div>
        <button className="act-btn" style={{ marginTop: 8 }} onClick={() => setFixAllState(null)}>Dismiss</button>
      </div>
    )
  }
  return null
}
