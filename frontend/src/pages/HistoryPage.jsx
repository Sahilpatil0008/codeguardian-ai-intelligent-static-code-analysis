import React, { useEffect, useMemo, useState } from 'react'
import { History as HistoryIcon, ChevronDown, ChevronRight } from 'lucide-react'
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, Legend } from 'recharts'
import { fetchHistory } from '../api.js'
import { PageHeader } from '../shell/PageHeader.jsx'
import { EmptyState } from '../components/ui/EmptyState.jsx'
import { Skeleton } from '../components/ui/Skeleton.jsx'
import { Select } from '../components/ui/Select.jsx'
import { Checkbox } from '../components/ui/Checkbox.jsx'
import { Button } from '../components/ui/Button.jsx'
import { Table, THead, TRow, TH, TD } from '../components/ui/Table.jsx'
import { Badge } from '../components/ui/Badge.jsx'
import { Card, CardHeader, CardBody } from '../components/ui/Card.jsx'

const ALL = { value: '', label: 'All' }
const RISK_TONE = { CRITICAL: 'danger', HIGH: 'danger', MEDIUM: 'warning', LOW: 'success' }

function TrendChart({ items }) {
  const data = [...items].reverse().map((h) => ({
    label: new Date(h.ts * 1000).toLocaleDateString(),
    security: h.security_score, quality: h.quality_score, overall: h.overall,
  }))
  if (data.length < 2) return <p className="text-sm text-muted">Need at least 2 scans to chart a trend.</p>
  return (
    <ResponsiveContainer width="100%" height={220}>
      <LineChart data={data} margin={{ top: 8, right: 16, left: -16, bottom: 0 }}>
        <XAxis dataKey="label" tick={{ fontSize: 11, fill: 'var(--app-dim)' }} />
        <YAxis domain={[0, 100]} tick={{ fontSize: 11, fill: 'var(--app-dim)' }} />
        <Tooltip contentStyle={{ background: 'var(--app-panel-2)', border: '1px solid var(--app-border-lite)', borderRadius: 8, fontSize: 12 }} />
        <Legend wrapperStyle={{ fontSize: 11 }} />
        <Line type="monotone" dataKey="security" stroke="var(--app-accent)" dot={false} isAnimationActive={false} />
        <Line type="monotone" dataKey="quality" stroke="var(--app-info)" dot={false} isAnimationActive={false} />
        <Line type="monotone" dataKey="overall" stroke="var(--app-medium)" dot={false} isAnimationActive={false} />
      </LineChart>
    </ResponsiveContainer>
  )
}

function CompareDelta({ a, b }) {
  const rows = [
    ['Security', a.security_score, b.security_score, true],
    ['Quality', a.quality_score, b.quality_score, true],
    ['Overall', a.overall, b.overall, true],
    ['Findings', a.counts?.total ?? 0, b.counts?.total ?? 0, false],
    ['Bug probability', Math.round((a.bug_probability ?? 0) * 100), Math.round((b.bug_probability ?? 0) * 100), false],
  ]
  const sameFile = a.name === b.name
  return (
    <Card>
      <CardHeader
        title="Compare"
        subtitle={`#${a.id} ${a.name} (${new Date(a.ts * 1000).toLocaleString()}) vs #${b.id} ${b.name} (${new Date(b.ts * 1000).toLocaleString()})`}
      />
      <CardBody className="space-y-1.5">
        {!sameFile && (
          <p className="mb-2 rounded-md border border-border-lite bg-panel-2 px-3 py-2 text-xs text-muted">
            Comparing two different files ({a.name} vs {b.name}) — the delta below is still real, but it's not a
            before/after of the same file's history. Pick two rows with the same name for that.
          </p>
        )}
        {rows.map(([label, x, y, higherIsBetter]) => {
          const improved = higherIsBetter ? y > x : y < x
          return (
            <div key={label} className="flex items-center gap-2 text-sm">
              <span className="w-32 shrink-0 text-muted">{label}</span>
              <span className="tabular-nums text-text">{x}</span>
              <span className="text-dim">→</span>
              <span className="tabular-nums text-text">{y}</span>
              {x !== y && <span className={improved ? 'text-ok' : 'text-critical'}>{improved ? '▲' : '▼'}</span>}
            </div>
          )
        })}
      </CardBody>
    </Card>
  )
}

