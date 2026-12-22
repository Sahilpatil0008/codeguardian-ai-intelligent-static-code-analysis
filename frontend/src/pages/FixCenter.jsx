import React, { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Wrench } from 'lucide-react'
import { useAppState } from '../state/AppStateContext.jsx'
import { fetchFixCoverage, generateFix } from '../api.js'
import { PageHeader } from '../shell/PageHeader.jsx'
import { Card, CardBody } from '../components/ui/Card.jsx'
import { Select } from '../components/ui/Select.jsx'
import { Badge } from '../components/ui/Badge.jsx'
import { Button } from '../components/ui/Button.jsx'
import { EmptyState } from '../components/ui/EmptyState.jsx'
import { Table, THead, TRow, TH, TD } from '../components/ui/Table.jsx'
import { SeverityDot } from '../components/ui/SeverityDot.jsx'
import { flattenRepoFindings } from '../lib/repoAggregate.js'
import { deriveFixStatus, findingKey, STATUS_META } from '../lib/fixStatus.js'

const ALL = { value: '', label: 'All statuses' }
const STATUS_OPTIONS = [ALL, ...Object.entries(STATUS_META).map(([value, m]) => ({ value, label: m.label }))]

/**
 * Every finding across the current analysis/repo with its real fix status,
 * filterable. No new fix logic lives here - generating/applying a fix calls
 * the exact same /api/fix/generate pipeline FixPanel.jsx uses, and every
 * status is derived from real session data (fixAttempts, GET
 * /api/fix/coverage, the existing isStale flag) - see lib/fixStatus.js.
 */
export default function FixCenter() {
  const {
    report, code, filename, isStale, fixAttempts, recordFixAttempt,
    runAnalysisWith, repoReport, jump,
  } = useAppState()
  const navigate = useNavigate()
  const [fixableRuleIds, setFixableRuleIds] = useState(null)
  const [statusFilter, setStatusFilter] = useState('')
  const [busyKey, setBusyKey] = useState(null)
  const [rowError, setRowError] = useState(null)

  useEffect(() => {
    fetchFixCoverage().then(setFixableRuleIds).catch(() => setFixableRuleIds([]))
  }, [])

  const isRepoMode = !report && !!repoReport
  const rows = useMemo(() => {
    if (isRepoMode) return flattenRepoFindings(repoReport)
    return report?.findings || []
  }, [isRepoMode, repoReport, report])

  const withStatus = useMemo(() => {
    if (!fixableRuleIds) return []
    return rows.map((f) => ({
      finding: f,
      status: deriveFixStatus(f, fixAttempts, fixableRuleIds, !isRepoMode && isStale),
    }))
  }, [rows, fixAttempts, fixableRuleIds, isStale, isRepoMode])

  const filtered = statusFilter ? withStatus.filter((r) => r.status === statusFilter) : withStatus

  const counts = useMemo(() => {
    const c = {}
    for (const r of withStatus) c[r.status] = (c[r.status] || 0) + 1
    return c
  }, [withStatus])

  const generateAndRecord = async (finding) => {
    const key = findingKey(finding)
    setBusyKey(key); setRowError(null)
    try {
      const r = await generateFix(code, filename, finding.rule_id, finding.line)
      recordFixAttempt({
        ...finding, fixStatus: r.status || r.decision, applied: false,
        before: r.before, after: r.after, reasons: r.reasons, changed_lines: r.changed_lines,
        timestamp: Date.now(), source: 'fix-center',
      })
    } catch (e) {
      setRowError({ key, message: e.message })
    } finally {
      setBusyKey(null)
    }
  }

  if (fixableRuleIds === null) return <Card><CardBody>Loading fix coverage…</CardBody></Card>

  if (!report && !repoReport) {
    return (
      <div className="space-y-5">
        <PageHeader title="Fix Center" subtitle="Every finding's fix status in one place - no fix available, candidate, verified, applied, or stale." />
        <EmptyState icon={Wrench} title="Nothing analyzed yet"
                   description="Analyze a file or scan a repository first - Fix Center reuses whatever is currently loaded." />
      </div>
    )
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Fix Center"
        subtitle={isRepoMode
          ? `Every finding across the current repository scan (${repoReport.repository || repoReport.files?.length + ' files'}).`
          : `Every finding in ${filename}.`}
      />

      {!isRepoMode && isStale && (
        <div className="rounded-md border border-medium/30 bg-medium/10 px-3 py-2 text-sm text-medium">
          The editor has changed since this analysis ran - every row below is marked <b>stale</b> until you re-analyze.
        </div>
      )}

      <Card>
        <CardBody className="flex flex-wrap items-center gap-3">
          {Object.entries(STATUS_META).map(([key, m]) => (
            <button
              key={key}
              onClick={() => setStatusFilter(statusFilter === key ? '' : key)}
              className={`rounded-md border px-2 py-1 text-xs ${statusFilter === key ? 'border-accent' : 'border-border-lite'}`}
            >
              <Badge tone={m.tone}>{m.label}: {counts[key] || 0}</Badge>
            </button>
          ))}
          <Select className="ml-auto w-44" label="Status" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} options={STATUS_OPTIONS} />
        </CardBody>
      </Card>

      <div className="overflow-hidden rounded-lg border border-border bg-panel">
        <Table>
          <THead>
            <TRow>
              <TH>Status</TH><TH>Rule</TH><TH>Title</TH>
              {isRepoMode && <TH>File</TH>}
              <TH>Line</TH><TH>Severity</TH><TH>Action</TH>
            </TRow>
          </THead>
          <tbody>
            {filtered.map(({ finding: f, status }) => {
              const key = findingKey(f)
              const meta = STATUS_META[status]
              const busy = busyKey === key
              return (
                <TRow key={`${f.file || ''}:${key}`}>
                  <TD><Badge tone={meta.tone}>{meta.label}</Badge></TD>
                  <TD className="font-mono text-xs">{f.rule_id}</TD>
                  <TD className="max-w-sm truncate">{f.title}</TD>
                  {isRepoMode && <TD className="font-mono text-xs">{f.file}</TD>}
                  <TD className="tabular-nums">{f.line}</TD>
                  <TD className="capitalize">
                    <span className="inline-flex items-center gap-1.5">
                      <SeverityDot severity={f.severity} />{f.severity}
                    </span>
                  </TD>
                  <TD>
                    {isRepoMode ? (
                      <Button size="sm" variant="secondary" onClick={() => navigate('/repository')}>
                        Open in Explorer →
                      </Button>
                    ) : status === 'no-fix' ? (
                      <span className="text-xs text-dim">manual review only</span>
                    ) : status === 'applied' ? (
                      <span className="text-xs text-ok">✓ done</span>
                    ) : (
                      <div className="flex items-center gap-1.5">
                        <Button size="sm" variant="secondary" disabled={busy}
                                onClick={() => { jump(f); generateAndRecord(f) }}>
                          {busy ? 'Generating…' : status === 'verified' ? 'Regenerate' : 'Generate Fix'}
                        </Button>
                        {status === 'verified' && (
                          <Button size="sm" variant="ghost" onClick={() => { jump(f); navigate('/diff-review') }}>
                            Review Diff →
                          </Button>
                        )}
                      </div>
                    )}
                    {rowError?.key === key && <div className="mt-1 text-xs text-critical">{rowError.message}</div>}
                  </TD>
                </TRow>
              )
            })}
          </tbody>
        </Table>
        {filtered.length === 0 && <p className="p-4 text-sm text-muted">No findings match this filter.</p>}
      </div>
    </div>
  )
}
