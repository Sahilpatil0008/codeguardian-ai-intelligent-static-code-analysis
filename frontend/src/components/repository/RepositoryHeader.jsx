import React, { useRef, useState } from 'react'
import { GitBranch, GitCommitHorizontal, Star, ExternalLink, Download, FileJson, FileCode2, RotateCcw, Database, RefreshCw, Wrench } from 'lucide-react'
import { Card, CardBody } from '../ui/Card.jsx'
import { Badge } from '../ui/Badge.jsx'
import { Button } from '../ui/Button.jsx'
import { Dialog } from '../ui/Dialog.jsx'
import { exportSarif, retryFailedFiles, repositoryFixAll, fetchRepository, cancelRepositoryScan, analyzeCode, normalizeError } from '../../api.js'
import { downloadBlob, downloadBase64 } from '../../lib/download.js'
import { flattenRepoFindings, mergeManyFilesIntoRepo } from '../../lib/repoAggregate.js'

const RISK_TONE = { CRITICAL: 'danger', HIGH: 'danger', MEDIUM: 'warning', LOW: 'success' }

/**
 * Repo identity + scan metadata: branch (`ref`), the exact commit SHA the
 * scan ran against (when GitHub's API returned one), and how much of this
 * scan was served from the per-file cache.
 */
export function RepositoryHeader({ repo, onResume, resuming, onRetried, pendingFiles = {}, onReanalyzed }) {
  const [exportOpen, setExportOpen] = useState(false)
  const [retrying, setRetrying] = useState(false)
  const [retryProgress, setRetryProgress] = useState(null)
  const [retryError, setRetryError] = useState(null)
  const retryScanId = useRef(null)

  const [fixingAll, setFixingAll] = useState(false)
  const [fixAllResult, setFixAllResult] = useState(null)
  const [fixAllError, setFixAllError] = useState(null)
  const [fixAllOpen, setFixAllOpen] = useState(false)

  const [reanalyzing, setReanalyzing] = useState(false)
  const [reanalyzeError, setReanalyzeError] = useState(null)
  const pendingPaths = Object.keys(pendingFiles)

  /**
   * Phase 12: re-runs real analysis (the same /api/analyze pipeline the
   * Analyze page and per-file "Re-analyze this file" button use) on every
   * file with a locally-applied fix that hasn't been folded into `repo`
   * yet - reusing content already fetched/patched in this session, never a
   * fresh clone/download from GitHub. One file failing to re-analyze
   * doesn't block the rest: it stays marked pending (and reported) while
   * every other file's result is still folded in and the dashboard still
   * updates for those.
   *
   * Phase 13c: a real user reported this button as "not working" after
   * Fix All - disabled, tooltip "No in-viewer fixes are pending re-
   * analysis". Made it stay enabled with nothing pending too - BUT the
   * first attempt at that (re-fetching every file's STORED content via
   * fetchRepoFile and re-analyzing it) was a real regression, caught by
   * re-testing live rather than trusting the earlier fix: `fetchRepoFile`
   * reads `files_json`, which `repository_fix_all()`/`retry_failed_files()`
   * never update (only the summary/counts are persisted - see
   * storage.update_repository_summary's own docstring) - so re-fetching
   * "stored content" for a file Fix All had just fixed returned the OLD,
   * PRE-fix text, and re-analyzing that silently REVERTED Fix All's own
   * improvement (confirmed live: security findings 4 -> 3 after Fix All,
   * then back to 4 after clicking this button). Re-analyzing stale content
   * the backend can't currently provide fresh is not something this
   * button can safely do - so "nothing pending" now just re-fetches the
   * CURRENT stored scan summary (the same authoritative source Fix All's
   * own reload reads) and re-syncs the dashboard to it: zero risk of
   * reverting anything, still a real "pull the latest state" action.
   */
  const runRepoReanalyze = async () => {
    if (reanalyzing || !repo.stored_id) return
    setReanalyzing(true); setReanalyzeError(null)
    if (!pendingPaths.length) {
      try {
        const reloaded = await fetchRepository(repo.stored_id)
        onRetried?.({ ...reloaded.scan, stored_id: reloaded.id })
      } catch (e) {
        setReanalyzeError(normalizeError(e, 'Could not refresh this repository.'))
      }
      setReanalyzing(false)
      return
    }
    const patches = {}
    const succeeded = []
    const failed = []
    for (const path of pendingPaths) {
      try {
        const report = await analyzeCode(pendingFiles[path], path)
        patches[path] = {
          status: 'ANALYZED',
          language: report.language,
          risk_level: report.summary.risk_level,
          security_score: report.summary.security_score,
          bug_probability: report.summary.bug_probability,
          grade: report.summary.grade,
          quality: report.quality.score,
          counts: report.summary.counts,
          findings: report.findings,
          hotspots: report.hotspots,
        }
        succeeded.push(path)
      } catch {
        failed.push(path)
      }
    }
    if (Object.keys(patches).length) onRetried?.(mergeManyFilesIntoRepo(repo, patches))
    onReanalyzed?.(succeeded)
    setReanalyzeError(failed.length
      ? `${failed.length} of ${pendingPaths.length} file(s) failed to re-analyze - still marked pending, safe to retry.`
      : null)
    setReanalyzing(false)
  }

  const runRepoFixAll = async () => {
    if (!repo.stored_id) return
    setFixingAll(true); setFixAllError(null); setFixAllResult(null)
    try {
      const result = await repositoryFixAll(repo.stored_id)
      setFixAllResult(result)
      setFixAllOpen(true)
      if (result.files_changed > 0) {
        // Re-fetch the full scan rather than hand-merge a partial object -
        // the backend already recalculated files/totals/coverage from the
        // real post-fix state (storage.update_repository_summary), so this
        // is the one source of truth; reconstructing it client-side risks
        // showing stale per-file rows next to fresh totals.
        const reloaded = await fetchRepository(repo.stored_id)
        // Phase 13c: `reloaded.scan` is the backend's stored scan payload,
        // which never carries `stored_id` (that only exists on the DB row
        // wrapper, `reloaded.id`) - the exact same gap RepositoryDetail.jsx
        // was already patched for. Without re-attaching it here, EVERY
        // button gated on `repo.stored_id` (this one, "Fix All" itself,
        // "Retry failed", the new always-on "Re-analyze repository") would
        // silently vanish/disable after the very first Fix All run on the
        // live (unsaved) Repository page - a real bug a user reported as
        // "the re-analyze button doesn't work", confirmed live: "Fix All
        // (repo-wide)" itself disappeared after running once.
        onRetried?.({ ...reloaded.scan, stored_id: reloaded.id })
        // The reload above is now the one source of truth for every file,
        // including any this session had locally fixed-but-not-yet-folded-
        // in (Phase 12's pendingFiles) - keeping those marked pending would
        // let a later "Re-analyze" overwrite Fix All's own result with
        // stale, pre-Fix-All content.
        if (pendingPaths.length) onReanalyzed?.(pendingPaths)
      }
    } catch (e) {
      setFixAllError(normalizeError(e, 'Repo-wide fix failed.'))
    } finally {
      setFixingAll(false)
    }
  }

  const downloadFixAllBundle = () => {
    if (!fixAllResult?.bundle_b64) return
    downloadBase64(fixAllResult.bundle_filename || 'codeguardian-fixes.zip', fixAllResult.bundle_b64)
  }

  const downloadJson = () => {
    downloadBlob(`${repo.name}-scan.json`, JSON.stringify(repo, null, 2))
    setExportOpen(false)
  }

  const downloadSarif = async () => {
    // Repo-scan "findings" is an aggregated counts dict, not a flat list the
    // SARIF endpoint expects - reshape client-side into the flat-findings
    // shape /api/export/sarif actually understands before calling it.
    const findings = flattenRepoFindings(repo)
    const sarif = await exportSarif({ filename: repo.name, findings })
    downloadBlob(`${repo.name}.sarif`, JSON.stringify(sarif, null, 2), 'application/json')
    setExportOpen(false)
  }

  const errored = repo.counts_detail?.errored || 0

  const retryFailed = async () => {
    if (!repo.stored_id) return
    const scanId = `retry-${repo.stored_id}-${Date.now()}`
    retryScanId.current = scanId
    setRetrying(true); setRetryError(null)
    setRetryProgress({ current: 0, total: errored })
    try {
      const updated = await retryFailedFiles(repo.stored_id, (evt) => {
        if (typeof evt.progress === 'number') setRetryProgress({ current: evt.progress, total: evt.total ?? errored })
      }, scanId)
      // Same gap as runRepoFixAll just above: the retry stream's "done"
      // payload is the raw scan dict, never the stored_id - re-attach it
      // (retry never changes which repo this is, so reuse the current one).
      onRetried?.({ ...updated, stored_id: repo.stored_id })
    } catch (e) {
      setRetryError(normalizeError(e, 'Retry failed.'))
    } finally {
      setRetrying(false)
    }
  }

  const cancelRetry = () => {
    if (retryScanId.current) cancelRepositoryScan(retryScanId.current).catch(() => {})
  }

  return (
    <Card>
      <CardBody>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-lg font-semibold text-text">{repo.owner}/{repo.name}</h2>
              <Badge tone={RISK_TONE[repo.risk_level] || 'neutral'}>{repo.risk_level} RISK</Badge>
            </div>
            <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
              <span className="inline-flex items-center gap-1"><GitBranch className="size-3.5" /> {repo.ref || repo.default_branch}</span>
              {repo.commit_sha && (
                <span className="inline-flex items-center gap-1 font-mono" title={repo.commit_sha}>
                  <GitCommitHorizontal className="size-3.5" /> {repo.commit_sha.slice(0, 7)}
                </span>
              )}
              {repo.subpath && <span>path {repo.subpath}</span>}
              {typeof repo.stars === 'number' && <span className="inline-flex items-center gap-1"><Star className="size-3.5" /> {repo.stars}</span>}
              <span>{repo.files_scanned}/{repo.files_discovered} files analysed</span>
              {!!repo.cached_files && (
                <span className="inline-flex items-center gap-1"><Database className="size-3.5" /> {repo.cached_files} cached</span>
              )}
              {repo.scanned_at && <span>scanned {new Date(repo.scanned_at).toLocaleString()}</span>}
            </div>
          </div>
          <div className="flex items-center gap-2">
            <a href={repo.url} target="_blank" rel="noreferrer">
              <Button variant="secondary" size="sm"><ExternalLink className="size-4" /> GitHub</Button>
            </a>
            <Button variant="secondary" size="sm" onClick={() => setExportOpen(true)}>
              <Download className="size-4" /> Export
            </Button>
            <Button
              variant={pendingPaths.length ? 'primary' : 'secondary'}
              size="sm"
              onClick={runRepoReanalyze}
              loading={reanalyzing}
              disabled={reanalyzing || repo.stored_id == null}
              title={pendingPaths.length
                ? `${pendingPaths.length} file(s) have an applied fix not yet reflected in these totals`
                : 'Refresh this dashboard from the latest stored scan state'}
            >
              <RefreshCw className="size-4" /> Re-analyze repository{pendingPaths.length ? ` (${pendingPaths.length})` : ''}
            </Button>
            {repo.stored_id != null && (
              <Button variant="primary" size="sm" onClick={runRepoFixAll} loading={fixingAll} disabled={fixingAll}>
                <Wrench className="size-4" /> Fix All (repo-wide)
              </Button>
            )}
          </div>
        </div>
        {fixAllError && (
          <div className="mt-2 rounded-md border border-critical/30 bg-critical/10 px-3 py-2 text-xs text-critical">{fixAllError}</div>
        )}
        {reanalyzeError && (
          <div className="mt-2 rounded-md border border-critical/30 bg-critical/10 px-3 py-2 text-xs text-critical">{reanalyzeError}</div>
        )}
        {!reanalyzeError && pendingPaths.length > 0 && (
          <div className="mt-2 rounded-md border border-medium/30 bg-medium/10 px-3 py-2 text-xs text-text">
            ⚠ {pendingPaths.length} file(s) have a fix applied in the viewer that isn't reflected in these totals yet — click <b>Re-analyze repository</b> above.
          </div>
        )}

        {repo.partial && (
          <div className="mt-3 flex flex-wrap items-center gap-3 rounded-md border border-medium/30 bg-medium/10 px-3 py-2 text-sm text-text">
            <span>
              ⚠ PARTIAL ANALYSIS{typeof repo.coverage_pct === 'number' ? ` — ${repo.coverage_pct}% coverage` : ''} — {repo.partial_reason}. {repo.queued_files} file(s) still queued.
            </span>
            {repo.resumable && onResume && (
              // runRepoScan only treats a STRING as a resume token (anything
              // else, including a click event, is ignored) - pass
              // repo.resume_after explicitly rather than the handler as a
              // bare onClick, or this silently restarts instead of resuming.
              <Button variant="primary" size="sm" onClick={() => onResume(repo.resume_after)} loading={resuming} className="ml-auto">
                <RotateCcw className="size-4" /> Resume scan ({repo.queued_files} queued)
              </Button>
            )}
          </div>
        )}

        {!!repo.counts_detail && (
          <div className="mt-2 text-xs text-muted">
            {errored > 0 && <span className="text-critical">{errored} failed to analyse · </span>}
            {repo.counts_detail.ignored > 0 && <span>{repo.counts_detail.ignored} ignored (lock/minified/vendor) · </span>}
            {repo.counts_detail.large > 0 && <span>{repo.counts_detail.large} too large to analyse · </span>}
            {repo.counts_detail.unsupported > 0 && <span>{repo.counts_detail.unsupported} unsupported format · </span>}
            {repo.counts_detail.documentation > 0 && <span>{repo.counts_detail.documentation} docs · </span>}
            {repo.counts_detail.configuration > 0 && <span>{repo.counts_detail.configuration} config · </span>}
            {repo.counts_detail.asset > 0 && <span>{repo.counts_detail.asset} binary/asset</span>}
          </div>
        )}

        {errored > 0 && repo.stored_id != null && (
          <div className="mt-3 flex flex-wrap items-center gap-3 rounded-md border border-critical/30 bg-critical/10 px-3 py-2 text-sm text-text">
            {!retrying ? (
              <>
                <span>⚠ {errored} file(s) failed to analyse (analyzer error, content still available).</span>
                <Button variant="primary" size="sm" onClick={retryFailed} className="ml-auto">
                  <RefreshCw className="size-4" /> Retry failed ({errored})
                </Button>
              </>
            ) : (
              <>
                <span>Retrying {retryProgress?.current ?? 0}/{retryProgress?.total ?? errored} file(s)…</span>
                <Button variant="secondary" size="sm" onClick={cancelRetry} className="ml-auto">✕ Cancel</Button>
              </>
            )}
          </div>
        )}
        {retryError && (
          <div className="mt-2 rounded-md border border-critical/30 bg-critical/10 px-3 py-2 text-xs text-critical">{retryError}</div>
        )}
      </CardBody>

      <Dialog open={exportOpen} onClose={() => setExportOpen(false)} title="Export scan">
        <div className="space-y-2">
          <button onClick={downloadJson} className="flex w-full items-center gap-2 rounded-md border border-border-lite px-3 py-2 text-sm text-text hover:bg-panel-2">
            <FileJson className="size-4" /> Download JSON (full scan payload)
          </button>
          <button onClick={downloadSarif} className="flex w-full items-center gap-2 rounded-md border border-border-lite px-3 py-2 text-sm text-text hover:bg-panel-2">
            <FileCode2 className="size-4" /> Download SARIF (for code-scanning tools)
          </button>
        </div>
      </Dialog>

      <Dialog open={fixAllOpen} onClose={() => setFixAllOpen(false)} title="Repo-wide Auto-Fix All">
        {fixAllResult && (
          <div className="space-y-3">
            <p className="text-sm text-text">
              {fixAllResult.files_changed} of {fixAllResult.files_considered} file(s) changed ·{' '}
              {fixAllResult.total_fixed} fix(es) applied ·{' '}
              {fixAllResult.total_findings_before} → {fixAllResult.total_findings_after} findings
            </p>
            {fixAllResult.per_file.length > 0 && (
              <div className="max-h-72 overflow-y-auto rounded-md border border-border-lite">
                <table className="w-full text-xs">
                  <thead className="bg-panel-2 text-dim">
                    <tr>
                      <th className="px-2 py-1 text-left">File</th>
                      <th className="px-2 py-1 text-right">Fixed</th>
                      <th className="px-2 py-1 text-right">Before</th>
                      <th className="px-2 py-1 text-right">After</th>
                    </tr>
                  </thead>
                  <tbody>
                    {fixAllResult.per_file.map((f) => (
                      <tr key={f.file} className="border-t border-border-lite">
                        <td className="px-2 py-1 font-mono text-text">{f.file}</td>
                        <td className="px-2 py-1 text-right">{f.fixed}</td>
                        <td className="px-2 py-1 text-right">{f.before_findings}</td>
                        <td className="px-2 py-1 text-right">{f.after_findings}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {fixAllResult.bundle_b64 ? (
              <Button variant="primary" size="sm" onClick={downloadFixAllBundle}>
                <Download className="size-4" /> Download patch bundle ({fixAllResult.bundle_filename})
              </Button>
            ) : (
              <p className="text-xs text-dim">No file was changed - nothing to download.</p>
            )}
            <div className="fw-neverwritten">{fixAllResult.disclaimer}</div>
          </div>
        )}
      </Dialog>
    </Card>
  )
}
