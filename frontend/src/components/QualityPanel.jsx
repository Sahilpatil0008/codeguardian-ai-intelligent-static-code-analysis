import React from 'react'

const DIM_META = {
  security: ['Security', 'var(--critical)'],
  maintainability: ['Maintainability', 'var(--high)'],
  reliability: ['Reliability', 'var(--ok)'],
  complexity: ['Complexity', 'var(--medium)'],
  documentation: ['Documentation', 'var(--low)'],
}

/** Transparent 5-dimension quality profile with the formula shown. */
export default function QualityPanel({ quality }) {
  const dims = quality.dimensions
  return (
    <div className="panel">
      <div className="panel-head">
        <span className="ico">🏅</span> Code Quality — {quality.score}/100 (grade {quality.grade})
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
              <div className="q-track"><i style={{ width: `${v}%`, background: color }} /></div>
              <span className="q-val" style={{ color }}>{v}</span>
            </div>
          )
        })}
      </div>
    </div>
  )
}
