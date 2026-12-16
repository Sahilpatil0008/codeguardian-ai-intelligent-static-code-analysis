import { describe, it, expect } from 'vitest'
import { compareRepoScans } from './repoCompare.js'

function scan({ files, security = 80, quality = 70, total = 0 }) {
  return { avg_security_score: security, avg_quality_score: quality, findings: { total }, files }
}

describe('compareRepoScans', () => {
  it('classifies a finding present in both scans as unchanged', () => {
    const previous = scan({ files: [{ file: 'a.py', findings: [{ rule_id: 'R1', line: 3 }] }] })
    const current = scan({ files: [{ file: 'a.py', findings: [{ rule_id: 'R1', line: 3 }] }] })
    const diff = compareRepoScans(current, previous)
    expect(diff.unchanged).toHaveLength(1)
    expect(diff.added).toHaveLength(0)
    expect(diff.fixed).toHaveLength(0)
  })

  it('classifies a finding only in the current scan as added', () => {
    const previous = scan({ files: [{ file: 'a.py', findings: [] }] })
    const current = scan({ files: [{ file: 'a.py', findings: [{ rule_id: 'R1', line: 3 }] }] })
    const diff = compareRepoScans(current, previous)
    expect(diff.added).toHaveLength(1)
    expect(diff.added[0].rule_id).toBe('R1')
  })

  it('classifies a finding only in the previous scan as fixed', () => {
    const previous = scan({ files: [{ file: 'a.py', findings: [{ rule_id: 'R1', line: 3 }] }] })
    const current = scan({ files: [{ file: 'a.py', findings: [] }] })
    const diff = compareRepoScans(current, previous)
    expect(diff.fixed).toHaveLength(1)
  })

  it('treats the same rule at a different line in a different file as a distinct finding', () => {
    const previous = scan({ files: [{ file: 'a.py', findings: [{ rule_id: 'R1', line: 3 }] }] })
    const current = scan({ files: [{ file: 'b.py', findings: [{ rule_id: 'R1', line: 3 }] }] })
    const diff = compareRepoScans(current, previous)
    expect(diff.added).toHaveLength(1)
    expect(diff.fixed).toHaveLength(1)
    expect(diff.unchanged).toHaveLength(0)
  })

  it('computes real score deltas from the two scans, not a fabricated trend', () => {
    const previous = scan({ files: [], security: 70, quality: 60, total: 10 })
    const current = scan({ files: [], security: 85, quality: 55, total: 7 })
    const diff = compareRepoScans(current, previous)
    expect(diff.deltas).toEqual({ security: 15, quality: -5, findings: -3 })
  })
})
