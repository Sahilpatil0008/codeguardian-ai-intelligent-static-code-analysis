import React from 'react'
import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { CommandPalette } from './CommandPalette.jsx'

let mockState
vi.mock('../state/AppStateContext.jsx', () => ({ useAppState: () => mockState }))

function renderPalette(stateOverrides = {}, props = {}) {
  mockState = {
    samples: [], report: null, jump: vi.fn(), loadSample: vi.fn(),
    activeFinding: null, repoUrl: '', runRepoScan: vi.fn(),
    ...stateOverrides,
  }
  return render(
    <MemoryRouter>
      <CommandPalette open onClose={vi.fn()} {...props} />
    </MemoryRouter>
  )
}

describe('CommandPalette - only real, working actions (Phase 9 item 4)', () => {
  it('never offers "run a repo scan" or "review diff" when there is nothing to act on', () => {
    renderPalette()
    expect(screen.queryByText(/Scan repository:/)).not.toBeInTheDocument()
    expect(screen.queryByText(/Review diff:/)).not.toBeInTheDocument()
  })

  it('offers "open the assistant" only when a real handler was actually wired in', () => {
    const onOpenAssistant = vi.fn()
    const onClose = vi.fn()
    renderPalette({}, { onOpenAssistant, onClose })
    const item = screen.getByText('Open the Assistant')
    fireEvent.click(item)
    expect(onOpenAssistant).toHaveBeenCalled()
    expect(onClose).toHaveBeenCalled()
  })

  it('does not offer "open the assistant" when no handler is passed', () => {
    renderPalette()
    expect(screen.queryByText('Open the Assistant')).not.toBeInTheDocument()
  })

  it('offers "run a repo scan" only once a real repo URL is set, and actually triggers the real scan', () => {
    const runRepoScan = vi.fn()
    renderPalette({ repoUrl: 'https://github.com/octo/demo', runRepoScan })
    const item = screen.getByText(/Scan repository: https:\/\/github\.com\/octo\/demo/)
    fireEvent.click(item)
    expect(runRepoScan).toHaveBeenCalled()
  })

  it('offers "review diff" only once a finding is actually selected', () => {
    renderPalette({ activeFinding: { title: 'Use of dangerous function eval()' } })
    expect(screen.getByText(/Review diff: Use of dangerous function eval\(\)/)).toBeInTheDocument()
  })

  it('lists the new Phase 9 pages', () => {
    renderPalette()
    expect(screen.getByText('Security Command Center')).toBeInTheDocument()
    expect(screen.getByText('Fix Center')).toBeInTheDocument()
    expect(screen.getByText('Code Health Map')).toBeInTheDocument()
  })

  it('still lists real findings from the current analysis', () => {
    renderPalette({ report: { findings: [{ id: 'f1', title: 'SQL injection', line: 7 }] } })
    expect(screen.getByText(/SQL injection — line 7/)).toBeInTheDocument()
  })
})
