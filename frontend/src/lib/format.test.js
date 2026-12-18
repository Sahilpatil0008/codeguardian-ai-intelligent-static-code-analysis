import { describe, it, expect } from 'vitest'
import { formatNumber, formatPercent, formatScore } from './format.js'

describe('formatNumber', () => {
  it('rounds a real number', () => {
    expect(formatNumber(42.6)).toBe('43')
  })
  it('respects digits', () => {
    expect(formatNumber(42.567, { digits: 2 })).toBe('42.57')
  })
  it('is N/A for null, undefined and NaN - never 0, never "null"', () => {
    expect(formatNumber(null)).toBe('N/A')
    expect(formatNumber(undefined)).toBe('N/A')
    expect(formatNumber(NaN)).toBe('N/A')
  })
})

describe('formatPercent', () => {
  it('formats a 0..1 fraction as a percent', () => {
    expect(formatPercent(0.647)).toBe('65%')
  })
  it('is N/A for a non-computable value, not "0%"', () => {
    // the bug this guards against: `null * 100` is 0 in JS, so without this
    // helper a file that does not parse would silently show "0%" bug
    // probability instead of admitting it was never computed
    expect(formatPercent(null)).toBe('N/A')
    expect(formatPercent(undefined)).toBe('N/A')
  })
  it('formats zero itself correctly (not confused with "not computable")', () => {
    expect(formatPercent(0)).toBe('0%')
  })
})

describe('formatScore', () => {
  it('formats a real score with an optional suffix', () => {
    expect(formatScore(87)).toBe('87')
    expect(formatScore(87, '/100')).toBe('87/100')
  })
  it('is N/A when the score was never computed', () => {
    expect(formatScore(null)).toBe('N/A')
    expect(formatScore(undefined)).toBe('N/A')
  })
  it('formats a real zero score as "0", not "N/A"', () => {
    expect(formatScore(0)).toBe('0')
  })
})
