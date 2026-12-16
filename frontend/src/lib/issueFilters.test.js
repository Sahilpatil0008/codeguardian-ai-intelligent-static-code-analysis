import { describe, it, expect } from 'vitest'
import { filterIssues, facetCounts, sortIssues, groupIssues, EMPTY_FILTERS } from './issueFilters.js'

function row(overrides) {
  return {
    rule_id: 'R1', type: 'security', severity: 'high', line: 1, cwe: 'CWE-1',
    confidence: 0.9, status: 'open', file: 'a.py', language: 'python',
    ...overrides,
  }
}

describe('filterIssues', () => {
  const rows = [
    row({ rule_id: 'R1', severity: 'critical', line: 1, status: 'open' }),
    row({ rule_id: 'R2', severity: 'low', line: 2, status: 'open', confidence: 0.3 }),
    row({ rule_id: 'R3', severity: 'high', line: 3, status: 'fixed' }),
  ]

  it('returns everything when no filters are active', () => {
    expect(filterIssues(rows, EMPTY_FILTERS)).toHaveLength(3)
  })

  it('filters by a single severity', () => {
    const out = filterIssues(rows, { ...EMPTY_FILTERS, severities: ['critical'] })
    expect(out.map((r) => r.rule_id)).toEqual(['R1'])
  })

  it('filters by multiple selected severities (OR within a facet)', () => {
    const out = filterIssues(rows, { ...EMPTY_FILTERS, severities: ['critical', 'low'] })
    expect(out.map((r) => r.rule_id).sort()).toEqual(['R1', 'R2'])
  })

  it('filters by minimum confidence', () => {
    const out = filterIssues(rows, { ...EMPTY_FILTERS, minConfidence: 0.5 })
    expect(out.map((r) => r.rule_id).sort()).toEqual(['R1', 'R3'])
  })

  it('filters by status', () => {
    expect(filterIssues(rows, { ...EMPTY_FILTERS, status: 'fixed' }).map((r) => r.rule_id)).toEqual(['R3'])
    expect(filterIssues(rows, { ...EMPTY_FILTERS, status: 'open' })).toHaveLength(2)
  })

  it('combines multiple facets with AND', () => {
    const out = filterIssues(rows, { ...EMPTY_FILTERS, severities: ['critical', 'high'], status: 'open' })
    expect(out.map((r) => r.rule_id)).toEqual(['R1'])
  })
})

describe('facetCounts', () => {
  const rows = [
    row({ rule_id: 'R1', severity: 'critical', type: 'security' }),
    row({ rule_id: 'R2', severity: 'high', type: 'bug' }),
    row({ rule_id: 'R3', severity: 'high', type: 'security' }),
  ]

  it('counts a facet ignoring that facet own selection, but respecting others', () => {
    // selecting "security" for type should not zero out the severity counts for bug findings
    const counts = facetCounts(rows, { ...EMPTY_FILTERS, types: ['security'] }, 'types', (r) => r.type)
    expect(counts.get('security')).toBe(2)
    expect(counts.get('bug')).toBe(1)
  })

  it('narrows counts when a different facet is active', () => {
    const counts = facetCounts(rows, { ...EMPTY_FILTERS, severities: ['high'] }, 'types', (r) => r.type)
    expect(counts.get('bug')).toBe(1)
    expect(counts.get('security')).toBe(1)
  })
})

describe('sortIssues', () => {
  it('sorts by severity, highest first, then by line', () => {
    const rows = [row({ rule_id: 'A', severity: 'low', line: 1 }), row({ rule_id: 'B', severity: 'critical', line: 5 }), row({ rule_id: 'C', severity: 'critical', line: 2 })]
    expect(sortIssues(rows, 'severity').map((r) => r.rule_id)).toEqual(['C', 'B', 'A'])
  })

  it('sorts by confidence, highest first', () => {
    const rows = [row({ rule_id: 'A', confidence: 0.5 }), row({ rule_id: 'B', confidence: 0.9 })]
    expect(sortIssues(rows, 'confidence').map((r) => r.rule_id)).toEqual(['B', 'A'])
  })

  it('sorts by line ascending', () => {
    const rows = [row({ rule_id: 'A', line: 9 }), row({ rule_id: 'B', line: 2 })]
    expect(sortIssues(rows, 'line').map((r) => r.rule_id)).toEqual(['B', 'A'])
  })

  it('does not mutate the input array', () => {
    const rows = [row({ rule_id: 'A', line: 9 }), row({ rule_id: 'B', line: 2 })]
    sortIssues(rows, 'line')
    expect(rows.map((r) => r.rule_id)).toEqual(['A', 'B'])
  })
})

describe('groupIssues', () => {
  it('groups by rule', () => {
    const rows = [row({ rule_id: 'R1' }), row({ rule_id: 'R1' }), row({ rule_id: 'R2' })]
    const groups = groupIssues(rows, 'rule')
    expect(groups).toHaveLength(2)
    expect(groups.find((g) => g.key === 'R1').rows).toHaveLength(2)
  })

  it('returns a single ungrouped bucket when groupBy is falsy', () => {
    const rows = [row({}), row({})]
    expect(groupIssues(rows, null)).toEqual([{ key: null, rows }])
  })
})
