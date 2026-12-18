import React from 'react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor, act } from '@testing-library/react'
import { RepositoryHeader } from './RepositoryHeader.jsx'

const retryFailedFiles = vi.fn()
const cancelRepositoryScan = vi.fn().mockResolvedValue({ success: true })

vi.mock('../../api.js', async () => {
  const actual = await vi.importActual('../../api.js')
  return {
    ...actual,
    retryFailedFiles: (...a) => retryFailedFiles(...a),
    cancelRepositoryScan: (...a) => cancelRepositoryScan(...a),
  }
})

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

describe('RepositoryHeader - Retry failed files', () => {
  beforeEach(() => {
    retryFailedFiles.mockReset()
    cancelRepositoryScan.mockClear()
  })

  it('does not show a Retry button when nothing errored', () => {
    render(<RepositoryHeader repo={repo({ stored_id: 7, counts_detail: { errored: 0 } })} />)
    expect(screen.queryByRole('button', { name: /retry failed/i })).toBeNull()
  })

  it('retries, shows progress, and reports the updated scan back to the parent', async () => {
    let onEvent
    retryFailedFiles.mockImplementation((repoId, cb) => {
      onEvent = cb
      return new Promise((resolve) => {
        setTimeout(() => resolve({ ...repo(), counts_detail: { errored: 0 }, files_scanned: 6 }), 10)
      })
    })
    const onRetried = vi.fn()
    render(<RepositoryHeader repo={repo({ stored_id: 7, counts_detail: { errored: 2 } })} onRetried={onRetried} />)

    fireEvent.click(screen.getByRole('button', { name: /retry failed \(2\)/i }))

    expect(retryFailedFiles).toHaveBeenCalledWith(7, expect.any(Function), expect.stringContaining('retry-7-'))
    act(() => { onEvent({ progress: 1, total: 2 }) })
    expect(await screen.findByText(/retrying 1\/2 file/i)).toBeInTheDocument()

    await waitFor(() => expect(onRetried).toHaveBeenCalledTimes(1))
    expect(onRetried.mock.calls[0][0].files_scanned).toBe(6)
  })

  it('cancel sends the same scan_id the retry call used', async () => {
    retryFailedFiles.mockImplementation(() => new Promise(() => {}))  // never resolves in this test
    render(<RepositoryHeader repo={repo({ stored_id: 9, counts_detail: { errored: 1 } })} />)

    fireEvent.click(screen.getByRole('button', { name: /retry failed \(1\)/i }))
    const usedScanId = retryFailedFiles.mock.calls[0][2]

    fireEvent.click(await screen.findByRole('button', { name: /cancel/i }))
    expect(cancelRepositoryScan).toHaveBeenCalledWith(usedScanId)
  })
})
