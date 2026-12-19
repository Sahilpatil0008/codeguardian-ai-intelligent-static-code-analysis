import { describe, it, expect } from 'vitest'
import { buildReportHtml } from './reportHtml.js'

const DATA = {
  title: 'a.py', subtitle: 'Single-file analysis', generatedAt: '2026-01-01',
  securityScore: 60, qualityScore: 80, overallScore: 70, riskLevel: 'HIGH',
  counts: { total: 2 },
  findings: [
    { file: 'a.py', severity: 'critical', rule_id: 'CG-S101', title: 'eval()', line: 12, cwe: 'CWE-95' },
    { file: 'a.py', severity: 'low', rule_id: 'CG-Q302', title: 'style', line: 3, cwe: '' },
  ],
}

describe('buildReportHtml', () => {
  it('embeds every real finding, not a placeholder', () => {
    const html = buildReportHtml(DATA)
    expect(html).toContain('CG-S101')
    expect(html).toContain('eval()')
    expect(html).toContain('CWE-95')
    expect(html).toContain('CG-Q302')
  })

  it('embeds the real scores', () => {
    const html = buildReportHtml(DATA)
    expect(html).toContain('>60<')
    expect(html).toContain('>80<')
    expect(html).toContain('>70<')
    expect(html).toContain('HIGH')
  })

  it('shows an honest empty state instead of a fabricated row when there are no findings', () => {
    const html = buildReportHtml({ ...DATA, findings: [], counts: { total: 0 } })
    expect(html).toContain('No findings.')
  })

  it('escapes finding text so untrusted content cannot break out of the HTML', () => {
    const html = buildReportHtml({
      ...DATA,
      findings: [{ file: 'a.py', severity: 'low', rule_id: 'X', title: '<script>alert(1)</script>', line: 1, cwe: '' }],
    })
    expect(html).not.toContain('<script>alert(1)</script>')
    expect(html).toContain('&lt;script&gt;')
  })
})
