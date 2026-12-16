/**
 * Pure filter/sort/group/facet-count helpers for the Issues page. Kept
 * dependency-free from React so they're trivially unit-testable and so the
 * same logic could serve a future repository-wide issues view without
 * change.
 */

export const SEVERITY_RANK = { critical: 4, high: 3, medium: 2, low: 1 }

export const EMPTY_FILTERS = {
  severities: [],
  types: [],
  ruleIds: [],
  cwes: [],
  files: [],
  languages: [],
  minConfidence: 0,
  status: 'all', // 'all' | 'open' | 'fixed'
}

function matchesFacet(value, selected) {
  return selected.length === 0 || selected.includes(value)
}

/** Applies every active filter. `rows` must each have a `status` field ('open' | 'fixed'). */
export function filterIssues(rows, filters = EMPTY_FILTERS) {
  const f = { ...EMPTY_FILTERS, ...filters }
  return rows.filter((r) =>
    matchesFacet(r.severity, f.severities) &&
    matchesFacet(r.type, f.types) &&
    matchesFacet(r.rule_id, f.ruleIds) &&
    matchesFacet(r.cwe, f.cwes) &&
    matchesFacet(r.file || r.filename, f.files) &&
    matchesFacet(r.language, f.languages) &&
    (r.confidence ?? 1) >= f.minConfidence &&
    (f.status === 'all' || r.status === f.status)
  )
}

/**
 * Counts how many rows would match each value of one facet, holding every
 * OTHER active filter fixed (standard faceted-search semantics) - so
 * checking "critical" doesn't make every other severity's count vanish.
 */
export function facetCounts(rows, filters, facetKey, valueOf) {
  const withoutThisFacet = { ...EMPTY_FILTERS, ...filters, [facetKey]: [] }
  const base = filterIssues(rows, withoutThisFacet)
  const counts = new Map()
  for (const r of base) {
    const v = valueOf(r)
    if (v == null) continue
    counts.set(v, (counts.get(v) || 0) + 1)
  }
  return counts
}

const SORTERS = {
  severity: (a, b) => SEVERITY_RANK[b.severity] - SEVERITY_RANK[a.severity] || a.line - b.line,
  confidence: (a, b) => (b.confidence ?? 0) - (a.confidence ?? 0),
  line: (a, b) => a.line - b.line,
  file: (a, b) => (a.file || a.filename || '').localeCompare(b.file || b.filename || '') || a.line - b.line,
}

export function sortIssues(rows, sortBy = 'severity') {
  const sorter = SORTERS[sortBy] || SORTERS.severity
  return [...rows].sort(sorter)
}

const GROUPERS = {
  file: (r) => r.file || r.filename || 'unknown',
  rule: (r) => r.rule_id,
  severity: (r) => r.severity,
}

/** Returns [{ key, rows }] - `groupBy` null/'none' returns a single unlabelled group. */
export function groupIssues(rows, groupBy) {
  const keyOf = GROUPERS[groupBy]
  if (!keyOf) return [{ key: null, rows }]
  const groups = new Map()
  for (const r of rows) {
    const k = keyOf(r)
    if (!groups.has(k)) groups.set(k, [])
    groups.get(k).push(r)
  }
  return [...groups.entries()].map(([key, groupRows]) => ({ key, rows: groupRows }))
}
