import React, { useEffect, useMemo, useRef, useState } from 'react'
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
import { windowedRange } from '../lib/virtualizeList.js'
import { useMediaQuery } from '../state/useMediaQuery.js'
import { useSettings } from '../state/useSettings.js'

// Fixed row/header heights for the virtualized issue list - approximate
// (IssueRow's title line truncates to one line; the metadata line can wrap
// to two in rare cases with many badges) but close enough that windowing
// never visibly misses rows, and bounds the DOM to tens of nodes instead of
// however many thousand findings a repo-scale analysis can produce.
const ISSUE_ROW_H = 56
const GROUP_HEADER_H = 28
const LIST_VIEWPORT_H = 640
const EXPLAIN_DIALOG_CAP = 200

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

  // Virtualized issue list: flatten groups (header + rows) into one array of
  // uniformly-typed slots with known heights, so a repo-scale analysis
  // (the acceptance case is 1,888 findings) never mounts more than the
  // handful of rows actually visible in the scrolled viewport.
  const [listScrollTop, setListScrollTop] = useState(0)
  const flatSlots = useMemo(() => {
    const slots = []
    for (const g of groups) {
      if (g.key != null) {
        slots.push({ type: 'header', key: `h:${g.key}`, label: `${GROUP_LABELS[groupBy] || groupBy}: ${g.key} (${g.rows.length})`, height: GROUP_HEADER_H })
      }
      for (const r of g.rows) slots.push({ type: 'row', key: keyOf(r), row: r, height: ISSUE_ROW_H })
    }
    return slots
  }, [groups, groupBy])
  const slotOffsets = useMemo(() => {
    let acc = 0
    return flatSlots.map((s) => { const o = acc; acc += s.height; return o })
  }, [flatSlots])
  const totalListHeight = flatSlots.length ? slotOffsets[slotOffsets.length - 1] + flatSlots[flatSlots.length - 1].height : 0
  const findSlotIndex = (offset) => {
    let lo = 0, hi = slotOffsets.length - 1, ans = 0
    while (lo <= hi) {
      const mid = (lo + hi) >> 1
      if (slotOffsets[mid] <= offset) { ans = mid; lo = mid + 1 } else hi = mid - 1
    }
    return ans
  }
  const SLOT_BUFFER = 6
  const listStartIdx = flatSlots.length ? Math.max(0, findSlotIndex(listScrollTop) - SLOT_BUFFER) : 0
  const listEndIdx = flatSlots.length ? Math.min(flatSlots.length, findSlotIndex(listScrollTop + LIST_VIEWPORT_H) + SLOT_BUFFER + 1) : 0
  const visibleSlots = flatSlots.slice(listStartIdx, listEndIdx)
  const listContainerRef = useRef(null)

  // Keep the active row (moved via click or j/k) scrolled into the
  // virtualized viewport - without this, j/k past the rendered window would
  // silently do nothing visible, since the newly-active row isn't mounted.
  useEffect(() => {
    const idx = flatSlots.findIndex((s) => s.type === 'row' && s.key === activeKey)
    if (idx === -1) return
    const el = listContainerRef.current
    if (!el) return
    const offset = slotOffsets[idx]
    if (offset < el.scrollTop) el.scrollTop = offset
    else if (offset + ISSUE_ROW_H > el.scrollTop + LIST_VIEWPORT_H) el.scrollTop = offset + ISSUE_ROW_H - LIST_VIEWPORT_H
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeKey])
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
            <div
              ref={listContainerRef}
              className="issues-virtual-list overflow-y-auto"
              style={{ maxHeight: LIST_VIEWPORT_H }}
              onScroll={(e) => setListScrollTop(e.currentTarget.scrollTop)}
            >
              <div style={{ height: totalListHeight, position: 'relative' }}>
                <div style={{ position: 'absolute', top: listStartIdx < flatSlots.length ? slotOffsets[listStartIdx] : 0, left: 0, right: 0 }}>
                  {visibleSlots.map((slot) => slot.type === 'header' ? (
                    <div key={slot.key} className="bg-panel-2 px-3 py-1.5 text-xs font-semibold uppercase tracking-wide text-dim" style={{ height: slot.height }}>
                      {slot.label}
                    </div>
                  ) : (
                    <div key={slot.key} className="border-b border-border" style={{ height: slot.height }}>
                      <IssueRow issue={slot.row} active={slot.key === activeKey} onSelect={() => setActiveKey(slot.key)} />
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}
          <p className="flex items-center gap-1 px-3 py-2 text-[11px] text-dim">
            Keyboard: <Kbd>j</Kbd>/<Kbd>k</Kbd> to move, click a row to open it. {sorted.length} issue(s) total.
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
          {filtered.slice(0, EXPLAIN_DIALOG_CAP).map((f) => (
            <div key={keyOf(f)} className="border-b border-border pb-2 last:border-0">
              <div className="text-sm font-semibold text-text">{f.title} <span className="font-mono text-xs text-dim">{f.rule_id}</span></div>
              <p className="mt-0.5 text-xs text-muted">{f.explanation}</p>
            </div>
          ))}
          {filtered.length > EXPLAIN_DIALOG_CAP && (
            <p className="text-xs text-dim">
              …and {filtered.length - EXPLAIN_DIALOG_CAP} more. Narrow the filters above to explain the rest.
            </p>
          )}
        </div>
      </Dialog>
    </div>
  )
}
