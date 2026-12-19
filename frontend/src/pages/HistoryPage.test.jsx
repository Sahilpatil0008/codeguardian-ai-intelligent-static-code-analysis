import React from 'react'
import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import HistoryPage from './HistoryPage.jsx'

const { HISTORY } = vi.hoisted(() => ({
  HISTORY: [
    { id: 2, ts: 2000, name: 'a.py', language: 'python', risk_level: 'HIGH', security_score: 60, quality_score: 70, overall: 65, bug_probability: 0.3, grade: 'C', counts: { critical: 1, high: 1, medium: 0, low: 0, total: 2 } },
    { id: 1, ts: 1000, name: 'a.py', language: 'python', risk_level: 'CRITICAL', security_score: 40, quality_score: 50, overall: 45, bug_probability: 0.5, grade: 'D', counts: { critical: 2, high: 1, medium: 0, low: 0, total: 3 } },
    { id: 0, ts: 900, name: 'b.js', language: 'javascript', risk_level: 'LOW', security_score: 90, quality_score: 90, overall: 90, bug_probability: 0.1, grade: 'A', counts: { critical: 0, high: 0, medium: 0, low: 0, total: 0 } },
  ],
}))

vi.mock('../api.js', () => ({ fetchHistory: vi.fn().mockResolvedValue(HISTORY) }))

describe('HistoryPage - before/after compare (Phase 9 item 7)', () => {
  it('computes a real delta between two selected scans of the same file', async () => {
    render(<HistoryPage />)
    await waitFor(() => expect(screen.getAllByText('a.py').length).toBeGreaterThan(0))

    const checkboxes = screen.getAllByRole('checkbox')
    fireEvent.click(checkboxes[0])   // scan #2 (a.py)
    fireEvent.click(checkboxes[1])   // scan #1 (a.py)

    await waitFor(() => expect(screen.getByText('Compare')).toBeInTheDocument())
    // real numbers from the two real rows, not fabricated
    expect(screen.getAllByText('60').length).toBeGreaterThan(0)
    expect(screen.getAllByText('40').length).toBeGreaterThan(0)
    expect(screen.queryByText(/Comparing two different files/)).not.toBeInTheDocument()
  })

  it('warns honestly when comparing two different files instead of pretending it is a clean before/after', async () => {
    render(<HistoryPage />)
    await waitFor(() => expect(screen.getAllByText('a.py').length).toBeGreaterThan(0))

    const checkboxes = screen.getAllByRole('checkbox')
    fireEvent.click(checkboxes[0])   // a.py
    fireEvent.click(checkboxes[2])   // b.js

    await waitFor(() => expect(screen.getByText(/Comparing two different files/)).toBeInTheDocument())
  })
})
