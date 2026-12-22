import React, { useEffect, useState } from 'react'
import FixPanel from './FixPanel.jsx'
import { SeverityDot } from './ui/SeverityDot.jsx'

const SEV_ORDER = { critical: 0, high: 1, medium: 2, low: 3 }

const PAGE = 50

export default function Findings({ findings, onJump, onExplain, code, filename, onApplyFix, stale, onAttempt, onRevertFix }) {
  const [openId, setOpenId] = useState(null)
  const [page, setPage] = useState(0)
  useEffect(() => setPage(0), [findings])

  if (!findings.length) {
    return (
      <div className="empty" style={{ padding: '34px 20px' }}>
        <div style={{ fontSize: 26 }}>✓</div>
        <h3 style={{ fontSize: 14 }}>No issues detected</h3>
        <p>The analyzed code did not trigger any enabled security, correctness or quality rules.
        Clean rule output is not proof of safety — see the ML defect probability above.</p>
      </div>
    )
  }

  // Severity first (so sections are always contiguous - SPEC_UI_V2 asks for
  // severity-grouped findings on this page), priority within a severity.
  const sorted = [...findings].sort(
    (a, b) => SEV_ORDER[a.severity] - SEV_ORDER[b.severity] || (b.priority ?? 0) - (a.priority ?? 0) || a.line - b.line
  )
  const sevCounts = findings.reduce((acc, f) => ((acc[f.severity] = (acc[f.severity] || 0) + 1), acc), {})
  const pages = Math.ceil(sorted.length / PAGE)
  const visible = pages > 1 ? sorted.slice(page * PAGE, (page + 1) * PAGE) : sorted
  let lastSeverity = null

  return (
    <div>
      {stale && (
        <div className="stale-note">⚠ Code changed since this analysis — findings may be out of date. Re-analyze to refresh.</div>
      )}
      {visible.map((f) => {
        const id = f.id || `${f.rule_id}-${f.line}`
        const open = openId === id
        const showHeader = f.severity !== lastSeverity
        lastSeverity = f.severity
        return (
          <React.Fragment key={id}>
          {showHeader && (
            <div className="sticky top-0 z-[1] bg-panel-2 px-3 py-1.5 text-xs font-semibold uppercase tracking-wide text-dim">
              {f.severity} ({sevCounts[f.severity]})
            </div>
          )}
          <div className={`finding ${open ? 'open' : ''}`}>
            <div className="finding-row" onClick={() => { setOpenId(open ? null : id); onJump(f) }}>
              <SeverityDot severity={f.severity} className="mr-1.5" />
              <span className={`sev-tag sev-${f.severity}`}>{f.severity}</span>
              <div style={{ minWidth: 0 }}>
                <div className="finding-title">{f.title}</div>
                <div className="finding-meta">
                  {f.where ? <span className="mono">{f.where}</span> : <>Line {f.line}</>}
                  {' '}· <span className="mono">{f.cwe}</span> · confidence {Math.round(f.confidence * 100)}%
                  {f.priority != null && <> · <span style={{ color: 'var(--cyan)' }}>P {f.priority}</span></>}
                </div>
              </div>
              <span className="chev">▶</span>
            </div>

            <div className="finding-actions">
              <button className="act-btn" onClick={(e) => { e.stopPropagation(); setOpenId(id); onExplain(f) }}>
                ⓘ Explain
              </button>
              {code && (
                <button className="act-btn primary" onClick={(e) => { e.stopPropagation(); setOpenId(id) }}>
                  ⚡ Generate Fix
                </button>
              )}
            </div>

            {open && (
              <div className="finding-detail">
                <div className="detail-block">
                  <div className="detail-label">🧠 Why it matters</div>
                  <div className="detail-text">{f.explanation}</div>
                </div>
                <div className="detail-block">
                  <div className="detail-label">📍 Vulnerable code · {f.where || `line ${f.line}`}</div>
                  <pre className="snippet">{f.snippet}</pre>
                </div>
                <div className="detail-block">
                  <div className="detail-label">✅ Recommended fix</div>
                  <div className="detail-text" style={{ marginBottom: 7 }}>{f.fix_summary}</div>
                  <pre className="fix-code">{f.fix_code}</pre>
                </div>
                <div className="detail-block">
                  <div className="refs">
                    {(f.references || []).map((r) => <span key={r} className="ref-chip">{r}</span>)}
                    <span className="ref-chip">{f.cwe}</span>
                    <span className="ref-chip">severity {f.severity} · confidence {Math.round(f.confidence * 100)}%</span>
                  </div>
                </div>
                {code && !stale && (
                  <FixPanel finding={f} code={code} filename={filename} onApply={onApplyFix} onAttempt={onAttempt} onRevert={onRevertFix} />
                )}
                {code && stale && (
                  <div className="stale-note">Re-analyze to enable fix generation for the current code.</div>
                )}
              </div>
            )}
          </div>
          </React.Fragment>
        )
      })}
      {pages > 1 && (
        <div className="findings-pager">
          <button className="act-btn" disabled={page === 0} onClick={() => setPage(page - 1)}>← Prev</button>
          <span className="fn-line">page {page + 1} / {pages} · {sorted.length} findings</span>
          <button className="act-btn" disabled={page >= pages - 1} onClick={() => setPage(page + 1)}>Next →</button>
        </div>
      )}
    </div>
  )
}
