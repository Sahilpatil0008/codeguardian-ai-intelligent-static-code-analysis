import React from 'react'
import { describe, it, expect, vi } from 'vitest'
import { render, screen, waitFor, fireEvent } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import DiffReview from './DiffReview.jsx'

const { generateFixMock } = vi.hoisted(() => ({ generateFixMock: vi.fn() }))
vi.mock('../api.js', async () => {
  const actual = await vi.importActual('../api.js')
  return { ...actual, generateFix: generateFixMock }
})

let mockState
vi.mock('../state/AppStateContext.jsx', () => ({ useAppState: () => mockState }))

const FINDING = { rule_id: 'CG-S101', line: 12, title: 'Use of dangerous function eval()', severity: 'critical', cwe: 'CWE-95', explanation: 'eval() runs arbitrary code.' }

function setup(activeFinding) {
  mockState = {
    activeFinding, code: 'eval(x)\n', filename: 'a.py', isStale: false,
    setCode: vi.fn(), setActiveSample: vi.fn(), runAnalysisWith: vi.fn(), recordFixAttempt: vi.fn(),
  }
  return render(<MemoryRouter><DiffReview /></MemoryRouter>)
}

describe('DiffReview', () => {
  it('prompts to select a finding first when none is active', () => {
    setup(null)
    expect(screen.getByText(/No finding selected/)).toBeInTheDocument()
  })

  it('shows the real finding context and reuses the real FixPanel/generate-fix pipeline', async () => {
    generateFixMock.mockResolvedValue({
      status: 'VERIFIED', before: { security: 0, quality: 50, bug_probability: 0.5, findings: 1 },
      after: { security: 90, quality: 60, bug_probability: 0.1, findings: 0 },
      reasons: ['safe'], changed_lines: 1, patch_hunk: { originalText: 'eval(x)', replacementText: 'ast.literal_eval(x)', startLine: 1, endLine: 1 },
    })
    setup(FINDING)
    expect(screen.getByText('Use of dangerous function eval()')).toBeInTheDocument()
    expect(screen.getByText('CWE-95')).toBeInTheDocument()

    fireEvent.click(screen.getByText('⚡ Generate Fix'))
    await waitFor(() => expect(generateFixMock).toHaveBeenCalledWith('eval(x)\n', 'a.py', 'CG-S101', 12))
    await waitFor(() => expect(screen.getByText(/VERIFIED/)).toBeInTheDocument())
  })

  it('shows a stale warning when the editor has changed since this finding was found', () => {
    mockState = { activeFinding: FINDING, code: 'x', filename: 'a.py', isStale: true, setCode: vi.fn(), setActiveSample: vi.fn(), runAnalysisWith: vi.fn(), recordFixAttempt: vi.fn() }
    render(<MemoryRouter><DiffReview /></MemoryRouter>)
    expect(screen.getByText(/editor has changed since this finding was found/)).toBeInTheDocument()
  })
})
