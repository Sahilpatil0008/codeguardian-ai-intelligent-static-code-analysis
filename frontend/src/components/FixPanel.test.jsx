import React from 'react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import FixPanel from './FixPanel.jsx'

const generateFix = vi.fn()

vi.mock('../api.js', async () => {
  const actual = await vi.importActual('../api.js')
  return { ...actual, generateFix: (...a) => generateFix(...a) }
})

const finding = { rule_id: 'CG-S102', line: 2, title: 'Insecure deserialization' }
const code = 'import pickle\nx = pickle.loads(data)\n'

function verifiedResult(overrides = {}) {
  return {
    status: 'VERIFIED',
    reasons: ['Original finding resolved (CG-S102).'],
    warnings: [],
    before: { security: 60, quality: 80, bug_probability: 0.3, findings: 1 },
    after: { security: 90, quality: 85, bug_probability: 0.1, findings: 0 },
    changed_lines: 1,
    fixed_code: 'import json\nx = json.loads(data)\n',
    description: 'Switch pickle to JSON deserialization',
    verification: { syntax_valid: true, original_finding_resolved: true, new_critical_findings: 0, new_high_findings: 0, new_findings: [] },
    patch_hunk: { file: 'a.py', startLine: 2, endLine: 2, originalText: 'x = pickle.loads(data)',
                 replacementText: 'x = json.loads(data)   # JSON is data, not executable code', findingId: 'CG-S102:2' },
    ...overrides,
  }
}

beforeEach(() => { generateFix.mockReset() })

describe('FixPanel - Accept / Reject / Regenerate / Revert', () => {
  it('shows the diff and an Accept button for a VERIFIED result, and never claims GitHub is touched', async () => {
    generateFix.mockResolvedValue(verifiedResult())
    render(<FixPanel finding={finding} code={code} filename="a.py" onApply={vi.fn()} />)

    fireEvent.click(screen.getByRole('button', { name: /generate fix/i }))
    await screen.findByText(/accept & re-analyze/i)

    expect(screen.getByText(/never written back to any real repository/i)).toBeInTheDocument()
    expect(screen.getByText(/x = json\.loads\(data\)/)).toBeInTheDocument()
  })

  it('Accept calls onApply with fixed_code and then shows Revert + download actions', async () => {
    generateFix.mockResolvedValue(verifiedResult())
    const onApply = vi.fn()
    const onRevert = vi.fn()
    render(<FixPanel finding={finding} code={code} filename="a.py" onApply={onApply} onRevert={onRevert} />)

    fireEvent.click(screen.getByRole('button', { name: /generate fix/i }))
    fireEvent.click(await screen.findByRole('button', { name: /accept & re-analyze/i }))

    expect(onApply).toHaveBeenCalledWith('import json\nx = json.loads(data)\n')
    expect(await screen.findByRole('button', { name: /revert/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /download fixed file/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /download patch/i })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /revert/i }))
    expect(onRevert).toHaveBeenCalledWith(code)
  })

  it('Reject clears the result and returns to idle without ever calling onApply', async () => {
    generateFix.mockResolvedValue(verifiedResult())
    const onApply = vi.fn()
    render(<FixPanel finding={finding} code={code} filename="a.py" onApply={onApply} />)

    fireEvent.click(screen.getByRole('button', { name: /generate fix/i }))
    fireEvent.click(await screen.findByRole('button', { name: /reject/i }))

    expect(onApply).not.toHaveBeenCalled()
    expect(await screen.findByRole('button', { name: /generate fix/i })).toBeInTheDocument()
  })

  it('Regenerate re-calls the backend', async () => {
    generateFix.mockResolvedValue(verifiedResult())
    render(<FixPanel finding={finding} code={code} filename="a.py" onApply={vi.fn()} />)

    fireEvent.click(screen.getByRole('button', { name: /generate fix/i }))
    await screen.findByRole('button', { name: /regenerate/i })
    fireEvent.click(screen.getByRole('button', { name: /regenerate/i }))

    await waitFor(() => expect(generateFix).toHaveBeenCalledTimes(2))
  })

  it('a REJECTED verification shows no Accept button and no fake success', async () => {
    generateFix.mockResolvedValue(verifiedResult({
      status: 'REJECTED',
      reasons: ['Patch introduced a syntax error at line(s) [2].'],
      verification: { syntax_valid: false, original_finding_resolved: false, new_critical_findings: 0, new_high_findings: 0, new_findings: [] },
    }))
    render(<FixPanel finding={finding} code={code} filename="a.py" onApply={vi.fn()} />)

    fireEvent.click(screen.getByRole('button', { name: /generate fix/i }))
    await screen.findByText(/fix rejected\/candidate/i)
    expect(screen.queryByRole('button', { name: /accept & re-analyze/i })).not.toBeInTheDocument()
  })
})
