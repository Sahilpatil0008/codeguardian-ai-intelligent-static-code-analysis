import React, { useState } from 'react'
import { generateFix } from '../api.js'

/**
 * Staged one-click fix workflow, per finding:
 *   [Generate Fix] → patch + verification pipeline checklist → diff preview
 *   → BEFORE/AFTER → [Apply Fix] (verified only, never auto)
 */
export default function FixPanel({ finding, code, filename, onApply, onAttempt }) {
  const [state, setState] = useState('idle')    // idle | working | done
  const [result, setResult] = useState(null)
  const [error, setError] = useState(null)
  const [applied, setApplied] = useState(false)
  const [patchCopied, setPatchCopied] = useState(false)

  const generate = async () => {
    setState('working'); setError(null)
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

  const status = result?.status || result?.decision
  // NaN/undefined guard: every displayed metric must be a finite number
  const B = { ...(result?.before || {}) }, A = { ...(result?.after || {}) }
  for (const o of [B, A]) for (const k of ['security', 'quality', 'bug_probability', 'findings'])
    if (!Number.isFinite(o[k])) o[k] = 0
  const applyable = status === 'VERIFIED' || status === 'VERIFIED_WITH_WARNINGS'
  const STATUS_META = {
    VERIFIED: ['\u2713 VERIFIED FIX', 'ok'],
    VERIFIED_WITH_WARNINGS: ['\u26a0 VERIFIED WITH WARNINGS \u2014 apply, then review', 'warn'],
    NEEDS_REVIEW: ['\uD83D\uDD0D NEEDS MANUAL REVIEW', 'review'],
    REJECTED: ['\u2715 FIX REJECTED', 'bad'],
  }

  // Every row below reflects what the backend's verify_fix pipeline actually
  // found (result.verification), not an assumed/always-green sequence - a
  // fix that fails step 2 must show step 2 as failed, not a false \u2713.
  const v = result?.verification || {}
  const hasPatch = Boolean(result?.fixed_code)
  const noNewSeriousFindings = (v.new_critical_findings ?? 0) === 0 && (v.new_high_findings ?? 0) === 0
  const noRegressions = (result?.warnings?.length ?? 0) === 0
  const checklist = result && [
    { ok: hasPatch, label: hasPatch ? `Patch generated \u2014 ${result.description || 'minimal edit'}` : 'No deterministic patch available for this rule' },
    { ok: v.syntax_valid, label: v.syntax_valid ? 'Patched code parses OK' : 'Patch introduced a syntax error' },
    { ok: v.original_finding_resolved, label: v.original_finding_resolved ? 'Target finding resolved' : 'Original finding still present after the patch' },
    { ok: noNewSeriousFindings, label: noNewSeriousFindings ? 'No new critical/high findings' : `New finding(s) introduced: ${(v.new_findings || []).join(', ')}` },
    { ok: noRegressions, label: noRegressions ? 'No regressions flagged' : (result.warnings || []).join('; ') },
  ]

  const copyPatch = () => {
    navigator.clipboard?.writeText(diff(code, result.fixed_code))
    setPatchCopied(true); setTimeout(() => setPatchCopied(false), 1200)
  }

  return (
    <div className="detail-block fix-workflow">
      <div className="detail-label">🛠 Repair workflow</div>

      {state === 'idle' && (
        <div className="fw-actions">
          <button className="btn btn-primary" onClick={generate}>⚡ Generate Fix</button>
          <span className="fw-hint">minimal patch → verify → review diff → apply</span>
        </div>
      )}
      {state === 'working' && (
        <div className="detail-text">
          <span className="spin" style={{ display: 'inline-block', verticalAlign: '-2px' }} />
          &nbsp;Repair Agent: extracting context → generating minimal patch → verification pipeline…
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
              {applyable ? '✓ VERIFIED FIX — safe to apply' : '✗ FIX REJECTED — manual review needed'}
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
            Preview diff
            <button className="act-btn" style={{ marginLeft: 'auto' }} onClick={copyPatch} disabled={!result.fixed_code}>
              {patchCopied ? '✓ Copied' : '⧉ Copy patch'}
            </button>
          </div>
          <pre className="diff-view">{diff(code, result.fixed_code)}</pre>

          <ul className="reason-list">{result.reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>

          {applyable && !applied && (
            <button className="btn btn-primary" onClick={() => {
              setApplied(true)
              onAttempt?.({
                ...finding, fixStatus: status, applied: true,
                before: result.before, after: result.after, reasons: result.reasons, changed_lines: result.changed_lines,
                timestamp: Date.now(), source: 'generate-fix',
              })
              onApply(result.fixed_code)
            }}>
              ✔ Apply Fix &amp; Re-analyze
            </button>
          )}
          {applied && <span className="fw-applied">✓ Applied — re-analysis running…</span>}
        </>
      )}
    </div>
  )
}

function diff(original, fixed) {
  if (!fixed) return '(no patched code)'
  const a = original.split('\n'), b = fixed.split('\n'), out = []
  let i = 0, j = 0
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) { i++; j++; continue }
    let ii = i, jj = j
    while (ii < a.length && (jj >= b.length || a[ii] !== b[jj])) ii++
    while (jj < b.length && (ii >= a.length || a[ii] !== b[jj])) jj++
    if (ii === i && jj === j) { i++; j++; continue }
    for (let k = i; k < ii; k++) out.push(`- ${a[k]}`)
    for (let k = j; k < jj; k++) out.push(`+ ${b[k]}`)
    i = ii; j = jj
  }
  return out.join('\n') || '(no changes)'
}
