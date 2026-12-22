import React from 'react'
import { describe, it, expect, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import Findings from './Findings.jsx'

function finding(overrides) {
  return {
    rule_id: 'CG-S101', line: 12, title: 'Use of dangerous function eval()',
    severity: 'critical', type: 'security', cwe: 'CWE-95', confidence: 0.9,
    explanation: 'Explanation text', fix_summary: 'Fix summary', fix_code: '# fix',
    ...overrides,
  }
}

describe('Findings - severity dot (Phase 13)', () => {
  it('shows a colored severity dot next to every finding row, consistent with the Issues page', () => {
    render(
      <Findings
        findings={[finding({ severity: 'critical' }), finding({ rule_id: 'CG-Q302', line: 20, severity: 'low' })]}
        onJump={vi.fn()} onExplain={vi.fn()} code="x = 1" filename="a.py"
        onApplyFix={vi.fn()} stale={false} onAttempt={vi.fn()} onRevertFix={vi.fn()}
      />
    )
    expect(screen.getByLabelText('Critical')).toBeInTheDocument()
    expect(screen.getByLabelText('Low')).toBeInTheDocument()
  })
})
