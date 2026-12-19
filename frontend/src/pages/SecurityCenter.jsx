import React, { useEffect, useMemo, useState } from 'react'
import { LineChart, Line, XAxis, YAxis, Tooltip as RTooltip, ResponsiveContainer } from 'recharts'
import { ShieldAlert } from 'lucide-react'
import { useAppState } from '../state/AppStateContext.jsx'
import { fetchHistory } from '../api.js'
import { PageHeader } from '../shell/PageHeader.jsx'
import { Card, CardHeader, CardBody } from '../components/ui/Card.jsx'
import { Badge } from '../components/ui/Badge.jsx'
import { EmptyState } from '../components/ui/EmptyState.jsx'
import { flattenRepoFindings } from '../lib/repoAggregate.js'
import { countBy, securityFindings } from '../lib/securityBreakdown.js'

const SEV_TONE = { critical: 'danger', high: 'danger', medium: 'warning', low: 'info' }
const SEV_ORDER = ['critical', 'high', 'medium', 'low']

/**
 * Security-only aggregate view, separate from the general Quality Gate
 * (which blends security/bug/quality/correctness). Every number here is
 * either the backend's own summary.counts.by_type/by_cwe (Phase 9 -
 * computed once from the full, untruncated findings list) or, in repo
 * mode, counted client-side from the real flattened repo findings -
 * never re-derived with a different, looser definition of "security".
 */
export default function SecurityCenter() {
  const { report, filename, repoReport } = useAppState()
  const [history, setHistory] = useState(null)

  useEffect(() => {
    fetchHistory(200).then(setHistory).catch(() => setHistory([]))
  }, [])

  const isRepoMode = !report && !!repoReport

  const findings = useMemo(() => {
    if (isRepoMode) return securityFindings(flattenRepoFindings(repoReport))
    return securityFindings(report?.findings)
  }, [isRepoMode, repoReport, report])

  const bySeverity = useMemo(() => countBy(findings, (f) => f.severity), [findings])
  const byCwe = useMemo(() => {
    if (isRepoMode) return countBy(findings, (f) => f.cwe)
    return report?.summary?.counts?.by_cwe || countBy(findings, (f) => f.cwe)
  }, [isRepoMode, findings, report])

  const trendPoints = useMemo(() => {
    if (isRepoMode || !history) return []
    return history
      .filter((h) => h.name === filename && h.counts?.by_type)
      .slice()
      .reverse()
      .map((h) => ({
        label: new Date(h.ts * 1000).toLocaleDateString(undefined, { month: 'short', day: 'numeric' }),
        security: h.counts.by_type.security || 0,
      }))
  }, [history, filename, isRepoMode])

  if (!report && !repoReport) {
    return (
      <div className="space-y-5">
        <PageHeader title="Security Command Center" subtitle="Security findings only - CWE categories, severity breakdown, trend." />
        <EmptyState icon={ShieldAlert} title="Nothing analyzed yet" description="Analyze a file or scan a repository first." />
      </div>
    )
  }

  const total = findings.length
  const cweRows = Object.entries(byCwe).sort((a, b) => b[1] - a[1])

  return (
    <div className="space-y-5">
      <PageHeader
        title="Security Command Center"
        subtitle={isRepoMode
          ? `Security-only findings across the current repository scan.`
          : `Security-only findings in ${filename}. For the blended security+quality+reliability view, see the Quality Gate.`}
      />

      <Card>
        <CardHeader title="Severity breakdown" subtitle={`${total} security finding(s) total`} />
        <CardBody className="flex flex-wrap gap-3">
          {SEV_ORDER.map((sev) => (
            <Badge key={sev} tone={SEV_TONE[sev]}>{sev}: {bySeverity[sev] || 0}</Badge>
          ))}
          {total === 0 && <span className="text-sm text-muted">No security findings - nothing to break down.</span>}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="By CWE category" subtitle="Real counts from the current analysis - never a fixed taxonomy list padded with zeros." />
        <CardBody>
          {cweRows.length === 0 ? (
            <p className="text-sm text-muted">No CWE-classified findings in the current analysis.</p>
          ) : (
            <div className="space-y-1.5">
              {cweRows.map(([cwe, count]) => (
                <div key={cwe} className="flex items-center gap-2 text-sm">
                  <span className="w-28 shrink-0 font-mono text-xs text-muted">{cwe}</span>
                  <div className="h-1.5 flex-1 rounded-full bg-panel-2">
                    <div className="h-full rounded-full bg-critical" style={{ width: `${Math.min(100, (count / total) * 100)}%` }} />
                  </div>
                  <span className="w-8 shrink-0 text-right tabular-nums text-xs text-dim">{count}</span>
                </div>
              ))}
            </div>
          )}
        </CardBody>
      </Card>

      {!isRepoMode && (
        <Card>
          <CardHeader title="Security findings over time" subtitle={`${filename} - needs 2+ scans recorded since this breakdown was added`} />
          <CardBody>
            {trendPoints.length < 2 ? (
              <EmptyState icon={ShieldAlert} title="Not enough history yet"
                         description="Re-analyze this file a couple more times to see a real security trend - older scans recorded before this breakdown existed aren't counted here rather than guessed at." />
            ) : (
              <ResponsiveContainer width="100%" height={200}>
                <LineChart data={trendPoints} margin={{ top: 8, right: 16, left: -16, bottom: 0 }}>
                  <XAxis dataKey="label" tick={{ fontSize: 11, fill: 'var(--app-dim)' }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: 'var(--app-dim)' }} />
                  <RTooltip contentStyle={{ background: 'var(--app-panel-2)', border: '1px solid var(--app-border-lite)', borderRadius: 8, fontSize: 12 }} />
                  <Line type="monotone" dataKey="security" name="Security findings" stroke="var(--app-critical)" dot strokeWidth={1.5} />
                </LineChart>
              </ResponsiveContainer>
            )}
          </CardBody>
        </Card>
      )}
    </div>
  )
}
