import React from 'react'
import { Card, CardHeader } from '../ui/Card.jsx'
import { DataTable } from '../ui/DataTable.jsx'
import { Badge } from '../ui/Badge.jsx'

const SEV_TONE = { CRITICAL: 'danger', HIGH: 'warning', MEDIUM: 'warning', LOW: 'neutral', NONE: 'neutral' }

/**
 * Hotspots table. ML probability and security severity are rendered as two
 * separate columns on purpose - the ML number is a structural signal, the
 * security severity comes from concrete rule matches, and the two must
 * never be visually merged into one score.
 */
export function RiskiestFunctions({ hotspots, onJump }) {
  const columns = [
    {
      key: 'name', label: 'Function', sortable: true, mono: true, accent: true,
      render: (h) => <>{h.name}<span className="ml-1 text-dim">L{h.line}</span></>,
    },
    { key: 'lines', label: 'Lines', sortable: true, align: 'right' },
    { key: 'complexity', label: 'Complexity', sortable: true, align: 'right' },
    {
      key: 'probability', label: 'ML probability', sortable: true, align: 'right',
      render: (h) => `${Math.round(h.probability * 100)}%`,
    },
    {
      key: 'security_findings', label: 'Security', sortable: true,
      render: (h) => h.security_findings > 0
        ? <Badge tone={SEV_TONE[h.security_risk] || 'neutral'}>{h.security_risk} · {h.security_findings}</Badge>
        : <span className="text-xs text-dim">none</span>,
    },
  ]

  return (
    <Card>
      <CardHeader title="Riskiest functions" subtitle={`${hotspots.length} function(s) analysed`} />
      <DataTable
        columns={columns}
        rows={hotspots}
        rowKey={(h) => `${h.name}-${h.line}`}
        defaultSort={{ key: 'probability', dir: 'desc' }}
        pageSize={8}
        onRowClick={onJump}
        emptyTitle="No functions analysed"
      />
      <p className="px-4 pb-3 pt-1 text-xs text-dim">ML probability is a structural signal, not proof of a bug.</p>
    </Card>
  )
}
