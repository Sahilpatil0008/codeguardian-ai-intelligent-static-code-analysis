import React, { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ListChecks, Sparkles } from 'lucide-react'
import { useAppState } from '../state/AppStateContext.jsx'
import { PageHeader } from '../shell/PageHeader.jsx'
import { EmptyState } from '../components/ui/EmptyState.jsx'
import { Select } from '../components/ui/Select.jsx'
import { Kbd } from '../components/ui/Kbd.jsx'
import { Button } from '../components/ui/Button.jsx'
import { Dialog } from '../components/ui/Dialog.jsx'
import { Drawer } from '../components/ui/Drawer.jsx'
import { FixAllButton, FixAllStatus } from '../components/FixAllPanel.jsx'
import { FacetPanel } from '../components/issues/FacetPanel.jsx'
import { IssueRow } from '../components/issues/IssueRow.jsx'
import { IssueDetailPane } from '../components/issues/IssueDetailPane.jsx'
import { filterIssues, sortIssues, groupIssues, EMPTY_FILTERS } from '../lib/issueFilters.js'
import { useMediaQuery } from '../state/useMediaQuery.js'
import { useSettings } from '../state/useSettings.js'

const GROUP_LABELS = { file: 'File', rule: 'Rule', severity: 'Severity' }

export default function Issues() {
  const {
    report, code, filename, language, isStale,
    runAnalysisWith, setCode, setActiveSample, recordFixAttempt, fixAttempts,
  } = useAppState()
  const navigate = useNavigate()
  const isSmallScreen = useMediaQuery('(max-width: 1023px)')
  const { settings } = useSettings()
  const disabledRuleIds = useMemo(() => new Set(settings.disabledRuleIds || []), [settings.disabledRuleIds])

  const [filters, setFilters] = useState(EMPTY_FILTERS)
  const [sortBy, setSortBy] = useState('severity')
  const [groupBy, setGroupBy] = useState('none')
  const [activeKey, setActiveKey] = useState(null)
  const [explainOpen, setExplainOpen] = useState(false)

  const rows = useMemo(() => {
    if (!report) return []
    const openFindings = (report.findings || []).map((f) => ({ ...f, status: 'open', file: filename, language }))
    const openKeys = new Set(openFindings.map((f) => `${f.rule_id}:${f.line}`))
    const latestApplied = new Map()
    for (const a of fixAttempts) {
      if (!a.applied) continue
      const key = `${a.rule_id}:${a.line}`
      if (openKeys.has(key)) continue
      const prev = latestApplied.get(key)
      if (!prev || a.timestamp > prev.timestamp) latestApplied.set(key, a)
    }
    const fixedRows = [...latestApplied.values()].map((a) => ({ ...a, status: 'fixed', file: filename, language }))
    return [...openFindings, ...fixedRows]
  }, [report, fixAttempts, filename, language])

  const hiddenCount = useMemo(() => rows.filter((r) => disabledRuleIds.has(r.rule_id)).length, [rows, disabledRuleIds])
  const visibleRows = useMemo(
    () => disabledRuleIds.size ? rows.filter((r) => !disabledRuleIds.has(r.rule_id)) : rows,
    [rows, disabledRuleIds]
  )
  const filtered = useMemo(() => filterIssues(visibleRows, filters), [visibleRows, filters])
  const sorted = useMemo(() => sortIssues(filtered, sortBy), [filtered, sortBy])
  const groups = useMemo(() => groupIssues(sorted, groupBy === 'none' ? null : groupBy), [sorted, groupBy])

  const keyOf = (r) => r.id || `${r.rule_id}:${r.line}`
  const activeIssue = sorted.find((r) => keyOf(r) === activeKey) || null

  useEffect(() => {
    if (sorted.length && !sorted.some((r) => keyOf(r) === activeKey)) setActiveKey(keyOf(sorted[0]))
    if (!sorted.length) setActiveKey(null)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sorted])

  useEffect(() => {
    const onKeyDown = (e) => {
      const tag = document.activeElement?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return
      const idx = sorted.findIndex((r) => keyOf(r) === activeKey)
      if (e.key === 'j') { e.preventDefault(); setActiveKey(keyOf(sorted[Math.min(idx + 1, sorted.length - 1)] || sorted[0])) }
      if (e.key === 'k') { e.preventDefault(); setActiveKey(keyOf(sorted[Math.max(idx - 1, 0)] || sorted[0])) }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [sorted, activeKey])

  const attemptsFor = (issue) =>
    issue ? fixAttempts.filter((a) => a.rule_id === issue.rule_id && a.line === issue.line) : []

  if (!report) {
    return (
      <EmptyState
        icon={ListChecks}
        title="No analysis yet"
        description="Run an analysis on the Analyze page to see its findings here."
        action={<Button variant="primary" onClick={() => navigate('/analyze')}>Go to Analyze</Button>}
      />
    )
  }

  return (
    <div>
      <PageHeader
        title="Issues"
        subtitle={`${filtered.length} of ${visibleRows.length} shown · ${filename}`
          + (hiddenCount ? ` · ${hiddenCount} hidden (disabled in Rules)` : '')}
        actions={
          <>
            <Button variant="secondary" size="sm" onClick={() => setExplainOpen(true)} disabled={!filtered.length}>
              <Sparkles className="size-4" /> Explain {filtered.length}
            </Button>
            <FixAllButton disabled={isStale} />
          </>
        }
      />
      <FixAllStatus />

      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Select
          label="Sort"
          value={sortBy}
          onChange={(e) => setSortBy(e.target.value)}
          options={[
            { value: 'severity', label: 'Severity' },
            { value: 'confidence', label: 'Confidence' },
            { value: 'line', label: 'Line' },
            { value: 'file', label: 'File' },
          ]}
        />
        <Select
          label="Group by"
          value={groupBy}
          onChange={(e) => setGroupBy(e.target.value)}
          options={[
            { value: 'none', label: 'None' },
            { value: 'file', label: 'File' },
            { value: 'rule', label: 'Rule' },
            { value: 'severity', label: 'Severity' },
          ]}
        />
      </div>

      <div className="flex gap-4">
        <FacetPanel rows={visibleRows} filters={filters} onChange={setFilters} />

        <div className="min-w-0 flex-1 rounded-lg border border-border bg-panel">
          {sorted.length === 0 ? (
            <EmptyState icon={ListChecks} title="No issues match these filters" description="Try clearing a filter facet." />
          ) : (
            groups.map((g) => (
              <div key={g.key ?? 'all'}>
                {g.key != null && (
                  <div className="sticky top-0 bg-panel-2 px-3 py-1.5 text-xs font-semibold uppercase tracking-wide text-dim">
                    {GROUP_LABELS[groupBy] || groupBy}: {g.key} ({g.rows.length})
                  </div>
                )}
                <div className="divide-y divide-border">
                  {g.rows.map((r) => (
                    <IssueRow key={keyOf(r)} issue={r} active={keyOf(r) === activeKey} onSelect={() => setActiveKey(keyOf(r))} />
                  ))}
                </div>
              </div>
            ))
          )}
          <p className="flex items-center gap-1 px-3 py-2 text-[11px] text-dim">
            Keyboard: <Kbd>j</Kbd>/<Kbd>k</Kbd> to move, click a row to open it.
          </p>
        </div>

        <div className="hidden w-96 shrink-0 rounded-lg border border-border bg-panel lg:block">
          <IssueDetailPane
            issue={activeIssue}
            code={isStale ? null : code}
            filename={filename}
            attempts={attemptsFor(activeIssue)}
            onApply={(fixed) => { setCode(fixed); setActiveSample(null); runAnalysisWith(fixed) }}
            onAttempt={recordFixAttempt}
          />
        </div>
      </div>

      <Drawer open={isSmallScreen && !!activeIssue} onClose={() => setActiveKey(null)} title="Issue detail">
        <IssueDetailPane
          issue={activeIssue}
          code={isStale ? null : code}
          filename={filename}
          attempts={attemptsFor(activeIssue)}
          onApply={(fixed) => { setCode(fixed); setActiveSample(null); runAnalysisWith(fixed) }}
          onAttempt={recordFixAttempt}
        />
      </Drawer>

      <Dialog open={explainOpen} onClose={() => setExplainOpen(false)} title={`Explain ${filtered.length} issue(s)`}>
        <div className="max-h-96 space-y-3 overflow-y-auto">
          {filtered.map((f) => (
            <div key={keyOf(f)} className="border-b border-border pb-2 last:border-0">
              <div className="text-sm font-semibold text-text">{f.title} <span className="font-mono text-xs text-dim">{f.rule_id}</span></div>
              <p className="mt-0.5 text-xs text-muted">{f.explanation}</p>
            </div>
          ))}
        </div>
      </Dialog>
    </div>
  )
}
