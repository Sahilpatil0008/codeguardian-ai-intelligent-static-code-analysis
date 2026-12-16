import React, { useEffect, useMemo, useState } from 'react'
import { BookOpen } from 'lucide-react'
import { PageHeader } from '../shell/PageHeader.jsx'
import { EmptyState } from '../components/ui/EmptyState.jsx'
import { Skeleton } from '../components/ui/Skeleton.jsx'
import { Select } from '../components/ui/Select.jsx'
import { SeverityBadge } from '../components/ui/Badge.jsx'
import { Table, THead, TRow, TH, TD } from '../components/ui/Table.jsx'
import { fetchRules } from '../api.js'

const ALL = { value: '', label: 'All' }

/** Searchable rule registry - every row comes from GET /api/rules, generated live from the rule files. */
export default function Rules() {
  const [rules, setRules] = useState(null)
  const [error, setError] = useState(null)
  const [query, setQuery] = useState('')
  const [language, setLanguage] = useState('')
  const [category, setCategory] = useState('')
  const [severity, setSeverity] = useState('')

  useEffect(() => {
    fetchRules().then(setRules).catch((e) => setError(e.message))
  }, [])

  const options = useMemo(() => {
    if (!rules) return { languages: [], categories: [], severities: [] }
    const uniq = (key) => [...new Set(rules.map((r) => r[key]).filter(Boolean))].sort()
    return { languages: uniq('language'), categories: uniq('category'), severities: uniq('severity') }
  }, [rules])

  const filtered = useMemo(() => {
    if (!rules) return []
    const q = query.trim().toLowerCase()
    return rules.filter((r) =>
      (!language || r.language === language) &&
      (!category || r.category === category) &&
      (!severity || r.severity === severity) &&
      (!q || r.id.toLowerCase().includes(q) || (r.cwe || '').toLowerCase().includes(q) || (r.category || '').toLowerCase().includes(q))
    )
  }, [rules, query, language, category, severity])

  if (error) return <EmptyState icon={BookOpen} title="Could not load rules" description={error} />
  if (!rules) return <div className="space-y-3"><Skeleton className="h-10 w-full" /><Skeleton className="h-64 w-full" /></div>

  const distinctIds = new Set(rules.map((r) => r.id)).size

  return (
    <div>
      <PageHeader
        title="Rules"
        subtitle={`${distinctIds} distinct rule(s) across ${rules.length} registered check(s) — generated live from the rule files, never hand-counted.`}
      />
      <div className="mb-3 flex flex-wrap items-end gap-2">
        <label className="flex flex-col gap-1 text-xs font-medium text-muted">
          Search
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="id, CWE, category…"
            className="h-9 w-56 rounded-md border border-border-lite bg-panel-2 px-3 text-sm text-text focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          />
        </label>
        <Select label="Language" value={language} onChange={(e) => setLanguage(e.target.value)} options={[ALL, ...options.languages.map((v) => ({ value: v, label: v }))]} />
        <Select label="Category" value={category} onChange={(e) => setCategory(e.target.value)} options={[ALL, ...options.categories.map((v) => ({ value: v, label: v }))]} />
        <Select label="Severity" value={severity} onChange={(e) => setSeverity(e.target.value)} options={[ALL, ...options.severities.map((v) => ({ value: v, label: v }))]} />
      </div>

      <div className="overflow-hidden rounded-lg border border-border bg-panel">
        <Table>
          <THead>
            <TRow><TH>ID</TH><TH>Language</TH><TH>Category</TH><TH>Severity</TH><TH>CWE</TH></TRow>
          </THead>
          <tbody>
            {filtered.map((r, i) => (
              <TRow key={`${r.id}-${r.severity}-${r.cwe}-${i}`}>
                <TD className="font-mono text-accent">{r.id}</TD>
                <TD>{r.language}</TD>
                <TD className="capitalize">{r.category}</TD>
                <TD><SeverityBadge severity={r.severity} compact={false} /></TD>
                <TD className="font-mono text-dim">{r.cwe || '—'}</TD>
              </TRow>
            ))}
          </tbody>
        </Table>
        {filtered.length === 0 && <p className="p-4 text-sm text-muted">No rules match these filters.</p>}
      </div>
    </div>
  )
}
