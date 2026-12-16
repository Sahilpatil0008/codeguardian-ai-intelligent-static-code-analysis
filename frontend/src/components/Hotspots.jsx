import React from 'react'

const RISK_COLOR = { CRITICAL: 'var(--critical)', HIGH: 'var(--high)', MEDIUM: 'var(--medium)', LOW: 'var(--ok)' }

export default function Hotspots({ hotspots, onJump }) {
  if (!hotspots.length) {
    return <div className="empty" style={{ padding: '26px 20px' }}><p>No function definitions found in this file.</p></div>
  }
  return (
    <table className="hotspot-table">
      <thead>
        <tr>
          <th>Function</th>
          <th>ML defect probability</th>
          <th>Security risk</th>
          <th>Overall</th>
          <th>Signals</th>
        </tr>
      </thead>
      <tbody>
        {hotspots.map((h) => (
          <tr key={`${h.name}-${h.line}`} style={{ cursor: 'pointer' }} onClick={() => onJump({ line: h.line })}>
            <td>
              <div className="fn-name">{h.name}</div>
              <div className="fn-line">line {h.line} · {h.lines} lines · C°C {h.complexity} · {h.params} params · {h.variables || 0} vars</div>
            </td>
            <td>
              <div className="prob-cell">
                <div className="prob-track">
                  <i style={{ width: `${h.probability * 100}%`, background: RISK_COLOR[h.ml_risk] || 'var(--indigo)' }} />
                </div>
                <b style={{ color: RISK_COLOR[h.ml_risk] }}>{Math.round(h.probability * 100)}%</b>
              </div>
              <div className="fn-line" style={{ marginTop: 2 }}>confidence {Math.round((h.model_confidence || 0.5) * 100)}%</div>
            </td>
            <td>
              <span className={`hs-badge ${h.security_risk === 'NONE' ? 'hs-none' : 'hs-sec'}`}>
                {h.security_risk === 'NONE' ? 'none' : h.security_risk}
              </span>
              {h.security_findings > 0 && <div className="fn-line" style={{ marginTop: 2 }}>{h.security_findings} finding(s)</div>}
            </td>
            <td>
              <span className={`risk-pill risk-${h.risk_level}`} style={{ fontSize: 10, padding: '2px 9px' }}>{h.risk_level}</span>
            </td>
            <td><div className="reasons">{h.reasons.join(', ')}</div></td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}