/** Past single-file scans from SQLite. Original code/findings aren't stored, only the summary metrics - so rows expand to show those real numbers rather than pretending to reopen the original analysis. */
export default function HistoryPage() {
  const [items, setItems] = useState(null)
  const [error, setError] = useState(null)
  const [query, setQuery] = useState('')
  const [riskFilter, setRiskFilter] = useState('')
  const [languageFilter, setLanguageFilter] = useState('')
  const [expanded, setExpanded] = useState(null)
  const [selected, setSelected] = useState([])
  const [page, setPage] = useState(0)
  const PAGE_SIZE = 25

  useEffect(() => {
    fetchHistory(100).then(setItems).catch((e) => setError(e.message))
  }, [])

  const languages = useMemo(() => [...new Set((items || []).map((h) => h.language).filter(Boolean))].sort(), [items])

  const filtered = useMemo(() => {
    if (!items) return []
    const q = query.trim().toLowerCase()
    return items.filter((h) =>
      (!riskFilter || h.risk_level === riskFilter) &&
      (!languageFilter || h.language === languageFilter) &&
      (!q || h.name.toLowerCase().includes(q))
    )
  }, [items, query, riskFilter, languageFilter])

  useEffect(() => { setPage(0) }, [query, riskFilter, languageFilter])
  const pageCount = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const pageRows = filtered.slice(page * PAGE_SIZE, page * PAGE_SIZE + PAGE_SIZE)

  const toggleSelected = (id) => {
    setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : s.length >= 2 ? [s[1], id] : [...s, id]))
  }
  const compareRows = selected.length === 2 ? selected.map((id) => items.find((h) => h.id === id)) : null

  if (error) return <EmptyState title="Could not load history" description={error} />
  if (!items) return <Skeleton className="h-64 w-full" />

  return (
    <div className="space-y-5">
      <PageHeader title="History" subtitle="Past single-file scans recorded in SQLite. Original code isn't retained - only the summary metrics." />

      {items.length === 0 ? (
        <EmptyState icon={HistoryIcon} title="No scans yet" description="Analyze some code to start building history." />
      ) : (
        <>
          <Card>
            <CardHeader title="Score trend" subtitle="Oldest → newest" />
            <CardBody><TrendChart items={items} /></CardBody>
          </Card>

          <div className="flex flex-wrap items-end gap-2">
            <label className="flex flex-col gap-1 text-xs font-medium text-muted">
              Search
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="filename…"
                className="h-9 w-48 rounded-md border border-border-lite bg-panel-2 px-3 text-sm text-text focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              />
            </label>
            <Select label="Risk" value={riskFilter} onChange={(e) => setRiskFilter(e.target.value)} options={[ALL, ...['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'].map((v) => ({ value: v, label: v }))]} />
            <Select label="Language" value={languageFilter} onChange={(e) => setLanguageFilter(e.target.value)} options={[ALL, ...languages.map((v) => ({ value: v, label: v }))]} />
            {selected.length > 0 && (
              <span className="text-xs text-dim">{selected.length}/2 selected for compare {selected.length === 2 ? '' : '— pick one more'}</span>
            )}
          </div>

          {compareRows && <CompareDelta a={compareRows[0]} b={compareRows[1]} />}

          <div className="overflow-hidden rounded-lg border border-border bg-panel">
            <Table>
              <THead>
                <TRow>
                  <TH></TH><TH></TH><TH>When</TH><TH>Name</TH><TH>Language</TH><TH>Risk</TH>
                  <TH className="text-right">Security</TH><TH className="text-right">Quality</TH>
                  <TH className="text-right">Overall</TH><TH className="text-right">Findings</TH>
                </TRow>
              </THead>
              <tbody>
                {pageRows.map((h) => (
                  <React.Fragment key={h.id}>
                    <TRow className="cursor-pointer" onClick={() => setExpanded(expanded === h.id ? null : h.id)}>
                      <TD onClick={(e) => e.stopPropagation()}>
                        <Checkbox checked={selected.includes(h.id)} onChange={() => toggleSelected(h.id)} aria-label={`Select scan #${h.id} to compare`} />
                      </TD>
                      <TD>{expanded === h.id ? <ChevronDown className="size-4 text-dim" /> : <ChevronRight className="size-4 text-dim" />}</TD>
                      <TD className="text-dim">{new Date(h.ts * 1000).toLocaleString()}</TD>
                      <TD className="font-mono">{h.name}</TD>
                      <TD>{h.language}</TD>
                      <TD><Badge tone={RISK_TONE[h.risk_level] || 'neutral'}>{h.risk_level}</Badge></TD>
                      <TD className="text-right tabular-nums">{h.security_score}</TD>
                      <TD className="text-right tabular-nums">{h.quality_score}</TD>
                      <TD className="text-right tabular-nums">{h.overall}</TD>
                      <TD className="text-right tabular-nums">{h.counts?.total ?? 0}</TD>
                    </TRow>
                    {expanded === h.id && (
                      <tr>
                        <td colSpan={10} className="border-b border-border bg-panel-2/40 px-4 py-3">
                          <div className="flex flex-wrap gap-4 text-xs text-muted">
                            <span>Grade <b className="text-text">{h.grade}</b></span>
                            <span>Bug probability <b className="text-text">{Math.round((h.bug_probability ?? 0) * 100)}%</b></span>
                            {['critical', 'high', 'medium', 'low'].map((k) => (
                              <span key={k}>{k} <b className="text-text">{h.counts?.[k] ?? 0}</b></span>
                            ))}
                          </div>
                        </td>
                      </tr>
                    )}
                  </React.Fragment>
                ))}
              </tbody>
            </Table>
            {filtered.length === 0 && <p className="p-4 text-sm text-muted">No scans match these filters.</p>}
            {pageCount > 1 && (
              <div className="flex items-center justify-between gap-3 border-t border-border px-3 py-2 text-xs text-muted">
                <span>{page * PAGE_SIZE + 1}-{Math.min(filtered.length, (page + 1) * PAGE_SIZE)} of {filtered.length}</span>
                <div className="flex items-center gap-2">
                  <button className="rounded border border-border-lite px-2 py-1 disabled:opacity-40" disabled={page === 0} onClick={() => setPage((p) => Math.max(0, p - 1))}>Prev</button>
                  <span>Page {page + 1} / {pageCount}</span>
                  <button className="rounded border border-border-lite px-2 py-1 disabled:opacity-40" disabled={page >= pageCount - 1} onClick={() => setPage((p) => Math.min(pageCount - 1, p + 1))}>Next</button>
                </div>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  )
}
