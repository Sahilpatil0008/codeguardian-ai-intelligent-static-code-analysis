import React from 'react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'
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

  it('shows a colored severity dot next to the finding, consistent with the Issues page (Phase 13)', async () => {
    fetchRepoFile.mockResolvedValue('import pickle\npickle.loads(x)\n')
    renderExplorer({ repo: baseRepo() })
    fireEvent.click(screen.getAllByText('bad.py')[0])
    await waitFor(() => expect(screen.getByText('Dangerous call')).toBeInTheDocument())
    expect(screen.getByLabelText('High')).toBeInTheDocument()
  })
})

describe('RepoExplorer - virtualized file tree (large repos)', () => {
  function hugeRepo(fileCount = 3000) {
    const children = Array.from({ length: fileCount }, (_, i) => ({
      name: `file_${i}.py`, path: `src/file_${i}.py`, file: true,
    }))
    return baseRepo({
      files_discovered: fileCount,
      tree: { children: [{ name: 'src', children }] },
      files: [],
      file_classification: Object.fromEntries(children.map((c) => [c.path, 'source'])),
      file_status: Object.fromEntries(children.map((c) => [c.path, { status: 'AVAILABLE', reason: 'source', content_available: true }])),
    })
  }

  it('renders only a small bounded number of tree rows for 3,000 files, not all of them', () => {
    const { container } = renderExplorer({ repo: hugeRepo(3000) })
    // "src" directory auto-expanded at depth 0, so files are visible rows
    const rows = container.querySelectorAll('.rt-file, .rt-dir')
    expect(rows.length).toBeGreaterThan(0)
    expect(rows.length).toBeLessThan(80)   // viewport (430px / 24px row) + buffer, nowhere near 3000
  })

  it('scrolling the tree reveals different files further down the list', () => {
    const { container } = renderExplorer({ repo: hugeRepo(3000) })
    const scrollEl = container.querySelector('.rt-scroll')
    expect(screen.queryByText('file_2500.py')).not.toBeInTheDocument()

    fireEvent.scroll(scrollEl, { target: { scrollTop: 2500 * 24 } })
    expect(screen.getByText('file_2500.py')).toBeInTheDocument()
    expect(screen.queryByText('file_0.py')).not.toBeInTheDocument()
  })

  it('a file deep in a virtualized tree still opens correctly once scrolled into view', async () => {
    fetchRepoFile.mockResolvedValue('x = 1\n')
    const { container } = renderExplorer({ repo: hugeRepo(3000) })
    const scrollEl = container.querySelector('.rt-scroll')
    fireEvent.scroll(scrollEl, { target: { scrollTop: 1000 * 24 } })

    fireEvent.click(screen.getByText('file_1000.py'))
    await waitFor(() => expect(fetchRepoFile).toHaveBeenCalledWith(7, 'src/file_1000.py'))
  })

  it('does not auto-expand every directory in a large tree by default (only depth 0)', () => {
    const children = Array.from({ length: 50 }, (_, i) => ({ name: `f${i}.py`, path: `a/b/f${i}.py`, file: true }))
    // 3 nested directory levels with enough total nodes to exceed AUTO_EXPAND_NODE_LIMIT
    const manyDirs = Array.from({ length: 20 }, (_, d) => ({
      name: `pkg${d}`, children: Array.from({ length: 30 }, (_, i) => ({ name: `m${i}.py`, path: `pkg${d}/m${i}.py`, file: true })),
    }))
    const repo = baseRepo({ tree: { children: [{ name: 'a', children: [{ name: 'b', children }] }, ...manyDirs] } })
    render(<ShellProvider><RepoExplorer repo={repo} /></ShellProvider>)
    // depth-0 dirs ("a", "pkg0"..) show; depth>0 dirs ("b") do not auto-expand
    expect(screen.getByText('a')).toBeInTheDocument()
    expect(screen.queryByText('f0.py')).not.toBeInTheDocument()
  })
})

