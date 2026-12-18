import React from 'react'
import { Flame } from 'lucide-react'
import { DataTable } from './ui/DataTable.jsx'
import { Badge } from './ui/Badge.jsx'

const RISK_COLOR = { CRITICAL: 'var(--critical)', HIGH: 'var(--high)', MEDIUM: 'var(--medium)', LOW: 'var(--ok)' }
const SEV_TONE = { CRITICAL: 'danger', HIGH: 'warning', MEDIUM: 'warning', LOW: 'neutral', NONE: 'neutral' }
const RISK_RANK = { CRITICAL: 4, HIGH: 3, MEDIUM: 2, LOW: 1, NONE: 0 }

export default function Hotspots({ hotspots, onJump }) {
  const columns = [
    {
      key: 'name', label: 'Function', sortable: true, mono: true, accent: true,
      render: (h) => (
        <>
          <div>{h.name}</div>
          <div className="mt-0.5 text-xs font-sans text-dim">
            line {h.line} · {h.lines} lines · C°C {h.complexity} · {h.params} params · {h.variables || 0} vars
          </div>
        </>
      ),
    },
    {
      key: 'probability', label: 'ML defect probability', sortable: true,
      render: (h) => (
        <div className="w-40">
          <div className="flex items-center gap-2">
            <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-panel-2">
              <div className="h-full rounded-full" style={{ width: `${h.probability * 100}%`, background: RISK_COLOR[h.ml_risk] || 'var(--low)' }} />
            </div>
            <b className="tabular-nums text-xs" style={{ color: RISK_COLOR[h.ml_risk] }}>{Math.round(h.probability * 100)}%</b>
          </div>
          <div className="mt-0.5 text-xs text-dim">confidence {Math.round((h.model_confidence || 0.5) * 100)}%</div>
        </div>
      ),
    },
    {
      key: 'security_risk', label: 'Security risk', sortable: true,
      sortValue: (h) => RISK_RANK[h.security_risk] || 0,
      render: (h) => (
        <>
          <Badge tone={SEV_TONE[h.security_risk] || 'neutral'}>{h.security_risk === 'NONE' ? 'none' : h.security_risk}</Badge>
          {h.security_findings > 0 && <div className="mt-0.5 text-xs text-dim">{h.security_findings} finding(s)</div>}
        </>
      ),
    },
    {
      key: 'risk_level', label: 'Overall', sortable: true,
      sortValue: (h) => RISK_RANK[h.risk_level] || 0,
      render: (h) => <span className={`risk-pill risk-${h.risk_level}`} style={{ fontSize: 10, padding: '2px 9px' }}>{h.risk_level}</span>,
    },
    { key: 'reasons', label: 'Signals', render: (h) => <span className="text-xs text-muted">{h.reasons.join(', ')}</span> },
  ]

  return (
    <DataTable
      columns={columns}
      rows={hotspots}
      rowKey={(h) => `${h.name}-${h.line}`}
      defaultSort={{ key: 'probability', dir: 'desc' }}
      pageSize={25}
      onRowClick={(h) => onJump({ line: h.line })}
      emptyIcon={Flame}
      emptyTitle="No function definitions found in this file"
    />
  )
}
