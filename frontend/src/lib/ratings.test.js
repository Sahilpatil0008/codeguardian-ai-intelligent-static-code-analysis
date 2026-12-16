import { describe, it, expect } from 'vitest'
import {
  computeSecurityRating,
  computeReliabilityRating,
  computeMaintainabilityRating,
  evaluateQualityGate,
  makeGateConditions,
  DEFAULT_GATE_CONDITIONS,
} from './ratings.js'

function finding(type, severity) {
  return { type, severity, rule_id: 'X', line: 1 }
}

describe('computeSecurityRating', () => {
  it('rates A when there are no security findings', () => {
    expect(computeSecurityRating([])).toBe('A')
    expect(computeSecurityRating([finding('bug', 'critical')])).toBe('A')
  })

  it.each([
    ['low', 'B'],
    ['medium', 'C'],
    ['high', 'D'],
    ['critical', 'E'],
  ])('rates %s security findings as %s', (severity, expected) => {
    expect(computeSecurityRating([finding('security', severity)])).toBe(expected)
  })

  it('uses the single worst severity among several findings', () => {
    const findings = [finding('security', 'low'), finding('security', 'high'), finding('security', 'medium')]
    expect(computeSecurityRating(findings)).toBe('D')
  })
})

describe('computeReliabilityRating', () => {
  it('looks at bug-type findings, ignoring security and quality', () => {
    const findings = [finding('security', 'critical'), finding('quality', 'critical'), finding('bug', 'low')]
    expect(computeReliabilityRating(findings)).toBe('B')
  })

  it('also counts correctness-type findings (e.g. undefined-variable NameErrors)', () => {
    const findings = [finding('security', 'critical'), finding('correctness', 'high')]
    expect(computeReliabilityRating(findings)).toBe('D')
  })

  it('does not count performance-type findings', () => {
    expect(computeReliabilityRating([finding('performance', 'critical')])).toBe('A')
  })

  it('rates A with no bug findings at all', () => {
    expect(computeReliabilityRating([finding('security', 'critical')])).toBe('A')
  })
})

describe('computeMaintainabilityRating', () => {
  it.each([
    [95, 'A'],
    [90, 'A'],
    [89, 'B'],
    [80, 'B'],
    [79, 'C'],
    [70, 'C'],
    [69, 'D'],
    [50, 'D'],
    [49, 'E'],
    [0, 'E'],
  ])('bands a score of %s as %s', (score, expected) => {
    expect(computeMaintainabilityRating(score)).toBe(expected)
  })

  it('rates E when the score is missing', () => {
    expect(computeMaintainabilityRating(null)).toBe('E')
    expect(computeMaintainabilityRating(undefined)).toBe('E')
  })
})

describe('evaluateQualityGate', () => {
  const baseReport = {
    summary: { counts: { critical: 0, high: 0, medium: 0, low: 0 }, risk_level: 'LOW' },
    findings: [],
  }

  it('passes a clean report with all three default conditions green', () => {
    const gate = evaluateQualityGate(baseReport)
    expect(gate.passed).toBe(true)
    expect(gate.conditions).toHaveLength(3)
    expect(gate.conditions.every((c) => c.passed)).toBe(true)
  })

  it('fails and reports exactly which condition broke on a critical finding', () => {
    const report = {
      summary: { counts: { critical: 1, high: 0, medium: 0, low: 0 }, risk_level: 'CRITICAL' },
      findings: [finding('security', 'critical')],
    }
    const gate = evaluateQualityGate(report)
    expect(gate.passed).toBe(false)
    const byId = Object.fromEntries(gate.conditions.map((c) => [c.id, c]))
    expect(byId['no-critical-findings'].passed).toBe(false)
    expect(byId['no-critical-findings'].actual).toBe('1')
    expect(byId['security-rating'].passed).toBe(false)
    expect(byId['security-rating'].actual).toBe('E')
    expect(byId['ml-risk-not-critical'].passed).toBe(false)
  })

  it('fails only the security-rating condition on a high-severity finding with non-critical risk', () => {
    const report = {
      summary: { counts: { critical: 0, high: 1, medium: 0, low: 0 }, risk_level: 'HIGH' },
      findings: [finding('security', 'high')],
    }
    const gate = evaluateQualityGate(report)
    expect(gate.passed).toBe(false)
    const byId = Object.fromEntries(gate.conditions.map((c) => [c.id, c]))
    expect(byId['no-critical-findings'].passed).toBe(true)
    expect(byId['security-rating'].passed).toBe(false)
    expect(byId['ml-risk-not-critical'].passed).toBe(true)
  })

  it('accepts a custom condition list without touching the defaults', () => {
    const alwaysFail = [{ id: 'never', label: 'Never passes', evaluate: () => ({ passed: false, actual: 'x', threshold: 'y' }) }]
    const gate = evaluateQualityGate(baseReport, alwaysFail)
    expect(gate.passed).toBe(false)
    expect(gate.conditions).toEqual([{ id: 'never', label: 'Never passes', passed: false, actual: 'x', threshold: 'y' }])
    expect(DEFAULT_GATE_CONDITIONS).toHaveLength(3)
  })
})

describe('makeGateConditions', () => {
  it('matches the defaults when no overrides are given', () => {
    const report = {
      summary: { counts: { critical: 0, high: 0, medium: 0, low: 0 }, risk_level: 'LOW' },
      findings: [],
    }
    expect(evaluateQualityGate(report, makeGateConditions()).passed).toBe(true)
  })

  it('a raised maxCritical threshold lets a report with critical findings pass', () => {
    const report = {
      summary: { counts: { critical: 2, high: 0, medium: 0, low: 0 }, risk_level: 'HIGH' },
      findings: [],
    }
    const strict = evaluateQualityGate(report, makeGateConditions({ maxCritical: 0 }))
    const relaxed = evaluateQualityGate(report, makeGateConditions({ maxCritical: 2 }))
    expect(strict.conditions.find((c) => c.id === 'no-critical-findings').passed).toBe(false)
    expect(relaxed.conditions.find((c) => c.id === 'no-critical-findings').passed).toBe(true)
  })

  it('a lower minSecurityRating floor (e.g. D) lets a worse security rating pass', () => {
    const report = {
      summary: { counts: { critical: 0, high: 1, medium: 0, low: 0 }, risk_level: 'HIGH' },
      findings: [{ type: 'security', severity: 'high' }], // -> rating D
    }
    const strict = evaluateQualityGate(report, makeGateConditions({ minSecurityRating: 'C' }))
    const relaxed = evaluateQualityGate(report, makeGateConditions({ minSecurityRating: 'D' }))
    expect(strict.conditions.find((c) => c.id === 'security-rating').passed).toBe(false)
    expect(relaxed.conditions.find((c) => c.id === 'security-rating').passed).toBe(true)
  })

  it('keeps the ML-risk condition fixed regardless of overrides', () => {
    const conditions = makeGateConditions({ maxCritical: 5, minSecurityRating: 'E' })
    expect(conditions.find((c) => c.id === 'ml-risk-not-critical')).toBe(DEFAULT_GATE_CONDITIONS[2])
  })
})
