import React from 'react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import SecurityCenter from './SecurityCenter.jsx'

const { fetchHistoryMock } = vi.hoisted(() => ({ fetchHistoryMock: vi.fn() }))
vi.mock('../api.js', () => ({ fetchHistory: fetchHistoryMock }))

let mockState
vi.mock('../state/AppStateContext.jsx', () => ({ useAppState: () => mockState }))

const FINDINGS = [
  { rule_id: 'CG-S101', line: 12, title: 'eval', severity: 'critical', type: 'security', cwe: 'CWE-95' },
  { rule_id: 'CG-S104', line: 7, title: 'sql concat', severity: 'critical', type: 'security', cwe: 'CWE-89' },
  { rule_id: 'CG-Q302', line: 20, title: 'quality thing', severity: 'low', type: 'quality', cwe: '' },
]

beforeEach(() => { fetchHistoryMock.mockReset().mockResolvedValue([]) })

describe('SecurityCenter', () => {
  it('shows an empty state with nothing analyzed', async () => {
    mockState = { report: null, repoReport: null, filename: '' }
    render(<SecurityCenter />)
    await waitFor(() => expect(screen.getByText(/Nothing analyzed yet/)).toBeInTheDocument())
  })

  it('only counts type === security findings, never quality/bug ones', async () => {
    mockState = { report: { findings: FINDINGS, summary: { counts: { by_cwe: { 'CWE-95': 1, 'CWE-89': 1 } } } }, repoReport: null, filename: 'a.py' }
    render(<SecurityCenter />)
    await waitFor(() => expect(screen.getByText(/2 security finding/)).toBeInTheDocument())
    expect(screen.getByText('critical: 2')).toBeInTheDocument()
    expect(screen.getByText('CWE-95')).toBeInTheDocument()
    expect(screen.getByText('CWE-89')).toBeInTheDocument()
  })

  it('shows a real empty state for the CWE table when there are no security findings', async () => {
    mockState = { report: { findings: [], summary: { counts: {} } }, repoReport: null, filename: 'clean.py' }
    render(<SecurityCenter />)
    await waitFor(() => expect(screen.getByText(/No CWE-classified findings/)).toBeInTheDocument())
  })
})
