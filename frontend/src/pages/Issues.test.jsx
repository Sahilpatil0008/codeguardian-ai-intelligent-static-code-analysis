import React from 'react'
import { describe, it, expect, vi, beforeAll } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import Issues from './Issues.jsx'

beforeAll(() => {
  window.matchMedia = window.matchMedia || ((query) => ({
    matches: false, media: query, addEventListener: () => {}, removeEventListener: () => {},
  }))
})

function bigFindings(n) {
  // Uniform severity: the Issues page defaults to sortBy='severity', which
  // would otherwise reorder rows (stable within a severity, but regrouped
  // across severities) and make "row N" and "scroll position N" diverge -
  // keeping one severity makes index order == render order, which is what
  // these tests need to assert about scroll position deterministically.
  return Array.from({ length: n }, (_, i) => ({
    id: `f${i}`, rule_id: `CG-S${i % 20}`, line: i + 1, end_line: i + 1,
    title: `Finding number ${i}`, severity: 'medium', cwe: 'CWE-95',
    confidence: 0.8, type: 'security', snippet: `line ${i}`, explanation: 'why it matters',
  }))
}

let mockState
vi.mock('../state/AppStateContext.jsx', () => ({
  useAppState: () => mockState,
}))

function setup(findingCount) {
  mockState = {
    report: { findings: bigFindings(findingCount) },
    code: 'x = 1\n', filename: 'big.py', language: 'python', isStale: false,
    runAnalysisWith: vi.fn(), setCode: vi.fn(), setActiveSample: vi.fn(),
    recordFixAttempt: vi.fn(), fixAttempts: [],
  }
  return render(<MemoryRouter><Issues /></MemoryRouter>)
}

describe('Issues page - virtualized list for large finding counts', () => {
  it('renders only a small bounded number of issue rows for 1,888 findings, not all of them', () => {
    const { container } = setup(1888)
    const rows = container.querySelectorAll('[role], button')
    // viewport (640px / 56px row) + buffer is well under 1888 - this is the
    // literal acceptance case from the phase instructions.
    const issueRowButtons = Array.from(container.querySelectorAll('button')).filter((b) => b.textContent.includes('Finding number'))
    expect(issueRowButtons.length).toBeGreaterThan(0)
    expect(issueRowButtons.length).toBeLessThan(60)
  })

  it('shows the real total count even though only a window is mounted', () => {
    setup(1888)
    expect(screen.getByText(/1888 issue\(s\) total/i)).toBeInTheDocument()
  })

  it('scrolling reveals findings further down the list', () => {
    const { container } = setup(1888)
    expect(screen.queryByText('Finding number 1500')).not.toBeInTheDocument()
    const scrollEl = container.querySelector('.issues-virtual-list')
    fireEvent.scroll(scrollEl, { target: { scrollTop: 1500 * 56 } })
    expect(screen.getByText('Finding number 1500')).toBeInTheDocument()
  })

  it('j/k keyboard navigation still reaches findings outside the initially rendered window', () => {
    setup(300)
    const scrollEl = document.querySelector('.issues-virtual-list')
    fireEvent.keyDown(window, { key: 'j' })
    // move far enough that the active row would be outside a ~12-row initial window
    for (let i = 0; i < 100; i++) fireEvent.keyDown(window, { key: 'j' })
    // the container should have auto-scrolled to keep the active row mounted
    expect(scrollEl.scrollTop).toBeGreaterThan(0)
  })
})
