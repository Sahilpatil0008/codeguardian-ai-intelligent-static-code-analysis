import React from 'react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { AppStateProvider } from '../state/AppStateContext.jsx'
import Repository from './Repository.jsx'

const scanRepositoryStream = vi.fn().mockResolvedValue({
  name: 'repo', owner: 'o', files: [], files_scanned: 0, files_discovered: 0,
  risk_level: 'LOW', counts_detail: {},
})

vi.mock('../api.js', async () => {
  const actual = await vi.importActual('../api.js')
  return {
    ...actual,
    fetchSamples: vi.fn().mockResolvedValue([]),
    scanRepositoryStream: (...args) => scanRepositoryStream(...args),
  }
})

beforeEach(() => {
  scanRepositoryStream.mockClear()
  global.fetch = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ model_loaded: true }) })
})

/**
 * Regression test for the bug where `onClick={runRepoScan}` passed the React
 * click SyntheticEvent straight through as the resume token, which the
 * backend then tried to serialize, producing "Converting circular structure
 * to JSON". The 4th argument scanRepositoryStream receives on a plain button
 * click must be `undefined`, never an event object.
 */
describe('Repository page - Scan Repository button', () => {
  it('never sends a click event as the resume token', async () => {
    render(
      <MemoryRouter>
        <AppStateProvider>
          <Repository />
        </AppStateProvider>
      </MemoryRouter>
    )

    fireEvent.change(screen.getByPlaceholderText('https://github.com/owner/repo'), {
      target: { value: 'https://github.com/owner/repo' },
    })
    fireEvent.click(screen.getByRole('button', { name: /scan repository/i }))

    await waitFor(() => expect(scanRepositoryStream).toHaveBeenCalledTimes(1))

    const [url, maxFiles, , resumeAfter, options] = scanRepositoryStream.mock.calls[0]
    expect(url).toBe('https://github.com/owner/repo')
    expect(typeof maxFiles).toBe('number')
    expect(resumeAfter).toBeUndefined()
    expect(options).toEqual({ includeTests: true, maxFileSizeKb: null })
  })
})
