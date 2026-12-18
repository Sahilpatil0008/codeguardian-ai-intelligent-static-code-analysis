import { describe, it, expect } from 'vitest'
import { flattenRepoFindings, repoAsReportShape, repoFilesToCityBlocks } from './repoAggregate.js'
import { computeSecurityRating, evaluateQualityGate } from './ratings.js'

function repo() {
  return {
    risk_level: 'HIGH',
    avg_bug_probability: 0.4,
    avg_quality_score: 72,
    findings: { critical: 0, high: 2, medium: 1, low: 0, total: 3 },
    files: [
      { file: 'a.py', language: 'python', findings: [{ rule_id: 'R1', type: 'security', severity: 'high', line: 1 }] },
      { file: 'b.py', language: 'python', findings: [{ rule_id: 'R2', type: 'security', severity: 'high', line: 5 }, { rule_id: 'R3', type: 'quality', severity: 'medium', line: 9 }] },
      { file: 'c.py', language: 'python', findings: [] },
    ],
  }
}

describe('flattenRepoFindings', () => {
  it('collects every finding across every file, tagging file and language', () => {
    const flat = flattenRepoFindings(repo())
    expect(flat).toHaveLength(3)
    expect(flat.map((f) => f.file)).toEqual(['a.py', 'b.py', 'b.py'])
    expect(flat.every((f) => f.language === 'python')).toBe(true)
  })

  it('returns an empty array for a repo with no files', () => {
    expect(flattenRepoFindings({ files: [] })).toEqual([])
  })
})

describe('repoAsReportShape', () => {
  it('reuses the backend-provided aggregate counts rather than recomputing them', () => {
    const shaped = repoAsReportShape(repo())
    expect(shaped.summary.counts).toEqual({ critical: 0, high: 2, medium: 1, low: 0, total: 3 })
    expect(shaped.summary.risk_level).toBe('HIGH')
    expect(shaped.quality.score).toBe(72)
    expect(shaped.findings).toHaveLength(3)
  })

  it('plugs directly into evaluateQualityGate and computeSecurityRating unmodified', () => {
    const shaped = repoAsReportShape(repo())
    expect(computeSecurityRating(shaped.findings)).toBe('D') // worst security finding is "high"
    const gate = evaluateQualityGate(shaped)
    expect(gate.passed).toBe(false) // security rating D fails the "C or better" condition
    expect(gate.conditions.find((c) => c.id === 'security-rating').passed).toBe(false)
  })
})

describe('repoFilesToCityBlocks', () => {
  it('maps every analyzed file to exactly one real block, never fabricating one', () => {
    const blocks = repoFilesToCityBlocks(repo())
    expect(blocks).toHaveLength(3)
    expect(blocks.map((b) => b.name)).toEqual(['a.py', 'b.py', 'c.py'])
    expect(blocks.map((b) => b.path)).toEqual(['a.py', 'b.py', 'c.py'])
  })

  it('returns an empty array when the repo has no analyzed files', () => {
    expect(repoFilesToCityBlocks({ files: [] })).toEqual([])
  })
})
