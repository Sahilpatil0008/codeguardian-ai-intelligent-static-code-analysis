import React from 'react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor, act } from '@testing-library/react'
import { RepositoryHeader } from './RepositoryHeader.jsx'

const retryFailedFiles = vi.fn()
const cancelRepositoryScan = vi.fn().mockResolvedValue({ success: true })
const repositoryFixAll = vi.fn()
const fetchRepository = vi.fn()
const fetchRepoFile = vi.fn()
const analyzeCode = vi.fn()

vi.mock('../../api.js', async () => {
  const actual = await vi.importActual('../../api.js')
  return {
    ...actual,
    retryFailedFiles: (...a) => retryFailedFiles(...a),
    cancelRepositoryScan: (...a) => cancelRepositoryScan(...a),
    repositoryFixAll: (...a) => repositoryFixAll(...a),
    fetchRepository: (...a) => fetchRepository(...a),
    fetchRepoFile: (...a) => fetchRepoFile(...a),
    analyzeCode: (...a) => analyzeCode(...a),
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
    // Phase 13c: the retry stream's payload never carries stored_id either -
    // without re-attaching it, "Fix All"/"Re-analyze repository" would
    // vanish/disable after a retry too.
    expect(onRetried.mock.calls[0][0].stored_id).toBe(7)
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

describe('RepositoryHeader - repo-wide Auto-Fix All (Phase 10 item 4)', () => {
  beforeEach(() => {
    repositoryFixAll.mockReset()
    fetchRepository.mockReset()
  })

  it('does not render the Fix All button for a live (unsaved) scan', () => {
    render(<RepositoryHeader repo={repo()} />)   // no stored_id
    expect(screen.queryByRole('button', { name: /fix all \(repo-wide\)/i })).toBeNull()
  })

  it('shows per-file results and re-fetches the full scan when files changed', async () => {
    repositoryFixAll.mockResolvedValue({
      files_considered: 2, files_changed: 1, total_fixed: 1,
      total_findings_before: 3, total_findings_after: 2,
      per_file: [{ file: 'a.py', fixed: 1, skipped: 0, before_findings: 3, after_findings: 2 }],
      repository_totals: { findings: { total: 2 } },
      bundle_b64: 'AAAA', bundle_filename: 'codeguardian-fixes-repo-1.zip',
      disclaimer: 'Never written back to any real repository — only this stored scan\'s content changes.',
    })
    const reloadedScan = { ...repo(), findings: { total: 2 } }
    fetchRepository.mockResolvedValue({ id: 1, scan: reloadedScan })
    const onRetried = vi.fn()

    render(<RepositoryHeader repo={repo({ stored_id: 1 })} onRetried={onRetried} />)
    fireEvent.click(screen.getByRole('button', { name: /fix all \(repo-wide\)/i }))

    expect(await screen.findByText(/1 of 2 file\(s\) changed/i)).toBeInTheDocument()
    expect(screen.getByText('a.py')).toBeInTheDocument()
    expect(screen.getByText(/never written back to any real repository/i)).toBeInTheDocument()

    await waitFor(() => expect(fetchRepository).toHaveBeenCalledWith(1))
    // Phase 13c: stored_id must be re-attached from the reload wrapper's
    // own id - reloaded.scan never carries it, and every button gated on
    // repo.stored_id (Fix All itself included) would otherwise vanish
    // after this very reload.
    await waitFor(() => expect(onRetried).toHaveBeenCalledWith({ ...reloadedScan, stored_id: 1 }))
  })

  it('clears any pending in-viewer-fix files after a successful reload (Phase 13) - they would otherwise go stale', async () => {
    repositoryFixAll.mockResolvedValue({
      files_considered: 2, files_changed: 1, total_fixed: 1,
      total_findings_before: 3, total_findings_after: 2,
      per_file: [{ file: 'a.py', fixed: 1, skipped: 0, before_findings: 3, after_findings: 2 }],
      repository_totals: { findings: { total: 2 } },
      bundle_b64: 'AAAA', bundle_filename: 'codeguardian-fixes-repo-1.zip',
      disclaimer: 'Never written back to any real repository — only this stored scan\'s content changes.',
    })
    fetchRepository.mockResolvedValue({ id: 1, scan: repo() })
    const onReanalyzed = vi.fn()

    render(
      <RepositoryHeader
        repo={repo({ stored_id: 1 })}
        pendingFiles={{ 'b.py': 'content that predates fix all' }}
        onReanalyzed={onReanalyzed}
      />
    )
    fireEvent.click(screen.getByRole('button', { name: /fix all \(repo-wide\)/i }))

    await waitFor(() => expect(fetchRepository).toHaveBeenCalledWith(1))
    await waitFor(() => expect(onReanalyzed).toHaveBeenCalledWith(['b.py']))
  })

  it('shows "nothing to download" and does NOT re-fetch when no file changed', async () => {
    repositoryFixAll.mockResolvedValue({
      files_considered: 1, files_changed: 0, total_fixed: 0,
      total_findings_before: 1, total_findings_after: 1,
      per_file: [{ file: 'a.c', fixed: 0, skipped: 1, before_findings: 1, after_findings: 1 }],
      repository_totals: { findings: { total: 1 } },
      bundle_b64: null, bundle_filename: null,
      disclaimer: 'Never written back to any real repository — only this stored scan\'s content changes.',
    })
    render(<RepositoryHeader repo={repo({ stored_id: 5 })} />)
    fireEvent.click(screen.getByRole('button', { name: /fix all \(repo-wide\)/i }))

    expect(await screen.findByText(/nothing to download/i)).toBeInTheDocument()
    expect(fetchRepository).not.toHaveBeenCalled()
  })

  it('shows a normalized error, never a raw exception, on failure', async () => {
    repositoryFixAll.mockRejectedValue(new Error('server exploded'))
    render(<RepositoryHeader repo={repo({ stored_id: 2 })} />)
    fireEvent.click(screen.getByRole('button', { name: /fix all \(repo-wide\)/i }))
    expect(await screen.findByText(/server exploded/i)).toBeInTheDocument()
  })
})

describe('RepositoryHeader - Re-analyze repository (Phase 12)', () => {
  beforeEach(() => { analyzeCode.mockReset(); fetchRepoFile.mockReset() })

  function repoWithFiles(overrides = {}) {
    return repo({
      stored_id: 1,
      files: [
        { file: 'a.py', language: 'python', security_score: 60, quality: 70, bug_probability: 0.4,
          counts: { critical: 0, high: 1, medium: 0, low: 0, total: 1 }, findings: [{ rule_id: 'R1', type: 'security', severity: 'high', line: 1 }] },
      ],
      findings: { critical: 0, high: 1, medium: 0, low: 0, total: 1 }, avg_quality_score: 70,
      ...overrides,
    })
  }

  it('is disabled only when the repo has no stored_id at all (never saved)', () => {
    render(<RepositoryHeader repo={repoWithFiles({ stored_id: null })} />)
    const btn = screen.getByRole('button', { name: /^re-analyze repository$/i })
    expect(btn).toBeDisabled()
  })

  it('stays enabled with no count when nothing is pending (Phase 13c) - a real user reported it looking broken/disabled here', () => {
    render(<RepositoryHeader repo={repoWithFiles()} />)
    const btn = screen.getByRole('button', { name: /^re-analyze repository$/i })
    expect(btn).toBeEnabled()
  })

  it('with nothing pending, clicking it re-syncs from the latest STORED scan summary - never stale file content (Phase 13c regression)', async () => {
    // Real bug this guards against: an earlier version of this fallback
    // re-fetched each file's content via fetchRepoFile and re-analyzed it -
    // but repository_fix_all()/retry never persist patched content back to
    // files_json (only the summary/counts), so that re-fetch always
    // returned the file's OLD pre-fix text and silently REVERTED whatever
    // Fix All had just improved (confirmed live: security findings 4 -> 3
    // after Fix All, back to 4 after clicking this button). The safe
    // fallback must re-fetch the REPOSITORY'S summary, never a per-file
    // re-analysis, so it can never regress a result Fix All already fixed.
    const reloadedScan = { ...repoWithFiles(), findings: { total: 0 } }
    fetchRepository.mockResolvedValue({ id: 1, scan: reloadedScan })
    const onRetried = vi.fn()
    render(<RepositoryHeader repo={repoWithFiles()} onRetried={onRetried} />)

    fireEvent.click(screen.getByRole('button', { name: /^re-analyze repository$/i }))

    await waitFor(() => expect(fetchRepository).toHaveBeenCalledWith(1))
    await waitFor(() => expect(onRetried).toHaveBeenCalledWith({ ...reloadedScan, stored_id: 1 }))
    expect(fetchRepoFile).not.toHaveBeenCalled()
    expect(analyzeCode).not.toHaveBeenCalled()
  })

  it('is enabled and shows a count when files are pending, and does not show the stale banner otherwise', () => {
    render(<RepositoryHeader repo={repoWithFiles()} pendingFiles={{ 'a.py': 'new content' }} />)
    const btn = screen.getByRole('button', { name: /re-analyze repository \(1\)/i })
    expect(btn).toBeEnabled()
    expect(screen.getByText(/isn't reflected in these totals yet/i)).toBeInTheDocument()
  })

  it('re-analyzes every pending file, folds the results into the repo, and reports which succeeded', async () => {
    analyzeCode.mockResolvedValue({
      language: 'python',
      summary: { risk_level: 'LOW', security_score: 100, bug_probability: 0.1, grade: 'A', counts: { total: 0, critical: 0, high: 0, medium: 0, low: 0 } },
      quality: { score: 95 }, findings: [], hotspots: [],
    })
    const onRetried = vi.fn()
    const onReanalyzed = vi.fn()
    render(
      <RepositoryHeader
        repo={repoWithFiles()}
        pendingFiles={{ 'a.py': 'import json\n' }}
        onRetried={onRetried}
        onReanalyzed={onReanalyzed}
      />
    )

    fireEvent.click(screen.getByRole('button', { name: /re-analyze repository \(1\)/i }))

    await waitFor(() => expect(analyzeCode).toHaveBeenCalledWith('import json\n', 'a.py'))
    await waitFor(() => expect(onRetried).toHaveBeenCalledTimes(1))
    const updated = onRetried.mock.calls[0][0]
    expect(updated.findings).toEqual({ critical: 0, high: 0, medium: 0, low: 0, total: 0 })
    expect(updated.avg_quality_score).toBe(95)
    expect(onReanalyzed).toHaveBeenCalledWith(['a.py'])
  })

  it('a file that fails to re-analyze stays reported as still-pending, without blocking the others', async () => {
    analyzeCode.mockImplementation((code, path) => {
      if (path === 'bad.py') return Promise.reject(new Error('parse error'))
      return Promise.resolve({
        language: 'python',
        summary: { risk_level: 'LOW', security_score: 100, bug_probability: 0.1, grade: 'A', counts: { total: 0, critical: 0, high: 0, medium: 0, low: 0 } },
        quality: { score: 95 }, findings: [], hotspots: [],
      })
    })
    const onRetried = vi.fn()
    const onReanalyzed = vi.fn()
    render(
      <RepositoryHeader
        repo={repoWithFiles()}
        pendingFiles={{ 'a.py': 'import json\n', 'bad.py': 'def f(:\n' }}
        onRetried={onRetried}
        onReanalyzed={onReanalyzed}
      />
    )

    fireEvent.click(screen.getByRole('button', { name: /re-analyze repository \(2\)/i }))

    await waitFor(() => expect(onReanalyzed).toHaveBeenCalledWith(['a.py']))
    expect(onRetried).toHaveBeenCalledTimes(1)
    expect(await screen.findByText(/1 of 2 file\(s\) failed to re-analyze/i)).toBeInTheDocument()
  })
})
