import React from 'react'
import { Card, CardHeader, CardBody } from '../ui/Card.jsx'
import { SeverityBadge } from '../ui/Badge.jsx'

/** Findings grouped by rule_id, most-triggered first - real counts, no fixed list. */
export function TopRules({ findings }) {
  const byRule = new Map()
  for (const f of findings) {
    const key = f.rule_id
    if (!byRule.has(key)) byRule.set(key, { rule_id: key, title: f.title, severity: f.severity, type: f.type, count: 0 })
    byRule.get(key).count += 1
  }
  const rows = [...byRule.values()].sort((a, b) => b.count - a.count).slice(0, 8)

  return (
    <Card>
      <CardHeader title="Top rules triggered" />
      <CardBody className="space-y-2">
        {rows.length === 0 && <p className="text-sm text-muted">No findings.</p>}
        {rows.map((r) => (
          <div key={r.rule_id} className="flex items-center justify-between gap-2 text-sm">
            <span className="flex min-w-0 items-center gap-2">
              <SeverityBadge severity={r.severity} type={r.type} compact />
              <span className="truncate text-text">{r.title}</span>
              <span className="shrink-0 font-mono text-xs text-dim">{r.rule_id}</span>
            </span>
            <span className="shrink-0 rounded-full bg-panel-2 px-2 py-0.5 text-xs tabular-nums text-muted">{r.count}×</span>
          </div>
        ))}
      </CardBody>
    </Card>
  )
}
