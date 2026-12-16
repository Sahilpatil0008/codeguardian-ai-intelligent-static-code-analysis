import React from 'react'
import { Checkbox } from '../ui/Checkbox.jsx'
import { Select } from '../ui/Select.jsx'
import { facetCounts, EMPTY_FILTERS } from '../../lib/issueFilters.js'

function FacetGroup({ title, options, selected, onToggle }) {
  if (options.length === 0) return null
  return (
    <div className="border-b border-border pb-3 mb-3 last:border-0 last:mb-0 last:pb-0">
      <div className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-dim">{title}</div>
      <div className="max-h-40 space-y-1 overflow-y-auto pr-1">
        {options.map(({ value, label, count }) => (
          <div key={value} className="flex items-center justify-between gap-2">
            <Checkbox
              label={<span className="truncate">{label}</span>}
              checked={selected.includes(value)}
              onChange={() => onToggle(value)}
            />
            <span className="shrink-0 text-xs tabular-nums text-dim">{count}</span>
          </div>
        ))}
      </div>
    </div>
  )
}

/**
 * Left-rail filter facets. Counts are computed holding every OTHER active
 * filter fixed (facetCounts in lib/issueFilters.js) so selecting one value
 * never silently zeroes out the others.
 */
export function FacetPanel({ rows, filters, onChange }) {
  const toggle = (key, value) => {
    const current = filters[key] || []
    const next = current.includes(value) ? current.filter((v) => v !== value) : [...current, value]
    onChange({ ...filters, [key]: next })
  }

  const severityOptions = [...facetCounts(rows, filters, 'severities', (r) => r.severity)]
    .sort((a, b) => b[1] - a[1])
    .map(([value, count]) => ({ value, label: value, count }))
  const typeOptions = [...facetCounts(rows, filters, 'types', (r) => r.type)]
    .map(([value, count]) => ({ value, label: value, count }))
  const ruleOptions = [...facetCounts(rows, filters, 'ruleIds', (r) => r.rule_id)]
    .sort((a, b) => b[1] - a[1])
    .map(([value, count]) => ({ value, label: value, count }))
  const cweOptions = [...facetCounts(rows, filters, 'cwes', (r) => r.cwe)]
    .filter(([value]) => value)
    .map(([value, count]) => ({ value, label: value, count }))
  const fileOptions = [...facetCounts(rows, filters, 'files', (r) => r.file || r.filename)]
    .map(([value, count]) => ({ value, label: value, count }))
  const languageOptions = [...facetCounts(rows, filters, 'languages', (r) => r.language)]
    .filter(([value]) => value)
    .map(([value, count]) => ({ value, label: value, count }))

  return (
    <div className="w-64 shrink-0 rounded-lg border border-border bg-panel p-4">
      <div className="mb-3">
        <Select
          label="Status"
          value={filters.status}
          onChange={(e) => onChange({ ...filters, status: e.target.value })}
          options={[
            { value: 'all', label: 'All' },
            { value: 'open', label: 'Open' },
            { value: 'fixed', label: 'Fixed this session' },
          ]}
        />
      </div>

      <div className="mb-3 border-b border-border pb-3">
        <div className="mb-1.5 flex items-center justify-between text-xs font-semibold uppercase tracking-wide text-dim">
          <span>Confidence ≥</span>
          <span className="tabular-nums text-text">{Math.round(filters.minConfidence * 100)}%</span>
        </div>
        <input
          type="range"
          min={0}
          max={100}
          step={5}
          value={Math.round(filters.minConfidence * 100)}
          onChange={(e) => onChange({ ...filters, minConfidence: Number(e.target.value) / 100 })}
          className="w-full accent-[var(--app-accent)]"
          aria-label="Minimum confidence"
        />
      </div>

      <FacetGroup title="Severity" options={severityOptions} selected={filters.severities} onToggle={(v) => toggle('severities', v)} />
      <FacetGroup title="Type" options={typeOptions} selected={filters.types} onToggle={(v) => toggle('types', v)} />
      <FacetGroup title="Rule" options={ruleOptions} selected={filters.ruleIds} onToggle={(v) => toggle('ruleIds', v)} />
      <FacetGroup title="CWE" options={cweOptions} selected={filters.cwes} onToggle={(v) => toggle('cwes', v)} />
      <FacetGroup title="File" options={fileOptions} selected={filters.files} onToggle={(v) => toggle('files', v)} />
      <FacetGroup title="Language" options={languageOptions} selected={filters.languages} onToggle={(v) => toggle('languages', v)} />

      {JSON.stringify(filters) !== JSON.stringify(EMPTY_FILTERS) && (
        <button
          className="mt-3 w-full rounded-md border border-border-lite py-1.5 text-xs text-muted hover:text-text"
          onClick={() => onChange(EMPTY_FILTERS)}
        >
          Clear all filters
        </button>
      )}
    </div>
  )
}
