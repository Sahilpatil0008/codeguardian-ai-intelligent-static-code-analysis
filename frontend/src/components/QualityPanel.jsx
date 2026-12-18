import React from 'react'
import { formatScore } from '../lib/format.js'

const DIM_META = {
  security: ['Security', 'var(--critical)'],
  maintainability: ['Maintainability', 'var(--high)'],
  reliability: ['Reliability', 'var(--ok)'],
  complexity: ['Complexity', 'var(--medium)'],
  documentation: ['Documentation', 'var(--low)'],
}

/** Transparent 5-dimension quality profile with the formula shown. A file
 * that does not parse has every dimension as `null` ("not computable") -
 * never render that as a 0 or a 100 (`${null}%` is an invalid CSS width
 * and a bare `{null}` renders a blank, not an honest "N/A"). */
export default function QualityPanel({ quality }) {
  const dims = quality.dimensions
  const scored = quality.score != null
  return (
    <div className="panel">
      <div className="panel-head">
        <span className="ico">🏅</span> Code Quality — {scored ? `${quality.score}/100 (grade ${quality.grade})` : 'N/A — file does not parse'}
        <span className="spacer" style={{ color: 'var(--dim)', fontSize: 10.5, fontWeight: 400 }}>
          {quality.formula.overall}
        </span>
      </div>
      <div className="quality-body">
        {Object.entries(dims).map(([k, v]) => {
          const [label, color] = DIM_META[k] || [k, 'var(--cyan)']
          return (
            <div key={k} className="q-row">
              <span className="q-label">{label}</span>
              <div className="q-track"><i style={{ width: `${v ?? 0}%`, background: color }} /></div>
              <span className="q-val" style={{ color }}>{formatScore(v)}</span>
            </div>
          )
        })}
      </div>
    </div>
  )
}
