import React from 'react'
import { AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip as RTooltip, Legend, ResponsiveContainer } from 'recharts'
import { Card, CardHeader } from '../ui/Card.jsx'
import { EmptyState } from '../ui/EmptyState.jsx'
import { TrendingUp } from 'lucide-react'

function fmtTime(ts) {
  const d = new Date(ts * 1000)
  return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' }) + ' ' + d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })
}

/** Layered area chart of real scan history (critical/high/medium), newest
 * last. Needs 2+ real scans of this file - an honest empty state otherwise,
 * never an interpolated or fabricated trend line. */
export function FindingsOverTime({ history = [] }) {
  const points = [...history].reverse().map((h) => ({
    ts: h.ts,
    label: fmtTime(h.ts),
    critical: h.counts?.critical || 0,
    high: h.counts?.high || 0,
    medium: h.counts?.medium || 0,
  }))

  if (points.length < 2) {
    return (
      <Card>
        <CardHeader title="Findings over time" subtitle="Needs 2+ scans of this file" />
        <EmptyState
          icon={TrendingUp}
          title="Not enough history yet"
          description="Re-analyze this file a couple more times to see a real trend here - nothing is interpolated or invented."
        />
      </Card>
    )
  }

  return (
    <Card>
      <CardHeader title="Findings over time" subtitle={`${points.length} scan(s) of this file`} />
      <div className="p-4">
        <ResponsiveContainer width="100%" height={220}>
          <AreaChart data={points} margin={{ top: 4, right: 8, left: -16, bottom: 0 }}>
            <defs>
              <linearGradient id="fillCritical" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="var(--app-critical)" stopOpacity={0.45} />
                <stop offset="100%" stopColor="var(--app-critical)" stopOpacity={0.02} />
              </linearGradient>
              <linearGradient id="fillHigh" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="var(--app-high)" stopOpacity={0.4} />
                <stop offset="100%" stopColor="var(--app-high)" stopOpacity={0.02} />
              </linearGradient>
              <linearGradient id="fillMedium" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="var(--app-medium)" stopOpacity={0.35} />
                <stop offset="100%" stopColor="var(--app-medium)" stopOpacity={0.02} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--app-border)" vertical={false} />
            <XAxis dataKey="label" tick={{ fontSize: 10, fill: 'var(--app-muted)' }} axisLine={{ stroke: 'var(--app-border)' }} tickLine={false} />
            <YAxis allowDecimals={false} tick={{ fontSize: 10, fill: 'var(--app-muted)' }} axisLine={false} tickLine={false} width={28} />
            <RTooltip
              contentStyle={{ background: 'var(--app-panel)', border: '1px solid var(--app-border-lite)', borderRadius: 8, fontSize: 12 }}
              labelStyle={{ color: 'var(--app-text)' }}
            />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            <Area type="monotone" dataKey="critical" name="Critical" stackId="1" stroke="var(--app-critical)" fill="url(#fillCritical)" strokeWidth={1.5} />
            <Area type="monotone" dataKey="high" name="High" stackId="1" stroke="var(--app-high)" fill="url(#fillHigh)" strokeWidth={1.5} />
            <Area type="monotone" dataKey="medium" name="Medium" stackId="1" stroke="var(--app-medium)" fill="url(#fillMedium)" strokeWidth={1.5} />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </Card>
  )
}
