import React from 'react'
import { PieChart, Pie, Cell, Tooltip, ResponsiveContainer } from 'recharts'
import { Card, CardHeader, CardBody } from '../ui/Card.jsx'

const TYPES = [
  { key: 'security', label: 'Security', color: 'var(--app-critical)' },
  { key: 'bug', label: 'Bug', color: 'var(--app-accent)' },
  { key: 'quality', label: 'Quality', color: 'var(--app-accent-2)' },
]

/** Donut of real findings grouped by their `type` field (security/bug/quality). */
export function TypeDonut({ findings }) {
  const byType = { security: 0, bug: 0, quality: 0 }
  for (const f of findings) if (byType[f.type] != null) byType[f.type] += 1
  const total = findings.length
  const data = TYPES.map((t) => ({ ...t, value: byType[t.key] })).filter((d) => d.value > 0)

  return (
    <Card>
      <CardHeader title="Issues by type" subtitle={`${total} total finding(s)`} />
      <CardBody>
        {total === 0 ? (
          <p className="text-sm text-muted">No findings.</p>
        ) : (
          <div className="flex items-center gap-4">
            <ResponsiveContainer width={120} height={120}>
              <PieChart>
                <Pie data={data} dataKey="value" nameKey="label" innerRadius={34} outerRadius={56} paddingAngle={2} isAnimationActive={false}>
                  {data.map((d) => <Cell key={d.key} fill={d.color} />)}
                </Pie>
                <Tooltip contentStyle={{ background: 'var(--app-panel-2)', border: '1px solid var(--app-border-lite)', borderRadius: 8, fontSize: 12 }} />
              </PieChart>
            </ResponsiveContainer>
            <div className="space-y-1.5 text-xs text-muted">
              {data.map((d) => (
                <div key={d.key} className="flex items-center gap-1.5">
                  <span className="size-2 rounded-full" style={{ background: d.color }} />
                  {d.label} <b className="text-text">{d.value}</b>
                </div>
              ))}
            </div>
          </div>
        )}
      </CardBody>
    </Card>
  )
}
