import React from 'react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import Reports from './Reports.jsx'

const { downloadBlobMock } = vi.hoisted(() => ({ downloadBlobMock: vi.fn() }))
vi.mock('../lib/download.js', () => ({ downloadBlob: downloadBlobMock }))

let mockState
vi.mock('../state/AppStateContext.jsx', () => ({ useAppState: () => mockState }))

const REPORT = {
  summary: { security_score: 60, risk_level: 'HIGH', counts: { total: 1 } },
  quality: { score: 80 },
  risk: { overall_score: 70 },
  findings: [{ rule_id: 'CG-S101', title: 'eval()', line: 12, severity: 'critical', cwe: 'CWE-95' }],
}

beforeEach(() => { downloadBlobMock.mockReset() })

describe('Reports', () => {
  it('shows an empty state with nothing analyzed', () => {
    mockState = { report: null, repoReport: null, filename: '' }
    render(<Reports />)
    expect(screen.getByText(/Nothing to export yet/)).toBeInTheDocument()
  })

  it('downloads the real report as JSON, not a reshaped/fabricated copy', () => {
    mockState = { report: REPORT, repoReport: null, filename: 'a.py' }
    render(<Reports />)
    fireEvent.click(screen.getByText('⬇ Download JSON'))
    expect(downloadBlobMock).toHaveBeenCalledWith('a.py.json', JSON.stringify(REPORT, null, 2))
  })

  it('downloads a real HTML report containing the actual finding', () => {
    mockState = { report: REPORT, repoReport: null, filename: 'a.py' }
    render(<Reports />)
    fireEvent.click(screen.getByText('⬇ Download HTML report'))
    expect(downloadBlobMock).toHaveBeenCalled()
    const [name, html, type] = downloadBlobMock.mock.calls[0]
    expect(name).toBe('a.py-report.html')
    expect(type).toBe('text/html')
    expect(html).toContain('CG-S101')
    expect(html).toContain('eval()')
  })

  it('shows the real score preview matching the loaded report', () => {
    mockState = { report: REPORT, repoReport: null, filename: 'a.py' }
    render(<Reports />)
    expect(screen.getByText('60')).toBeInTheDocument()
    expect(screen.getByText('80')).toBeInTheDocument()
    expect(screen.getByText('70')).toBeInTheDocument()
  })
})
