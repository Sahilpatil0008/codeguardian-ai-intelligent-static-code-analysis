import { describe, it, expect } from 'vitest'
import { deriveFixStatus, findingKey, latestAttemptFor } from './fixStatus.js'

const F = { rule_id: 'CG-S101', line: 12 }
const FIXABLE = ['CG-S101', 'CG-S102']

describe('deriveFixStatus', () => {
  it('is "no-fix" when the rule has no fix generator and nothing was attempted', () => {
    expect(deriveFixStatus({ rule_id: 'CG-Q302', line: 5 }, [], FIXABLE, false)).toBe('no-fix')
  })

  it('is "candidate" when the rule is fixable but nothing was attempted yet', () => {
    expect(deriveFixStatus(F, [], FIXABLE, false)).toBe('candidate')
  })

  it('is "verified" after a VERIFIED attempt that was not applied', () => {
    const attempts = [{ rule_id: 'CG-S101', line: 12, fixStatus: 'VERIFIED', applied: false }]
    expect(deriveFixStatus(F, attempts, FIXABLE, false)).toBe('verified')
  })

  it('is "verified" for VERIFIED_WITH_WARNINGS too', () => {
    const attempts = [{ rule_id: 'CG-S101', line: 12, fixStatus: 'VERIFIED_WITH_WARNINGS', applied: false }]
    expect(deriveFixStatus(F, attempts, FIXABLE, false)).toBe('verified')
  })

  it('is "applied" once the attempt was actually applied', () => {
    const attempts = [{ rule_id: 'CG-S101', line: 12, fixStatus: 'VERIFIED', applied: true }]
    expect(deriveFixStatus(F, attempts, FIXABLE, false)).toBe('applied')
  })

  it('is "no-fix" after a rejected attempt, not still "candidate"', () => {
    const attempts = [{ rule_id: 'CG-S101', line: 12, fixStatus: 'REJECTED', applied: false }]
    expect(deriveFixStatus(F, attempts, FIXABLE, false)).toBe('no-fix')
  })

  it('uses only the LATEST attempt when several exist for the same finding', () => {
    const attempts = [
      { rule_id: 'CG-S101', line: 12, fixStatus: 'REJECTED', applied: false },
      { rule_id: 'CG-S101', line: 12, fixStatus: 'VERIFIED', applied: false },
    ]
    expect(deriveFixStatus(F, attempts, FIXABLE, false)).toBe('verified')
  })

  it('is "stale" whenever the report is stale, regardless of any attempt history', () => {
    const attempts = [{ rule_id: 'CG-S101', line: 12, fixStatus: 'VERIFIED', applied: true }]
    expect(deriveFixStatus(F, attempts, FIXABLE, true)).toBe('stale')
  })

  it('never matches an attempt from a DIFFERENT line of the same rule', () => {
    const attempts = [{ rule_id: 'CG-S101', line: 999, fixStatus: 'VERIFIED', applied: true }]
    expect(deriveFixStatus(F, attempts, FIXABLE, false)).toBe('candidate')
  })
})

describe('findingKey / latestAttemptFor', () => {
  it('keys by rule_id + line', () => {
    expect(findingKey(F)).toBe('CG-S101:12')
  })

  it('returns null when there is no matching attempt', () => {
    expect(latestAttemptFor(F, [])).toBeNull()
  })
})
