import React from 'react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import FixCenter from './FixCenter.jsx'

const { fetchFixCoverageMock, generateFixMock } = vi.hoisted(() => ({
  fetchFixCoverageMock: vi.fn(),
  generateFixMock: vi.fn(),
}))

vi.mock('../api.js', () => ({
  fetchFixCoverage: fetchFixCoverageMock,
  generateFix: generateFixMock,
}))

let mockState
vi.mock('../state/AppStateContext.jsx', () => ({
  useAppState: () => mockState,
}))

const FINDINGS = [
  { rule_id: 'CG-S101', line: 12, title: 'Use of dangerous function eval()', severity: 'critical', type: 'security' },
  { rule_id: 'CG-Q302', line: 20, title: 'Manual-only rule', severity: 'low', type: 'quality' },
]

function setup(overrides = {}) {
  mockState = {
    report: { findings: FINDINGS }, code: 'code', filename: 'a.py', isStale: false,
    fixAttempts: [], recordFixAttempt: vi.fn(), runAnalysisWith: vi.fn(),
    repoReport: null, jump: vi.fn(),
    ...overrides,
  }
  return render(<MemoryRouter><FixCenter /></MemoryRouter>)
}

beforeEach(() => {
  fetchFixCoverageMock.mockReset().mockResolvedValue(['CG-S101'])
  generateFixMock.mockReset()
})

describe('FixCenter', () => {
  it('shows an empty state when nothing has been analyzed', async () => {
    mockState = { report: null, repoReport: null, code: '', filename: '', isStale: false, fixAttempts: [], recordFixAttempt: vi.fn(), runAnalysisWith: vi.fn(), jump: vi.fn() }
    render(<MemoryRouter><FixCenter /></MemoryRouter>)
    await waitFor(() => expect(screen.getByText(/Nothing analyzed yet/)).toBeInTheDocument())
  })

  it('labels a fixable, untried finding as Candidate and a manual-only one as No fix available', async () => {
    setup()
    await waitFor(() => expect(screen.getAllByText('Candidate').length).toBeGreaterThan(0))
    expect(screen.getAllByText('No fix available').length).toBeGreaterThan(0)
  })

  it('shows a colored severity dot next to every finding row (Phase 13)', async () => {
    setup()
    const table = await screen.findByRole('table')
    await waitFor(() => expect(within(table).getByLabelText('Critical')).toBeInTheDocument())
    expect(within(table).getByLabelText('Low')).toBeInTheDocument()
  })

  it('shows Generate Fix for a candidate and calls the real pipeline, not a stub', async () => {
    generateFixMock.mockResolvedValue({ status: 'VERIFIED', before: {}, after: {}, reasons: [], changed_lines: 1 })
    setup()
    await waitFor(() => expect(screen.getByRole('button', { name: /Generate Fix/ })).toBeInTheDocument())
    fireEvent.click(screen.getByRole('button', { name: /Generate Fix/ }))
    await waitFor(() => expect(generateFixMock).toHaveBeenCalledWith('code', 'a.py', 'CG-S101', 12))
    await waitFor(() => expect(mockState.recordFixAttempt).toHaveBeenCalled())
  })

  it('marks every row stale when the report is out of date, overriding other statuses', async () => {
    setup({ isStale: true, fixAttempts: [{ rule_id: 'CG-S101', line: 12, fixStatus: 'VERIFIED', applied: true }] })
    const table = await screen.findByRole('table')
    await waitFor(() => expect(within(table).getAllByText('Stale').length).toBe(2))
  })

  it('filters by status when a status badge is clicked', async () => {
    setup()
    const table = await screen.findByRole('table')
    await waitFor(() => expect(within(table).getAllByText('Candidate').length).toBeGreaterThan(0))
    expect(within(table).getByText('No fix available')).toBeInTheDocument()

    fireEvent.click(screen.getByText(/Candidate: \d/))
    await waitFor(() => {
      expect(within(table).queryByText('No fix available')).not.toBeInTheDocument()
    })
    expect(within(table).getByText('Candidate')).toBeInTheDocument()
  })
})
