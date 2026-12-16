import React from 'react'
import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { RepositoryHeader } from './RepositoryHeader.jsx'

function repo(overrides) {
  return {
    name: 'micrograd', owner: 'karpathy', ref: 'main', url: 'https://github.com/karpathy/micrograd',
    risk_level: 'LOW', files_scanned: 5, files_discovered: 13, stars: 10, scanned_at: new Date().toISOString(),
    partial: true, partial_reason: 'time budget reached', queued_files: 3, resumable: true, resume_after: 'f2.py',
    ...overrides,
  }
}

describe('RepositoryHeader - Resume scan button', () => {
  it('calls onResume with the real resume token string, never a click event', () => {
    const onResume = vi.fn()
    render(<RepositoryHeader repo={repo()} onResume={onResume} />)

    fireEvent.click(screen.getByRole('button', { name: /Resume scan/i }))

    expect(onResume).toHaveBeenCalledTimes(1)
    expect(onResume).toHaveBeenCalledWith('f2.py')
  })

  it('does not render a Resume button when no onResume handler is provided (saved-scan view)', () => {
    render(<RepositoryHeader repo={repo()} />)
    expect(screen.queryByRole('button', { name: /Resume scan/i })).toBeNull()
  })

  it('does not render a Resume button when the scan is not resumable', () => {
    const onResume = vi.fn()
    render(<RepositoryHeader repo={repo({ resumable: false })} onResume={onResume} />)
    expect(screen.queryByRole('button', { name: /Resume scan/i })).toBeNull()
  })
})
