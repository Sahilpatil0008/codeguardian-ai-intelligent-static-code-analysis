import React from 'react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import CodeHealthMap from './CodeHealthMap.jsx'

const { fetchRepositoryMock, fetchRepoFileMock, analyzeCodeMock } = vi.hoisted(() => ({
  fetchRepositoryMock: vi.fn(), fetchRepoFileMock: vi.fn(), analyzeCodeMock: vi.fn(),
}))

vi.mock('../api.js', async () => {
  const actual = await vi.importActual('../api.js')
  return { ...actual, fetchRepository: fetchRepositoryMock, fetchRepoFile: fetchRepoFileMock, analyzeCode: analyzeCodeMock }
})

let mockState
vi.mock('../state/AppStateContext.jsx', () => ({ useAppState: () => mockState }))

const REPO = {
  repository: 'octo/demo', stored_id: 5,
  files: [
    { file: 'a.py', language: 'python', counts: { total: 2 }, risk_level: 'HIGH', security_score: 60, bug_probability: 0.4 },
    { file: 'b.py', language: 'python', counts: { total: 0 }, risk_level: 'LOW', security_score: 95, bug_probability: 0.1 },
  ],
}

function renderPage() {
  mockState = { repoReport: REPO, report: null, filename: '', jump: vi.fn() }
  return render(
    <MemoryRouter initialEntries={['/code-map']}>
      <Routes><Route path="/code-map/:id?" element={<CodeHealthMap />} /></Routes>
    </MemoryRouter>
  )
}

beforeEach(() => {
  fetchRepositoryMock.mockReset()
  fetchRepoFileMock.mockReset().mockResolvedValue('def f():\n    pass\n')
  analyzeCodeMock.mockReset().mockResolvedValue({ hotspots: [{ name: 'f()', line: 1, probability: 0.2, lines: 2 }] })
})

describe('CodeHealthMap', () => {
  it('shows an empty state with nothing analyzed', async () => {
    mockState = { repoReport: null, report: null, filename: '', jump: vi.fn() }
    render(<MemoryRouter><CodeHealthMap /></MemoryRouter>)
    await waitFor(() => expect(screen.getByText(/Nothing to map yet/)).toBeInTheDocument())
  })

  it('starts at the repo level with one real block per file', async () => {
    renderPage()
    await waitFor(() => expect(screen.getByLabelText('Code City: one block per file')).toBeInTheDocument())
  })

  it('drills into a file by re-analyzing its real stored content, then shows function-level blocks', async () => {
    renderPage()
    await waitFor(() => expect(screen.getByLabelText('Code City: one block per file')).toBeInTheDocument())

    const blocks = document.querySelectorAll('g[style*="cursor: pointer"]')
    fireEvent.click(blocks[0])

    await waitFor(() => expect(fetchRepoFileMock).toHaveBeenCalledWith(5, 'a.py'))
    await waitFor(() => expect(analyzeCodeMock).toHaveBeenCalledWith('def f():\n    pass\n', 'a.py'))
    await waitFor(() => expect(screen.getByLabelText('Code City: one block per function')).toBeInTheDocument())
    expect(screen.getByText(/a\.py/)).toBeInTheDocument()
  })

  it('shows a real error, not a silent failure, when the file re-analysis fails', async () => {
    fetchRepoFileMock.mockRejectedValue(new Error('file not found'))
    renderPage()
    await waitFor(() => expect(screen.getByLabelText('Code City: one block per file')).toBeInTheDocument())
    const blocks = document.querySelectorAll('g[style*="cursor: pointer"]')
    fireEvent.click(blocks[0])
    await waitFor(() => expect(screen.getByText(/file not found/)).toBeInTheDocument())
  })
})
