import React from 'react'
import { describe, it, expect, vi, beforeAll } from 'vitest'
import { render, screen, fireEvent, within } from '@testing-library/react'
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
    where: `big.py:func_${i}()`,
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

  it('Phase 10 item 1 regression: every virtualized row shows its OWN distinct, correct location - not a shared/stale index (reported symptom: every row showed "unsafe_query_1886()" regardless of which row it was)', () => {
    const n = 1200
    const { container } = setup(n)
    const scrollEl = container.querySelector('.issues-virtual-list')

    // Sample rows at the top, middle, and deep into the scrolled range -
    // a bug that only corrupts the visible window (not the underlying
    // array) would still show distinct values near the top but collapse
    // once scrolled, so the deep samples are the ones that actually matter.
    const sampleIndices = [0, 1, 50, 300, 599, 900, n - 2, n - 1]
    for (const i of sampleIndices) {
      fireEvent.scroll(scrollEl, { target: { scrollTop: Math.max(0, (i - 2) * 56) } })
      const expectedWhere = `big.py:func_${i}()`
      // Scoped to the virtualized list itself - the detail pane separately
      // (and correctly) shows the SAME text for whichever issue is active,
      // which would otherwise look like a false "duplicate" match here.
      expect(within(scrollEl).getByText(expectedWhere)).toBeInTheDocument()
    }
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
