import { describe, it, expect } from 'vitest'
import { countBy, securityFindings } from './securityBreakdown.js'

describe('countBy', () => {
  it('counts real occurrences, skipping null/empty keys', () => {
    const items = [{ cwe: 'CWE-89' }, { cwe: 'CWE-89' }, { cwe: '' }, { cwe: null }, { cwe: 'CWE-502' }]
    expect(countBy(items, (i) => i.cwe)).toEqual({ 'CWE-89': 2, 'CWE-502': 1 })
  })

  it('returns an empty object for an empty list', () => {
    expect(countBy([], (i) => i.cwe)).toEqual({})
  })
})

describe('securityFindings', () => {
  it('keeps only type === security', () => {
    const findings = [{ type: 'security' }, { type: 'bug' }, { type: 'security' }, { type: 'quality' }]
    expect(securityFindings(findings)).toHaveLength(2)
  })

  it('handles undefined input without throwing', () => {
    expect(securityFindings(undefined)).toEqual([])
  })
})
