import React, { useRef, useState } from 'react'
import { GitBranch, GitCommitHorizontal, Star, ExternalLink, Download, FileJson, FileCode2, RotateCcw, Database, RefreshCw } from 'lucide-react'
import { Card, CardBody } from '../ui/Card.jsx'
import { Badge } from '../ui/Badge.jsx'
import { Button } from '../ui/Button.jsx'
import { Dialog } from '../ui/Dialog.jsx'
import { exportSarif, retryFailedFiles, cancelRepositoryScan, normalizeError } from '../../api.js'
import { downloadBlob } from '../../lib/download.js'
import { flattenRepoFindings } from '../../lib/repoAggregate.js'

const RISK_TONE = { CRITICAL: 'danger', HIGH: 'danger', MEDIUM: 'warning', LOW: 'success' }

/**
 * Repo identity + scan metadata: branch (`ref`), the exact commit SHA the
 * scan ran against (when GitHub's API returned one), and how much of this
 * scan was served from the per-file cache.
 */
export function RepositoryHeader({ repo, onResume, resuming, onRetried }) {
  const [exportOpen, setExportOpen] = useState(false)
  const [retrying, setRetrying] = useState(false)
  const [retryProgress, setRetryProgress] = useState(null)
  const [retryError, setRetryError] = useState(null)
  const retryScanId = useRef(null)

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
      onRetried?.(updated)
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
          </div>
        </div>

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
    </Card>
  )
}