describe('RepoExplorer - explicit Re-analyze (Phase 12)', () => {
  it('shows "Re-analyze this file" (not "Analyze this file") for an already-ANALYZED file, and it actually updates findings/score', async () => {
    fetchRepoFile.mockResolvedValue('import os\nos.system(x)\n')
    analyzeCode.mockResolvedValue({
      language: 'python',
      summary: { risk_level: 'LOW', security_score: 100, bug_probability: 0.1, grade: 'A', counts: { total: 0, critical: 0, high: 0, medium: 0, low: 0 } },
      quality: { score: 95 }, findings: [], hotspots: [],
    })
    renderExplorer({ repo: baseRepo() })

    fireEvent.click(screen.getAllByText('bad.py')[0])
    await waitFor(() => expect(fetchRepoFile).toHaveBeenCalledWith(7, 'bad.py'))

    const btn = await screen.findByRole('button', { name: /re-analyze this file/i })
    expect(screen.queryByRole('button', { name: /^▶ analyze this file$/i })).not.toBeInTheDocument()

    fireEvent.click(btn)
    await waitFor(() => expect(analyzeCode).toHaveBeenCalledWith('import os\nos.system(x)\n', 'bad.py'))
    expect(await screen.findByText('✓ clean')).toBeInTheDocument()
  })

  it('a failed automatic post-fix re-analysis shows a real error (never silently swallowed) and marks the file pending', async () => {
    fetchRepoFile.mockResolvedValue('import pickle\npickle.loads(x)\n')
    generateFix.mockResolvedValue({
      status: 'VERIFIED', fixed_code: 'import json\njson.loads(x)\n',
      before: { security: 60, quality: 70, bug_probability: 0.4, findings: 1 },
      after: { security: 100, quality: 95, bug_probability: 0.1, findings: 0 },
      reasons: ['Replaced pickle.loads with json.loads'], changed_lines: 2,
      verification: { syntax_valid: true, original_finding_resolved: true, new_critical_findings: 0, new_high_findings: 0 },
    })
    analyzeCode.mockRejectedValue(new Error('network blip'))
    const onPendingChange = vi.fn()
    renderExplorer({ repo: baseRepo(), onPendingChange })

    fireEvent.click(screen.getAllByText('bad.py')[0])
    await waitFor(() => expect(fetchRepoFile).toHaveBeenCalled())
    fireEvent.click(screen.getByText('Dangerous call'))
    fireEvent.click(await screen.findByRole('button', { name: /generate fix/i }))
    await waitFor(() => expect(generateFix).toHaveBeenCalled())
    fireEvent.click(await screen.findByRole('button', { name: /accept.*re-analyze/i }))

    expect(await screen.findByText(/network blip/i)).toBeInTheDocument()
    expect(screen.getByText(/re-analysis failed, findings\/scores below are still from before the fix/i)).toBeInTheDocument()
    // marked pending (with the NEW fixed content) and never cleared, since the analyze call failed
    expect(onPendingChange).toHaveBeenCalledWith('bad.py', 'import json\njson.loads(x)\n')
    expect(onPendingChange).not.toHaveBeenCalledWith('bad.py', null)

    // the explicit Re-analyze button is still there to force a retry
    expect(screen.getByRole('button', { name: /re-analyze this file/i })).toBeInTheDocument()
  })
})

describe('RepoExplorer - Explain works without fetched file content (Phase 13)', () => {
  it('shows the Explain button and real explanation text for a file whose content was never fetched (beyond the storage cap)', async () => {
    const repo = baseRepo({
      file_status: {
        'app.py': { status: 'AVAILABLE', reason: 'source', content_available: true },
        'bad.py': { status: 'ANALYZED', reason: 'source', content_available: false },
      },
    })
    renderExplorer({ repo })

    fireEvent.click(screen.getAllByText('bad.py')[0])
    await waitFor(() => expect(screen.getByText('Dangerous call')).toBeInTheDocument())
    expect(fetchRepoFile).not.toHaveBeenCalled()   // content genuinely never fetched

    fireEvent.click(screen.getByText('Dangerous call'))
    const explainBtn = await screen.findByRole('button', { name: /explain/i })
    expect(explainBtn).toBeInTheDocument()
    // Generate Fix needs source - correctly absent, with an honest note instead
    expect(screen.queryByRole('button', { name: /generate fix/i })).not.toBeInTheDocument()
    expect(screen.getByText(/source not loaded for this file/i)).toBeInTheDocument()

    fireEvent.click(explainBtn)
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText(/dangerous call/i)).toBeInTheDocument()
  })
})
