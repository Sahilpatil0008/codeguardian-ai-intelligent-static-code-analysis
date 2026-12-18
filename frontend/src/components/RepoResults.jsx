import React, { useState } from 'react'
import { formatPercent, formatScore } from '../lib/format.js'

const RISK_GAUGE_COLOR = { CRITICAL: '#f43f5e', HIGH: '#fb923c', MEDIUM: '#facc15', LOW: '#34d399' }
const LANG_COLOR = { python: '#38bdf8', javascript: '#facc15', c: '#fb923c' }

export default function RepoResults({ repo, onDone }) {
  const [openFile, setOpenFile] = useState(null)
  const counts = repo.findings || {}
  const risky = repo.files.filter((f) => f.counts.total > 0)

  return (
    <>
      <div className="panel">
        <div className="panel-head">
          <span className="ico">🐙</span> Repository Scan
          <span className="spacer" />
          <a className="ref-chip" href={repo.url} target="_blank" rel="noreferrer">{repo.repository}</a>
        </div>
        <div className="score-grid">
          <div className="score-cell">
            <div className="caption">Verdict</div>
            <div style={{ marginTop: 14 }}>
              <span className={`risk-pill risk-${repo.risk_level}`}>{repo.risk_level} RISK</span>
            </div>
            <div className="value-line" style={{ fontSize: 12, color: 'var(--muted)' }}>
              {repo.files_scanned} files · {repo.languages.join(', ')}
            </div>
          </div>
          <div className="score-cell">
            <div className="caption">Avg Security Score</div>
            <div style={{ marginTop: 14, fontSize: 30, fontWeight: 800, color: '#22d3ee' }}>
              {repo.avg_security_score}
              <small style={{ fontSize: 13, color: 'var(--muted)' }}>/100</small>
            </div>
          </div>
          <div className="score-cell">
            <div className="caption">Findings</div>
            <div className="sev-bar" style={{ justifyContent: 'center', marginTop: 12 }}>
              {counts.critical ? <span className="sev-count c-critical"><b>{counts.critical}</b> critical</span> : null}
              {counts.high ? <span className="sev-count c-high"><b>{counts.high}</b> high</span> : null}
              {counts.medium ? <span className="sev-count c-medium"><b>{counts.medium}</b> med</span> : null}
              {counts.low ? <span className="sev-count c-low"><b>{counts.low}</b> low</span> : null}
              {!counts.total ? <span className="sev-count" style={{ color: 'var(--ok)' }}>clean ✓</span> : null}
            </div>
            <div className="value-line" style={{ fontSize: 12, color: 'var(--muted)' }}>
              avg P(defect) {Math.round(repo.avg_bug_probability * 100)}%
            </div>
          </div>
        </div>
        <div className="ai-summary">
          <span className="lead">⚡ Scan Summary</span>
          <p>
            Scanned <b>{repo.files_scanned}</b> source file(s) from <b>{repo.repository}</b> ({repo.languages.join(', ')}).
            Found <b>{counts.total || 0}</b> issue(s){counts.total ? ` — ${risky.length} file(s) need attention` : ' — repository looks clean'}.{' '}
            {counts.total ? 'Expand a file below for per-finding AI explanations and fixes.' : ''}
          </p>
        </div>
      </div>

      <div className="panel">
        <div className="panel-head">
          <span className="ico">📁</span> Files {repo.files_skipped_after_cap > 0 && <span style={{ color: 'var(--dim)', fontWeight: 400 }}>(+{repo.files_skipped_after_cap} skipped — cap reached)</span>}
        </div>
        {repo.files.map((f) => {
          const id = f.file
          const open = openFile === id
          return (
            <div key={id} className={`finding ${open ? 'open' : ''}`}>
              <div className="finding-row" onClick={() => setOpenFile(open ? null : id)}>
                <span className={`sev-tag sev-${f.risk_level === 'LOW' && f.counts.total === 0 ? 'low' : f.risk_level.toLowerCase()}`}>
                  {f.counts.total === 0 ? 'ok' : f.risk_level.toLowerCase()}
                </span>
                <div style={{ minWidth: 0 }}>
                  <div className="finding-title mono" style={{ fontFamily: 'var(--mono)', fontSize: 12 }}>{f.file}</div>
                  <div className="finding-meta">
                    <span style={{ color: LANG_COLOR[f.language] || 'var(--muted)' }}>{f.language}</span>
                    {' '}· score {formatScore(f.security_score)}/100 · {f.counts.total} finding(s) · P {formatPercent(f.bug_probability)}
                  </div>
                </div>
                <span className="chev">▶</span>
              </div>
              {open && (
                <div className="finding-detail" style={{ paddingLeft: 16 }}>
                  {f.findings.length === 0 && (
                    <div className="detail-text">No findings in this file 🎉</div>
                  )}
                  {f.findings.map((fd) => (
                    <div key={fd.rule_id + fd.line} className="detail-block">
                      <div className="detail-label" style={{ marginTop: 14 }}>
                        <span className={`sev-tag sev-${fd.severity}`} style={{ width: 62, display: 'inline-block' }}>{fd.severity}</span>
                        {'  '}Line {fd.line} · {fd.cwe}
                      </div>
                      <div className="finding-title" style={{ marginBottom: 6 }}>{fd.title}</div>
                      <div className="detail-text">{fd.explanation}</div>
                      <pre className="fix-code" style={{ marginTop: 8 }}>{fd.fix_code}</pre>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )
        })}
      </div>
    </>
  )
}
