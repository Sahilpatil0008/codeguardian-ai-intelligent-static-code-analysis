import { describe, it, expect } from 'vitest'
import { flattenRepoFindings, repoAsReportShape, repoFilesToCityBlocks, aggregateFileEntries, mergeFileIntoRepo, mergeManyFilesIntoRepo } from './repoAggregate.js'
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

describe('aggregateFileEntries', () => {
  it('mirrors the backend aggregate_file_entries formula', () => {
    const agg = aggregateFileEntries([
      { file: 'a.py', language: 'python', counts: { critical: 0, high: 1, medium: 0, low: 0, total: 1 }, security_score: 60, bug_probability: 0.4, quality: 70 },
      { file: 'b.py', language: 'python', counts: { critical: 0, high: 0, medium: 0, low: 0, total: 0 }, security_score: 100, bug_probability: 0.1, quality: 95 },
    ])
    expect(agg.files_scanned).toBe(2)
    expect(agg.languages).toEqual({ python: 1 })
    expect(agg.findings).toEqual({ critical: 0, high: 1, medium: 0, low: 0, total: 1 })
    expect(agg.risk_level).toBe('HIGH')
    expect(agg.avg_security_score).toBe(80)
    expect(agg.avg_quality_score).toBe(83)
    expect(agg.avg_bug_probability).toBeCloseTo(0.25, 5)
  })

  it('falls back to LOW risk / full scores for an empty file list', () => {
    const agg = aggregateFileEntries([])
    expect(agg).toMatchObject({ files_scanned: 0, languages: {}, avg_security_score: 100, avg_quality_score: 100, avg_bug_probability: 0, risk_level: 'LOW' })
  })
})

describe('mergeFileIntoRepo', () => {
  it('replaces an existing file entry and recomputes every repo-level aggregate', () => {
    const repo = {
      risk_level: 'HIGH', avg_quality_score: 70, avg_bug_probability: 0.4, avg_security_score: 60,
      languages: { python: 1 }, findings: { critical: 0, high: 1, medium: 0, low: 0, total: 1 },
      files: [{ file: 'bad.py', language: 'python', security_score: 60, quality: 70, bug_probability: 0.4,
                counts: { critical: 0, high: 1, medium: 0, low: 0, total: 1 },
                findings: [{ rule_id: 'R1', type: 'security', severity: 'high', line: 1 }] }],
    }
    const updated = mergeFileIntoRepo(repo, 'bad.py', {
      language: 'python', security_score: 100, quality: 95, bug_probability: 0.1,
      counts: { critical: 0, high: 0, medium: 0, low: 0, total: 0 }, findings: [],
    })
    expect(updated.files).toHaveLength(1)
    expect(updated.files[0].findings).toEqual([])
    expect(updated.findings).toEqual({ critical: 0, high: 0, medium: 0, low: 0, total: 0 })
    expect(updated.risk_level).toBe('LOW')
    expect(updated.avg_security_score).toBe(100)
    expect(updated.avg_quality_score).toBe(95)
    // the stale pre-merge repo object is left untouched
    expect(repo.risk_level).toBe('HIGH')
  })

  it('appends a newly-analyzed file that was not in repo.files before', () => {
    const repo = { files: [], languages: {}, findings: { critical: 0, high: 0, medium: 0, low: 0, total: 0 }, risk_level: 'LOW' }
    const updated = mergeFileIntoRepo(repo, 'new.py', {
      language: 'python', security_score: 80, quality: 90, bug_probability: 0.2,
      counts: { critical: 0, high: 0, medium: 1, low: 0, total: 1 }, findings: [{ rule_id: 'R2', type: 'quality', severity: 'medium', line: 3 }],
    })
    expect(updated.files).toHaveLength(1)
    expect(updated.files[0].file).toBe('new.py')
    expect(updated.findings.total).toBe(1)
    expect(updated.risk_level).toBe('MEDIUM')
  })
})

describe('mergeManyFilesIntoRepo', () => {
  it('folds patches for several files into one aggregate recompute, same result as merging one at a time', () => {
    const repo = {
      files: [
        { file: 'a.py', language: 'python', security_score: 60, quality: 70, bug_probability: 0.4,
          counts: { critical: 0, high: 1, medium: 0, low: 0, total: 1 }, findings: [{ rule_id: 'R1', type: 'security', severity: 'high', line: 1 }] },
        { file: 'b.py', language: 'python', security_score: 50, quality: 60, bug_probability: 0.5,
          counts: { critical: 1, high: 0, medium: 0, low: 0, total: 1 }, findings: [{ rule_id: 'R2', type: 'security', severity: 'critical', line: 2 }] },
      ],
    }
    const updated = mergeManyFilesIntoRepo(repo, {
      'a.py': { security_score: 100, quality: 95, bug_probability: 0.1, counts: { critical: 0, high: 0, medium: 0, low: 0, total: 0 }, findings: [] },
      'b.py': { security_score: 100, quality: 95, bug_probability: 0.1, counts: { critical: 0, high: 0, medium: 0, low: 0, total: 0 }, findings: [] },
    })
    expect(updated.files).toHaveLength(2)
    expect(updated.findings).toEqual({ critical: 0, high: 0, medium: 0, low: 0, total: 0 })
    expect(updated.risk_level).toBe('LOW')
    expect(updated.avg_security_score).toBe(100)
  })

  it('preserves untouched files unchanged', () => {
    const repo = { files: [{ file: 'a.py', language: 'python', security_score: 60, counts: { total: 0, critical: 0, high: 0, medium: 0, low: 0 } }] }
    const updated = mergeManyFilesIntoRepo(repo, {})
    expect(updated.files).toEqual(repo.files)
  })
})
