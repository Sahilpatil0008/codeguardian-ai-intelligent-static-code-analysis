import React from 'react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { MemoryRouter, Routes, Route } from 'react-router-dom'
import RepositoryDetail from './RepositoryDetail.jsx'
import { ShellProvider } from '../shell/ShellContext.jsx'

const fetchRepository = vi.fn()
const fetchRepoFile = vi.fn()

vi.mock('../api.js', async () => {
  const actual = await vi.importActual('../api.js')
  return {
    ...actual,
    fetchRepository: (...a) => fetchRepository(...a),
    fetchRepoFile: (...a) => fetchRepoFile(...a),
  }
})

beforeEach(() => {
  fetchRepository.mockReset()
  fetchRepoFile.mockReset()
})

/**
 * Regression: `repo.stored_id` was never populated for a saved scan (only
 * live, just-finished scans carried it on the in-memory object) - so
 * RepoExplorer's `if (shouldFetch && repo.stored_id)` guard silently
 * skipped every file-content fetch on /repository/:id, and a saved scan's
 * file viewer never showed any source. This renders a stored scan and
 * confirms a file click reaches fetchRepoFile with the ROUTE's id.
 */
describe('RepositoryDetail - saved scan file viewing', () => {
  it('fetches file content using the route id as stored_id', async () => {
    fetchRepository.mockResolvedValue({
      id: 42, ts: 0, repo: 'o/r', url: 'https://github.com/o/r', commit_sha: 'abc',
      scan: {
        name: 'r', owner: 'o', risk_level: 'LOW', avg_quality_score: 90, languages: {},
        files: [{ file: 'app.py', language: 'python', risk_level: 'LOW', security_score: 100, quality: 90,
                 bug_probability: 0.1, grade: 'A', counts: { total: 0, critical: 0, high: 0, medium: 0, low: 0 },
                 findings: [], hotspots: [] }],
        tree: { children: [{ name: 'app.py', path: 'app.py', file: true }] },
        file_classification: { 'app.py': 'source' },
        file_status: { 'app.py': { status: 'ANALYZED', reason: 'source', content_available: true } },
        files_discovered: 1,
      },
      files: { 'app.py': 'x = 1\n' },
    })
    fetchRepoFile.mockResolvedValue('x = 1\n')

    render(
      <MemoryRouter initialEntries={['/repository/42']}>
        <ShellProvider>
          <Routes><Route path="/repository/:id" element={<RepositoryDetail />} /></Routes>
        </ShellProvider>
      </MemoryRouter>
    )

    await waitFor(() => expect(fetchRepository).toHaveBeenCalledWith('42'))
    await screen.findAllByText('app.py')
    fireEvent.click(screen.getAllByText('app.py')[0])

    await waitFor(() => expect(fetchRepoFile).toHaveBeenCalledWith(42, 'app.py'))
  })
})
