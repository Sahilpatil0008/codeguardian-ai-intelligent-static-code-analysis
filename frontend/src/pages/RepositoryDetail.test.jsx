import React from 'react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { MemoryRouter, Routes, Route } from 'react-router-dom'
import RepositoryDetail from './RepositoryDetail.jsx'
import { ShellProvider } from '../shell/ShellContext.jsx'

const fetchRepository = vi.fn()
const fetchRepoFile = vi.fn()
const generateFix = vi.fn()
const analyzeCode = vi.fn()

vi.mock('../api.js', async () => {
  const actual = await vi.importActual('../api.js')
  return {
    ...actual,
    fetchRepository: (...a) => fetchRepository(...a),
    fetchRepoFile: (...a) => fetchRepoFile(...a),
    generateFix: (...a) => generateFix(...a),
    analyzeCode: (...a) => analyzeCode(...a),
  }
})

beforeEach(() => {
  fetchRepository.mockReset()
  fetchRepoFile.mockReset()
  generateFix.mockReset()
  analyzeCode.mockReset()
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

/**
 * Phase 11: the repository dashboard (risk badge, security rating card)
 * must recompute from the real per-file analysis state the instant a fix is
 * applied in the viewer - not stay frozen at the numbers from the original
 * scan until the user does a full manual rescan.
 */
describe('RepositoryDetail - dashboard recomputes after an in-viewer fix', () => {
  it('updates the risk badge and security rating card after Apply, without calling fetchRepository again', async () => {
    fetchRepository.mockResolvedValue({
      id: 42, ts: 0, repo: 'o/r', url: 'https://github.com/o/r', commit_sha: 'abc',
      scan: {
        name: 'r', owner: 'o', risk_level: 'HIGH', avg_quality_score: 70, languages: { python: 1 },
        files: [{
          file: 'bad.py', language: 'python', risk_level: 'HIGH', security_score: 60, quality: 70,
          bug_probability: 0.4, grade: 'C', counts: { total: 1, critical: 0, high: 1, medium: 0, low: 0 },
          findings: [{ rule_id: 'CG-S1', line: 2, severity: 'high', type: 'security', title: 'Dangerous call', cwe: 'CWE-78', confidence: 0.9 }],
          hotspots: [],
        }],
        findings: { critical: 0, high: 1, medium: 0, low: 0, total: 1 },
        tree: { children: [{ name: 'bad.py', path: 'bad.py', file: true }] },
        file_classification: { 'bad.py': 'source' },
        file_status: { 'bad.py': { status: 'ANALYZED', reason: 'source', content_available: true } },
        files_discovered: 1,
      },
      files: { 'bad.py': 'import pickle\npickle.loads(x)\n' },
    })
    fetchRepoFile.mockResolvedValue('import pickle\npickle.loads(x)\n')
    generateFix.mockResolvedValue({
      status: 'VERIFIED', fixed_code: 'import json\njson.loads(x)\n',
      before: { security: 60, quality: 70, bug_probability: 0.4, findings: 1 },
      after: { security: 100, quality: 95, bug_probability: 0.1, findings: 0 },
      reasons: ['Replaced pickle.loads with json.loads'], changed_lines: 2,
      verification: { syntax_valid: true, original_finding_resolved: true, new_critical_findings: 0, new_high_findings: 0 },
    })
    analyzeCode.mockResolvedValue({
      language: 'python',
      summary: { risk_level: 'LOW', security_score: 100, bug_probability: 0.1, grade: 'A', counts: { total: 0, critical: 0, high: 0, medium: 0, low: 0 } },
      quality: { score: 95 }, findings: [], hotspots: [],
    })

    const { container } = render(
      <MemoryRouter initialEntries={['/repository/42']}>
        <ShellProvider>
          <Routes><Route path="/repository/:id" element={<RepositoryDetail />} /></Routes>
        </ShellProvider>
      </MemoryRouter>
    )

    await waitFor(() => expect(fetchRepository).toHaveBeenCalledWith('42'))
    expect(await screen.findByText('HIGH RISK')).toBeInTheDocument()
    // securityCount === 1 -> singular label ("security finding", not "findings")
    expect(screen.getByText('security finding')).toBeInTheDocument()

    // "bad.py" also appears in the risky-files table and Code City - the
    // tree row (which opens the file viewer) is the only ".rt-file" node.
    await waitFor(() => expect(container.querySelector('.rt-file')).toBeTruthy())
    fireEvent.click(container.querySelector('.rt-file'))
    await waitFor(() => expect(fetchRepoFile).toHaveBeenCalledWith(42, 'bad.py'))

    fireEvent.click(screen.getByText('Dangerous call'))
    fireEvent.click(await screen.findByRole('button', { name: /generate fix/i }))
    await waitFor(() => expect(generateFix).toHaveBeenCalled())

    fireEvent.click(await screen.findByRole('button', { name: /accept.*re-analyze/i }))
    await waitFor(() => expect(analyzeCode).toHaveBeenCalledWith('import json\njson.loads(x)\n', 'bad.py'))

    // Dashboard recomputed client-side from the merged per-file state -
    // the risk badge drops to LOW and the security rating card's finding
    // count drops to 0, with no second fetchRepository call.
    await waitFor(() => expect(screen.getByText('LOW RISK')).toBeInTheDocument())
    expect(screen.getByText('security findings')).toBeInTheDocument()
    expect(fetchRepository).toHaveBeenCalledTimes(1)
  })
})

/**
 * Phase 12: when the automatic post-fix re-analysis genuinely fails (the
 * scenario a user reported as "nothing re-analyzes and there's no way to
 * force it"), both explicit controls must be able to recover the dashboard:
 * the per-file "Re-analyze this file" button and the repo-level "Re-analyze
 * repository" button - exercised here through the full page, not just the
 * isolated component, with no manual page refresh or full GitHub rescan.
 */
describe('RepositoryDetail - explicit Re-analyze recovers from a failed automatic refresh', () => {
  function mockScan() {
    fetchRepository.mockResolvedValue({
      id: 42, ts: 0, repo: 'o/r', url: 'https://github.com/o/r', commit_sha: 'abc',
      scan: {
        name: 'r', owner: 'o', risk_level: 'HIGH', avg_quality_score: 70, languages: { python: 1 },
        files: [{
          file: 'bad.py', language: 'python', risk_level: 'HIGH', security_score: 60, quality: 70,
          bug_probability: 0.4, grade: 'C', counts: { total: 1, critical: 0, high: 1, medium: 0, low: 0 },
          findings: [{ rule_id: 'CG-S1', line: 2, severity: 'high', type: 'security', title: 'Dangerous call', cwe: 'CWE-78', confidence: 0.9 }],
          hotspots: [],
        }],
        findings: { critical: 0, high: 1, medium: 0, low: 0, total: 1 },
        tree: { children: [{ name: 'bad.py', path: 'bad.py', file: true }] },
        file_classification: { 'bad.py': 'source' },
        file_status: { 'bad.py': { status: 'ANALYZED', reason: 'source', content_available: true } },
        files_discovered: 1,
      },
      files: { 'bad.py': 'import pickle\npickle.loads(x)\n' },
    })
    fetchRepoFile.mockResolvedValue('import pickle\npickle.loads(x)\n')
    generateFix.mockResolvedValue({
      status: 'VERIFIED', fixed_code: 'import json\njson.loads(x)\n',
      before: { security: 60, quality: 70, bug_probability: 0.4, findings: 1 },
      after: { security: 100, quality: 95, bug_probability: 0.1, findings: 0 },
      reasons: ['Replaced pickle.loads with json.loads'], changed_lines: 2,
      verification: { syntax_valid: true, original_finding_resolved: true, new_critical_findings: 0, new_high_findings: 0 },
    })
  }

  async function applyFixAndLetAutoReanalyzeFail() {
    const { container } = render(
      <MemoryRouter initialEntries={['/repository/42']}>
        <ShellProvider>
          <Routes><Route path="/repository/:id" element={<RepositoryDetail />} /></Routes>
        </ShellProvider>
      </MemoryRouter>
    )
    await waitFor(() => expect(fetchRepository).toHaveBeenCalledWith('42'))
    await waitFor(() => expect(container.querySelector('.rt-file')).toBeTruthy())
    fireEvent.click(container.querySelector('.rt-file'))
    await waitFor(() => expect(fetchRepoFile).toHaveBeenCalledWith(42, 'bad.py'))
    fireEvent.click(screen.getByText('Dangerous call'))
    fireEvent.click(await screen.findByRole('button', { name: /generate fix/i }))
    await waitFor(() => expect(generateFix).toHaveBeenCalled())
    fireEvent.click(await screen.findByRole('button', { name: /accept.*re-analyze/i }))
    await waitFor(() => expect(analyzeCode).toHaveBeenCalledWith('import json\njson.loads(x)\n', 'bad.py'))
    // The dashboard must still say so (critical finding, HIGH risk,
    // original quality 70) - the fix failed to reflect, exactly the
    // reported symptom, before any explicit recovery.
    expect(await screen.findByText(/isn't reflected in these totals yet/i)).toBeInTheDocument()
    expect(screen.getByText('HIGH RISK')).toBeInTheDocument()
  }

  const successReport = {
    language: 'python',
    summary: { risk_level: 'LOW', security_score: 100, bug_probability: 0.1, grade: 'A', counts: { total: 0, critical: 0, high: 0, medium: 0, low: 0 } },
    quality: { score: 95 }, findings: [], hotspots: [],
  }

  it('the per-file Re-analyze this file button recovers the dashboard', async () => {
    mockScan()
    analyzeCode.mockRejectedValueOnce(new Error('network blip')).mockResolvedValue(successReport)
    await applyFixAndLetAutoReanalyzeFail()

    fireEvent.click(screen.getByRole('button', { name: /re-analyze this file/i }))
    await waitFor(() => expect(screen.getByText('LOW RISK')).toBeInTheDocument())
    expect(screen.queryByText(/isn't reflected in these totals yet/i)).not.toBeInTheDocument()
  })

  it('the repo-level Re-analyze repository button recovers the dashboard', async () => {
    mockScan()
    analyzeCode.mockRejectedValueOnce(new Error('network blip')).mockResolvedValue(successReport)
    await applyFixAndLetAutoReanalyzeFail()

    fireEvent.click(screen.getByRole('button', { name: /re-analyze repository \(1\)/i }))
    await waitFor(() => expect(screen.getByText('LOW RISK')).toBeInTheDocument())
    expect(screen.queryByText(/isn't reflected in these totals yet/i)).not.toBeInTheDocument()
  })
})
