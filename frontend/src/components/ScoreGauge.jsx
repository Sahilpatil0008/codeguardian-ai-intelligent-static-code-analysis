import React from 'react'

const R = 48
const C = 2 * Math.PI * R

export default function ScoreGauge({ value, max = 100, label, color, display }) {
  const pct = Math.max(0, Math.min(1, value / max))
  return (
    <div className="gauge-wrap">
      <div className="gauge">
        <svg width="118" height="118" viewBox="0 0 118 118">
          <circle className="track" cx="59" cy="59" r={R} fill="none" strokeWidth="9" />
          <circle
            className="bar"
            cx="59" cy="59" r={R} fill="none" strokeWidth="9" strokeLinecap="round"
            stroke={color}
            strokeDasharray={C}
            strokeDashoffset={C * (1 - pct)}
          />
        </svg>
        <div className="center">
          <div className="num" style={{ color }}>{display ?? Math.round(value)}</div>
          <div className="unit">{label}</div>
        </div>
      </div>
    </div>
  )
}
