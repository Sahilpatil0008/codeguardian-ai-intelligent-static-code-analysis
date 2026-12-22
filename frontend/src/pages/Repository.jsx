import React, { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { GitFork } from 'lucide-react'
import { useAppState } from '../state/AppStateContext.jsx'
import { PageHeader } from '../shell/PageHeader.jsx'
import { Button } from '../components/ui/Button.jsx'
import { ScanProgress, ScanError, RepoExplorer } from '../components/RepoExplorer.jsx'
import { RepositoryHeader } from '../components/repository/RepositoryHeader.jsx'
import { LanguageBreakdown } from '../components/repository/LanguageBreakdown.jsx'
import { RiskyFilesTable } from '../components/repository/RiskyFilesTable.jsx'
import { SecurityExtras } from '../components/repository/SecurityExtras.jsx'
import { CompareDialog } from '../components/repository/CompareDialog.jsx'
import { RecentRepoScans } from '../components/repository/RecentRepoScans.jsx'
import { QualityGateBanner } from '../components/overview/QualityGateBanner.jsx'
import { RatingCard } from '../components/overview/RatingCard.jsx'
import { CodeCity } from '../components/overview/CodeCity.jsx'
import { repoFilesToCityBlocks } from '../lib/repoAggregate.js'
import {
  computeSecurityRating, computeReliabilityRating, computeMaintainabilityRating, isReliabilityFinding,
  evaluateQualityGate, makeGateConditions, RATING_EXPLANATIONS,
} from '../lib/ratings.js'
import { repoAsReportShape } from '../lib/repoAggregate.js'
import { useSettings } from '../state/useSettings.js'

/** Direct relocation of App.jsx's former `mode === 'github'` branch, now with a full repo-level dashboard. */
export default function Repository() {
  const { repoUrl, setRepoUrl, runRepoScan, cancelRepoScan, repoLoading, scanStages, scanError, repoReport, setRepoReport, error } = useAppState()
  const { settings } = useSettings()
  const navigate = useNavigate()
  const [compareOpen, setCompareOpen] = useState(false)
  const [jumpToPath, setJumpToPath] = useState(null)
  // path -> content, for every file whose in-viewer fix hasn't been folded
  // back into `repoReport` yet - see RepositoryDetail.jsx for the full note.
  const [pendingFiles, setPendingFiles] = useState({})
  const onPendingChange = (path, content) => setPendingFiles((m) => {
    if (content == null) { const { [path]: _drop, ...rest } = m; return rest }
    return { ...m, [path]: content }
  })

  if (!repoReport || repoLoading || scanError) {
    return (
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
        <section className="panel">
          <PageHeader title="Repository" subtitle="Scan a public GitHub repository for security and quality findings." />
          <div className="github-panel">
            <p style={{ color: 'var(--muted)', fontSize: 12.5, margin: '0 0 14px' }}>
              CodeGuardian downloads the repo, analyzes every supported file
              (Python · JavaScript · C) and aggregates a repository-level security verdict.
              No token needed for public repos.
            </p>
            <input
              className="repo-input"
              placeholder="https://github.com/owner/repo"
              value={repoUrl}
              onChange={(e) => setRepoUrl(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && runRepoScan()}
              spellCheck={false}
            />
            <div className="analyze-row" style={{ borderTop: 0, paddingLeft: 0, paddingRight: 0 }}>
              <Button variant="primary" onClick={runRepoScan} disabled={repoLoading} loading={repoLoading}>
                {!repoLoading && <GitFork className="size-4" aria-hidden="true" />}
                {repoLoading ? 'Scanning repository…' : 'Scan Repository'}
              </Button>
            </div>
            <div className="repo-examples">
              <span style={{ color: 'var(--dim)', fontSize: 11 }}>try:</span>
              {['karpathy/micrograd', 'expressjs/express'].map((r) => (
                <button key={r} className="sample-btn" onClick={() => setRepoUrl(`https://github.com/${r}`)}>{r}</button>
              ))}
            </div>
          </div>
          {error && <div className="err-banner">{error}</div>}
        </section>

        <section>
          {repoLoading ? (
            <div className="panel"><ScanProgress stages={scanStages} onCancel={cancelRepoScan} /></div>
          ) : scanError ? (
            <ScanError error={scanError} onRetry={runRepoScan} />
          ) : (
            <RecentRepoScans
              onOpen={(r) => {
                if (r.stored_id != null) { navigate(`/repository/${r.stored_id}`); return }
                // fills the URL field rather than auto-scanning: runRepoScan()
                // reads repoUrl from its own closure, which would still be
                // stale the instant after this setRepoUrl() call - same
                // pattern the "try: ..." chips already use.
                setRepoUrl(r.url)
              }}
            />
          )}
        </section>
      </div>
    )
  }

  const shaped = repoAsReportShape(repoReport)
  const securityRating = computeSecurityRating(shaped.findings)
  const reliabilityRating = computeReliabilityRating(shaped.findings)
  const maintainabilityRating = computeMaintainabilityRating(repoReport.avg_quality_score)
  const gate = evaluateQualityGate(shaped, makeGateConditions(settings))
  const securityCount = shaped.findings.filter((f) => f.type === 'security').length
  const bugCount = shaped.findings.filter((f) => isReliabilityFinding(f)).length

  return (
    <div className="space-y-5">
      <PageHeader
        title="Repository"
        actions={
          <div className="flex gap-2">
            <Button variant="secondary" size="sm" onClick={() => setCompareOpen(true)}>Compare scans</Button>
            {repoReport.stored_id != null && (
              <Button variant="secondary" size="sm" onClick={() => navigate(`/repository/${repoReport.stored_id}`)}>
                View as saved scan
              </Button>
            )}
            <Button variant="secondary" size="sm" onClick={() => { setRepoReport(null); setPendingFiles({}) }}>
              New scan
            </Button>
          </div>
        }
      />

      <RepositoryHeader
        repo={repoReport}
        onResume={runRepoScan}
        resuming={repoLoading}
        onRetried={setRepoReport}
        pendingFiles={pendingFiles}
        onReanalyzed={(succeededPaths) => setPendingFiles((m) => {
          const next = { ...m }
          for (const p of succeededPaths) delete next[p]
          return next
        })}
      />

      <QualityGateBanner gate={gate} />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <RatingCard title="Security" rating={securityRating} metricValue={securityCount} metricLabel={securityCount === 1 ? 'security finding' : 'security findings'} explanation={RATING_EXPLANATIONS.security} />
        <RatingCard title="Reliability" rating={reliabilityRating} metricValue={bugCount} metricLabel={bugCount === 1 ? 'bug finding' : 'bug findings'} explanation={RATING_EXPLANATIONS.reliability} />
        <RatingCard title="Maintainability" rating={maintainabilityRating} metricValue={repoReport.avg_quality_score ?? '—'} metricLabel="/ 100 avg quality score" explanation={RATING_EXPLANATIONS.maintainability} />
      </div>

      <LanguageBreakdown languages={repoReport.languages} />

      <RiskyFilesTable files={repoReport.files} />

      <CodeCity mode="file" hotspots={repoFilesToCityBlocks(repoReport)}
                onSelect={(b) => setJumpToPath(b.path)} />

      <SecurityExtras secrets={repoReport.secrets} dependencies={repoReport.dependencies} />

      <RepoExplorer
        repo={repoReport}
        jumpToPath={jumpToPath}
        onRepoUpdate={setRepoReport}
        pendingFiles={pendingFiles}
        onPendingChange={onPendingChange}
      />

      <CompareDialog open={compareOpen} onClose={() => setCompareOpen(false)} repo={repoReport} />
    </div>
  )
}
