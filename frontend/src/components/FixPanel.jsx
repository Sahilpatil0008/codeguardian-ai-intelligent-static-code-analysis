import React, { useState } from 'react'
import { generateFix } from '../api.js'
import { DiffView } from './DiffView.jsx'
import { unifiedDiffText } from '../lib/diff.js'
import { downloadBlob } from '../lib/download.js'

/**
 * Staged fix workflow, per finding:
 *   [Generate Fix] -> patch + verification pipeline checklist -> diff preview
 *   -> BEFORE/AFTER -> Accept (verified only) / Reject / Regenerate
 *   -> (after accept) Revert, Download fixed file, Download patch (.diff)
 *
 * Never written back to GitHub or any real repository - this only ever
 * changes the in-browser editor/viewer content, which the caller then
 * re-analyzes for real via onApply.
 */
export default function FixPanel({ finding, code, filename, onApply, onAttempt, onRevert }) {
  const [state, setState] = useState('idle')    // idle | working | done
  const [result, setResult] = useState(null)
  const [error, setError] = useState(null)
  const [applied, setApplied] = useState(false)
  const [patchCopied, setPatchCopied] = useState(false)
  const [preApplyCode, setPreApplyCode] = useState(null)

  const generate = async () => {
    setState('working'); setError(null); setApplied(false)
    try {
      const r = await generateFix(code, filename, finding.rule_id, finding.line)
      setResult(r)
      setState('done')
      onAttempt?.({
        ...finding, fixStatus: r.status || r.decision, applied: false,
        before: r.before, after: r.after, reasons: r.reasons, changed_lines: r.changed_lines,
        timestamp: Date.now(), source: 'generate-fix',
      })
    } catch (e) {
      setError(e.message); setState('idle')
    }
  }

  const reject = () => {
    onAttempt?.({
      ...finding, fixStatus: 'REJECTED_BY_USER', applied: false,
      timestamp: Date.now(), source: 'generate-fix',
    })
    setState('idle'); setResult(null); setError(null)
  }

  const status = result?.status || result?.decision
  // NaN/undefined guard: every displayed metric must be a finite number
  const B = { ...(result?.before || {}) }, A = { ...(result?.after || {}) }
  for (const o of [B, A]) for (const k of ['security', 'quality', 'bug_probability', 'findings'])
    if (!Number.isFinite(o[k])) o[k] = 0
  const applyable = status === 'VERIFIED' || status === 'VERIFIED_WITH_WARNINGS'
  const hunk = result?.patch_hunk || result?.verification?.patch_hunk

  // Every row below reflects what the backend's verify_fix pipeline actually
  // found (result.verification), not an assumed/always-green sequence - a
  // fix that fails step 2 must show step 2 as failed, not a false ✓.
  const v = result?.verification || {}
  const hasPatch = Boolean(result?.fixed_code)
  const noNewSeriousFindings = (v.new_critical_findings ?? 0) === 0 && (v.new_high_findings ?? 0) === 0
  const noRegressions = (result?.warnings?.length ?? 0) === 0
  const checklist = result && [
    { ok: hasPatch, label: hasPatch ? `Patch generated — ${result.description || 'minimal edit'}` : 'No deterministic patch available for this rule' },
    { ok: v.syntax_valid, label: v.syntax_valid ? 'Patched code parses OK' : 'Patch introduced a syntax error' },
    { ok: v.original_finding_resolved, label: v.original_finding_resolved ? 'Target finding resolved' : 'Original finding still present after the patch' },
    { ok: noNewSeriousFindings, label: noNewSeriousFindings ? 'No new critical/high findings' : `New finding(s) introduced: ${(v.new_findings || []).join(', ')}` },
    { ok: noRegressions, label: noRegressions ? 'No regressions flagged' : (result.warnings || []).join('; ') },
  ]

  const copyPatch = () => {
    if (!hunk) return
    navigator.clipboard?.writeText(unifiedDiffText(filename, hunk.originalText, hunk.replacementText, hunk.startLine))
    setPatchCopied(true); setTimeout(() => setPatchCopied(false), 1200)
  }

  const downloadFixedFile = () => {
    if (!result?.fixed_code) return
    downloadBlob(filename || 'fixed.txt', result.fixed_code, 'text/plain')
  }

  const downloadPatch = () => {
    if (!hunk) return
    const text = unifiedDiffText(filename, hunk.originalText, hunk.replacementText, hunk.startLine)
    downloadBlob(`${(filename || 'fix').replace(/\//g, '_')}.diff`, text, 'text/plain')
  }

  return (
    <div className="detail-block fix-workflow">
      <div className="detail-label">🛠 Repair workflow</div>
      <div className="fw-neverwritten">Never written back to any real repository — only this viewer's content changes.</div>

      {state === 'idle' && (
        <div className="fw-actions">
          <button className="btn btn-primary" onClick={generate}>⚡ Generate Fix</button>
          <span className="fw-hint">minimal patch → verify → review diff → accept</span>
        </div>
      )}
      {state === 'working' && (
        <div className="detail-text">
          <span className="spin" style={{ display: 'inline-block', verticalAlign: '-2px' }} />
          &nbsp;Repair Agent: extracting local context → generating minimal patch → verification pipeline…
        </div>
      )}
      {error && <div className="err-banner" style={{ margin: 0 }}>{error}</div>}

      {state === 'done' && result && (
        <>
          <div className="fw-checklist">
            {checklist.map((c, i) => (
              <div key={i} className={`fw-check ${c.ok ? 'ok' : 'bad'}`}>{c.ok ? '✓' : '✗'} {c.label}</div>
            ))}
            <div className={`fw-check ${applyable ? 'ok' : 'bad'}`}>
              {applyable ? '✓ VERIFIED FIX — safe to apply' : '✗ FIX REJECTED/CANDIDATE — manual review needed'}
            </div>
          </div>

          <div className="ba-grid">
            <div className="ba-col">
              <div className="ba-head">BEFORE</div>
              <div className="ba-row">Security <b>{B.security}</b></div>
              <div className="ba-row">Quality <b>{B.quality}</b></div>
              <div className="ba-row">Bug risk <b>{Math.round(B.bug_probability * 100)}%</b></div>
              <div className="ba-row">Findings <b>{B.findings}</b></div>
            </div>
            <div className="ba-arrow">→</div>
            <div className="ba-col after">
              <div className="ba-head">AFTER</div>
              <div className="ba-row">Security <b>{A.security}</b></div>
              <div className="ba-row">Quality <b>{A.quality}</b></div>
              <div className="ba-row">Bug risk <b>{Math.round(A.bug_probability * 100)}%</b></div>
              <div className="ba-row">Findings <b>{A.findings}</b></div>
            </div>
          </div>
          <div className="changed-note">Changed lines: {result.changed_lines} · fixed {result.before.findings - A.findings} · remaining {A.findings}</div>

          <div className="detail-label" style={{ marginTop: 10, display: 'flex', alignItems: 'center', gap: 8 }}>
            Preview diff {hunk && <span className="fw-hint">lines {hunk.startLine}–{hunk.endLine}</span>}
            <button className="act-btn" style={{ marginLeft: 'auto' }} onClick={copyPatch} disabled={!hunk}>
              {patchCopied ? '✓ Copied' : '⧉ Copy patch'}
            </button>
          </div>
          {hunk ? (
            <DiffView before={hunk.originalText} after={hunk.replacementText} startLine={hunk.startLine} />
          ) : (
            <div className="rex-note">(no patch available for this finding)</div>
          )}

          <ul className="reason-list">{result.reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>

          {!applied && (
            <div className="fw-decision-actions">
              {applyable && (
                <button className="btn btn-primary" onClick={() => {
                  setPreApplyCode(code)
                  setApplied(true)
                  onAttempt?.({
                    ...finding, fixStatus: status, applied: true,
                    before: result.before, after: result.after, reasons: result.reasons, changed_lines: result.changed_lines,
                    timestamp: Date.now(), source: 'generate-fix',
                  })
                  onApply(result.fixed_code)
                }}>
                  ✔ Accept &amp; Re-analyze
                </button>
              )}
              <button className="act-btn" onClick={generate}>↻ Regenerate</button>
              <button className="act-btn" onClick={reject}>✕ Reject</button>
            </div>
          )}
          {applied && (
            <div className="fw-decision-actions">
              <span className="fw-applied">✓ Applied — re-analysis running…</span>
              <button className="act-btn" onClick={downloadFixedFile} disabled={!result.fixed_code}>⬇ Download fixed file</button>
              <button className="act-btn" onClick={downloadPatch} disabled={!hunk}>⬇ Download patch (.diff)</button>
              {onRevert && preApplyCode != null && (
                <button className="act-btn" onClick={() => { onRevert(preApplyCode); setApplied(false); setState('idle'); setResult(null) }}>
                  ↩ Revert
                </button>
              )}
            </div>
          )}
        </>
      )}
    </div>
  )
}
