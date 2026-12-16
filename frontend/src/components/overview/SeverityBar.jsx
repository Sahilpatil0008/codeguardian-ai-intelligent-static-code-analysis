import React from 'react'
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer } from 'recharts'
import { Card, CardHeader, CardBody } from '../ui/Card.jsx'

const SEVERITIES = [
  { key: 'critical', label: 'Critical', color: 'var(--app-critical)' },
  { key: 'high', label: 'High', color: 'var(--app-high)' },
  { key: 'medium', label: 'Medium', color: 'var(--app-medium)' },
  { key: 'low', label: 'Low', color: 'var(--app-low)' },
]

/** Single horizontal stacked bar: real finding counts by severity from summary.counts. */
export function SeverityBar({ counts }) {
  const total = SEVERITIES.reduce((s, { key }) => s + (counts[key] || 0), 0)
  const data = [{ name: 'Findings', ...counts }]

  return (
    <Card>
      <CardHeader title="Issues by severity" subtitle={`${total} total finding(s)`} />
      <CardBody>
        {total === 0 ? (
          <p className="text-sm text-muted">No findings.</p>
        ) : (
          <>
            <ResponsiveContainer width="100%" height={60}>
              <BarChart data={data} layout="vertical" margin={{ top: 0, right: 0, bottom: 0, left: 0 }}>
                <XAxis type="number" hide domain={[0, total]} />
                <YAxis type="category" dataKey="name" hide />
                <Tooltip
                  contentStyle={{ background: 'var(--app-panel-2)', border: '1px solid var(--app-border-lite)', borderRadius: 8, fontSize: 12 }}
                />
                {SEVERITIES.map(({ key, color }) => (
                  <Bar key={key} dataKey={key} stackId="sev" fill={color} radius={0} isAnimationActive={false} />
                ))}
              </BarChart>
            </ResponsiveContainer>
            <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
              {SEVERITIES.map(({ key, label, color }) => (
                <span key={key} className="inline-flex items-center gap-1.5">
                  <span className="size-2 rounded-full" style={{ background: color }} />
                  {label} <b className="text-text">{counts[key] || 0}</b>
                </span>
              ))}
            </div>
          </>
        )}
      </CardBody>
    </Card>
  )
}
