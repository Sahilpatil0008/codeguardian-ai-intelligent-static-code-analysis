import React from 'react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { RepoExplorer } from './RepoExplorer.jsx'
import { ShellProvider } from '../shell/ShellContext.jsx'

function renderExplorer(props) {
  return render(<ShellProvider><RepoExplorer {...props} /></ShellProvider>)
}

const fetchRepoFile = vi.fn()
const analyzeCode = vi.fn()
const generateFix = vi.fn()

vi.mock('../api.js', async () => {
  const actual = await vi.importActual('../api.js')
  return {
    ...actual,
    fetchRepoFile: (...a) => fetchRepoFile(...a),
    analyzeCode: (...a) => analyzeCode(...a),
    generateFix: (...a) => generateFix(...a),
  }
})

function baseRepo(overrides = {}) {
  return {
    stored_id: 7,
    files_discovered: 2,
    tree: { children: [
      { name: 'app.py', path: 'app.py', file: true },
      { name: 'bad.py', path: 'bad.py', file: true },
    ] },
    files: [
      { file: 'bad.py', language: 'python', risk_level: 'HIGH', security_score: 60, quality: 70,
        bug_probability: 0.4, grade: 'C', counts: { total: 1, critical: 0, high: 1, medium: 0, low: 0 },
        findings: [{ rule_id: 'CG-S1', line: 2, severity: 'high', title: 'Dangerous call', cwe: 'CWE-78', confidence: 0.9 }],
        hotspots: [] },
    ],
    file_classification: { 'app.py': 'source', 'bad.py': 'source' },
    file_status: {
      'app.py': { status: 'AVAILABLE', reason: 'source', content_available: true },
      'bad.py': { status: 'ANALYZED', reason: 'source', content_available: true },
    },
    ...overrides,
  }
}

beforeEach(() => {
  fetchRepoFile.mockReset()
  analyzeCode.mockReset()
  generateFix.mockReset()
})

describe('RepoExplorer - explicit per-file status', () => {
  it('shows AVAILABLE (not ANALYZED) for a file the scan skipped, and offers Analyze this file', async () => {
    fetchRepoFile.mockResolvedValue('x = 1\n')
    renderExplorer({ repo: baseRepo() })

    fireEvent.click(screen.getByText('app.py'))
    await waitFor(() => expect(fetchRepoFile).toHaveBeenCalledWith(7, 'app.py'))

    expect(await screen.findByText('AVAILABLE')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /analyze this file/i })).toBeInTheDocument()
  })

  it('runs a real analysis on demand and flips the status to ANALYZED', async () => {
    fetchRepoFile.mockResolvedValue('x = 1\n')
    analyzeCode.mockResolvedValue({
      language: 'python', summary: { risk_level: 'LOW', security_score: 100, bug_probability: 0.1, grade: 'A', counts: { total: 0, critical: 0, high: 0, medium: 0, low: 0 } },
      quality: { score: 95 }, findings: [], hotspots: [],
    })
    renderExplorer({ repo: baseRepo() })

    fireEvent.click(screen.getByText('app.py'))
    await waitFor(() => expect(fetchRepoFile).toHaveBeenCalled())

    fireEvent.click(await screen.findByRole('button', { name: /analyze this file/i }))
    await waitFor(() => expect(analyzeCode).toHaveBeenCalledWith('x = 1\n', 'app.py'))
    expect(await screen.findByText('✓ clean')).toBeInTheDocument()
  })

  it('a file whose analysis errored still shows its content (not analyzed != unavailable)', async () => {
    fetchRepoFile.mockResolvedValue('y = 2\n')
    const repo = baseRepo({
      file_status: {
        'app.py': { status: 'ERROR', reason: 'source', content_available: true },
        'bad.py': { status: 'ANALYZED', reason: 'source', content_available: true },
      },
    })
    renderExplorer({ repo })

    fireEvent.click(screen.getByText('app.py'))
    await waitFor(() => expect(fetchRepoFile).toHaveBeenCalledWith(7, 'app.py'))

    expect(await screen.findByText('ERROR')).toBeInTheDocument()
    expect(screen.getByText(/analysis failed for this file/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /retry analysis/i })).toBeInTheDocument()
  })
})

describe('RepoExplorer - Generate Fix is real, not a disabled placeholder', () => {
  it('replaces the Phase 2b disabled placeholder with a working per-finding Generate Fix button', async () => {
    fetchRepoFile.mockResolvedValue('import pickle\npickle.loads(x)\n')
    renderExplorer({ repo: baseRepo() })

    fireEvent.click(screen.getAllByText('bad.py')[0])
    await waitFor(() => expect(fetchRepoFile).toHaveBeenCalledWith(7, 'bad.py'))

    // no leftover disabled placeholder anywhere in the tree
    expect(screen.queryByText(/not yet built/i)).not.toBeInTheDocument()

    fireEvent.click(screen.getByText('Dangerous call'))
    const genBtn = await screen.findByRole('button', { name: /generate fix/i })
    expect(genBtn).toBeEnabled()
  })
})
