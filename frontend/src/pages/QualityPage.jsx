import React, { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Gauge } from 'lucide-react'
import { AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip as RTooltip, Legend, ResponsiveContainer } from 'recharts'
import { useAppState } from '../state/AppStateContext.jsx'
import { PageHeader } from '../shell/PageHeader.jsx'
import { EmptyState } from '../components/ui/EmptyState.jsx'
import { Card, CardHeader, CardBody } from '../components/ui/Card.jsx'
import { Badge } from '../components/ui/Badge.jsx'
import QualityPanel from '../components/QualityPanel.jsx'
import Metrics from '../components/Metrics.jsx'
import { fetchHistory } from '../api.js'

const VERDICT_TONE = { EXCELLENT: 'success', GOOD: 'success', FAIR: 'warning', POOR: 'danger', CRITICAL: 'danger' }

function MeasuresTrend({ history }) {
  const points = [...history].reverse().map((h) => ({
    label: new Date(h.ts * 1000).toLocaleDateString(),
    security: h.security_score, quality: h.quality_score, overall: h.overall,
  }))
  if (points.length < 2) {
    return <p className="px-4 pb-4 text-sm text-muted">Re-analyze this file a couple more times to see a real trend here - nothing is interpolated.</p>
  }
  return (
    <ResponsiveContainer width="100%" height={200}>
      <AreaChart data={points} margin={{ top: 8, right: 16, left: -16, bottom: 0 }}>
        <defs>
          <linearGradient id="fillOverall" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--app-accent)" stopOpacity={0.35} />
            <stop offset="100%" stopColor="var(--app-accent)" stopOpacity={0.02} />
          </linearGradient>
        </defs>
        <CartesianGrid strokeDasharray="3 3" stroke="var(--app-border)" vertical={false} />
        <XAxis dataKey="label" tick={{ fontSize: 10, fill: 'var(--app-muted)' }} tickLine={false} />
        <YAxis domain={[0, 100]} tick={{ fontSize: 10, fill: 'var(--app-muted)' }} tickLine={false} width={28} />
        <RTooltip contentStyle={{ background: 'var(--app-panel)', border: '1px solid var(--app-border-lite)', borderRadius: 8, fontSize: 12 }} />
        <Legend wrapperStyle={{ fontSize: 11 }} />
        <Area type="monotone" dataKey="overall" name="Overall" stroke="var(--app-accent)" fill="url(#fillOverall)" strokeWidth={1.5} />
        <Area type="monotone" dataKey="security" name="Security" stroke="var(--app-critical)" fillOpacity={0} strokeWidth={1.5} />
        <Area type="monotone" dataKey="quality" name="Quality" stroke="var(--app-info)" fillOpacity={0} strokeWidth={1.5} />
      </AreaChart>
    </ResponsiveContainer>
  )
}

export default function QualityPage() {
  const { report, filename } = useAppState()
  const navigate = useNavigate()
  const [history, setHistory] = useState([])

  useEffect(() => {
    if (!report) { setHistory([]); return }
    fetchHistory(50).then((items) => setHistory(items.filter((h) => h.name === filename))).catch(() => setHistory([]))
  }, [report, filename])

  if (!report?.quality) {
    return (
      <EmptyState
        icon={Gauge}
        title="No quality score yet"
        description="Run an analysis on the Analyze page to see the five quality dimensions here."
        action={<button className="btn btn-primary" onClick={() => navigate('/analyze')}>Go to Analyze</button>}
      />
    )
  }

  const risk = report.risk

  return (
    <div className="space-y-5">
      <PageHeader title="Code Quality" subtitle="Five weighted quality dimensions computed from AST metrics — formula shown per dimension." />

      <QualityPanel quality={report.quality} />

      {risk && risk.overall_score != null && (
        <Card>
          <CardHeader
            title="Overall risk"
            subtitle={risk.formula}
            actions={<Badge tone={VERDICT_TONE[risk.verdict] || 'neutral'}>{risk.verdict}</Badge>}
          />
          <CardBody>
            <div className="mb-3 text-3xl font-bold tabular-nums text-text">{risk.overall_score}<span className="text-base font-normal text-dim"> / 100</span></div>
            {risk.reasons?.length > 0 && (
              <ul className="space-y-1 text-sm text-muted">
                {risk.reasons.map((r, i) => <li key={i}>• {r}</li>)}
              </ul>
            )}
          </CardBody>
        </Card>
      )}

      <Card>
        <CardHeader title="Measures over time" subtitle={`${history.length} scan(s) of ${filename}`} />
        <MeasuresTrend history={history} />
      </Card>

      <Card>
        <CardHeader title="Code metrics" subtitle="AST-derived, same numbers shown on Analyze" />
        <CardBody><Metrics metrics={report.metrics} /></CardBody>
      </Card>
    </div>
  )
}
