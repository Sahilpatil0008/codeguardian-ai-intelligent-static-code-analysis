import React, { useEffect, useMemo, useState } from 'react'
import { BookOpen } from 'lucide-react'
import { PageHeader } from '../shell/PageHeader.jsx'
import { EmptyState } from '../components/ui/EmptyState.jsx'
import { Skeleton } from '../components/ui/Skeleton.jsx'
import { Select } from '../components/ui/Select.jsx'
import { Checkbox } from '../components/ui/Checkbox.jsx'
import { SeverityBadge } from '../components/ui/Badge.jsx'
import { DataTable } from '../components/ui/DataTable.jsx'
import { fetchRules } from '../api.js'
import { useSettings } from '../state/useSettings.js'

const ALL = { value: '', label: 'All' }
const SEV_RANK = { critical: 4, high: 3, medium: 2, low: 1 }

/** Searchable rule registry - every row comes from GET /api/rules, generated live from the rule files. */
export default function Rules() {
  const [rules, setRules] = useState(null)
  const [error, setError] = useState(null)
  const [query, setQuery] = useState('')
  const [language, setLanguage] = useState('')
  const [category, setCategory] = useState('')
  const [severity, setSeverity] = useState('')
  const { settings, update } = useSettings()
  const disabled = new Set(settings.disabledRuleIds || [])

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

  const toggleEnabled = (ruleId) => {
    const next = new Set(settings.disabledRuleIds || [])
    if (next.has(ruleId)) next.delete(ruleId); else next.add(ruleId)
    update({ disabledRuleIds: [...next] })
  }

  const columns = [
    {
      key: 'enabled', label: 'Enabled', width: 70,
      render: (r) => (
        <Checkbox
          checked={!disabled.has(r.id)}
          onChange={() => toggleEnabled(r.id)}
          aria-label={disabled.has(r.id) ? `Enable ${r.id}` : `Disable ${r.id}`}
        />
      ),
    },
    { key: 'id', label: 'ID', sortable: true, mono: true, accent: true },
    { key: 'language', label: 'Language', sortable: true },
    { key: 'category', label: 'Category', sortable: true, render: (r) => <span className="capitalize">{r.category}</span> },
    {
      key: 'severity', label: 'Severity', sortable: true,
      sortValue: (r) => SEV_RANK[r.severity] || 0,
      render: (r) => <SeverityBadge severity={r.severity} compact={false} />,
    },
    { key: 'cwe', label: 'CWE', mono: true, render: (r) => r.cwe || '—' },
  ]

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
        {disabled.size > 0 && (
          <span className="text-xs text-dim">
            {disabled.size} rule(s) disabled in this browser - their findings are hidden from Issues/Overview lists, not from the engine.
          </span>
        )}
      </div>

      <div className="overflow-hidden rounded-lg border border-border bg-panel">
        <DataTable
          columns={columns}
          rows={filtered}
          rowKey={(r, i) => `${r.id}-${r.severity}-${r.cwe}-${i}`}
          defaultSort={{ key: 'id', dir: 'asc' }}
          pageSize={25}
          emptyTitle="No rules match these filters"
        />
      </div>
    </div>
  )
}
