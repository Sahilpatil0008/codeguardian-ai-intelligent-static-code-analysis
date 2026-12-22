import React, { useEffect, useState } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { ArrowLeft } from 'lucide-react'
import { fetchRepository } from '../api.js'
import { PageHeader } from '../shell/PageHeader.jsx'
import { Button } from '../components/ui/Button.jsx'
import { Skeleton } from '../components/ui/Skeleton.jsx'
import { EmptyState } from '../components/ui/EmptyState.jsx'
import { RepoExplorer } from '../components/RepoExplorer.jsx'
import { RepositoryHeader } from '../components/repository/RepositoryHeader.jsx'
import { LanguageBreakdown } from '../components/repository/LanguageBreakdown.jsx'
import { RiskyFilesTable } from '../components/repository/RiskyFilesTable.jsx'
import { QualityGateBanner } from '../components/overview/QualityGateBanner.jsx'
import { RatingCard } from '../components/overview/RatingCard.jsx'
import { CodeCity } from '../components/overview/CodeCity.jsx'
import {
  computeSecurityRating, computeReliabilityRating, computeMaintainabilityRating, isReliabilityFinding,
  evaluateQualityGate, makeGateConditions, RATING_EXPLANATIONS,
} from '../lib/ratings.js'
import { repoAsReportShape, repoFilesToCityBlocks } from '../lib/repoAggregate.js'
import { useSettings } from '../state/useSettings.js'

/** A previously-scanned, SQLite-stored repository. Real data from GET /api/repository/:id. */
export default function RepositoryDetail() {
  const { id } = useParams()
  const navigate = useNavigate()
  const { settings } = useSettings()
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [jumpToPath, setJumpToPath] = useState(null)
  // path -> content, for every file whose in-viewer fix hasn't been folded
  // back into `repo` yet (set the moment a fix is applied, cleared once
  // that file's re-analysis actually succeeds) - lets the repo-wide
  // "Re-analyze repository" button light up and know exactly what to redo.
  const [pendingFiles, setPendingFiles] = useState({})
  const onPendingChange = (path, content) => setPendingFiles((m) => {
    if (content == null) { const { [path]: _drop, ...rest } = m; return rest }
    return { ...m, [path]: content }
  })

  useEffect(() => {
    setData(null); setError(null)
    fetchRepository(id).then(setData).catch((e) => setError(e.message))
  }, [id])

  const repo = data?.scan

  return (
    <div className="space-y-5">
      <PageHeader
        title={`Saved scan #${id}`}
        subtitle="Stored in SQLite from a previous repository scan."
        actions={<Button variant="secondary" size="sm" onClick={() => navigate('/repository')}><ArrowLeft className="size-4" /> Back to Repository</Button>}
      />
      {error && <EmptyState title="Could not load this scan" description={error} />}
      {!data && !error && (
        <div className="space-y-3">
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-64 w-full" />
        </div>
      )}
      {repo && (() => {
        // Phase 3 fix: repo.stored_id was never set from the saved-scan
        // payload (only live scans carry it), so RepoExplorer's content
        // fetch (`if (shouldFetch && repo.stored_id)`) silently no-opped
        // for every saved scan - clicking a file never showed its source.
        const repoWithId = { ...repo, stored_id: data.id }
        const shaped = repoAsReportShape(repoWithId)
        const securityRating = computeSecurityRating(shaped.findings)
        const reliabilityRating = computeReliabilityRating(shaped.findings)
        const maintainabilityRating = computeMaintainabilityRating(repo.avg_quality_score)
        const gate = evaluateQualityGate(shaped, makeGateConditions(settings))
        const securityCount = shaped.findings.filter((f) => f.type === 'security').length
        const bugCount = shaped.findings.filter((f) => isReliabilityFinding(f)).length
        return (
          <>
            <RepositoryHeader
              repo={repoWithId}
              onRetried={(updated) => setData((d) => ({ ...d, scan: updated }))}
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
              <RatingCard title="Maintainability" rating={maintainabilityRating} metricValue={repo.avg_quality_score ?? '—'} metricLabel="/ 100 avg quality score" explanation={RATING_EXPLANATIONS.maintainability} />
            </div>
            <LanguageBreakdown languages={repo.languages} />
            <RiskyFilesTable files={repo.files} />
            <CodeCity mode="file" hotspots={repoFilesToCityBlocks(repo)} onSelect={(b) => setJumpToPath(b.path)} />
            <RepoExplorer
              repo={repoWithId}
              jumpToPath={jumpToPath}
              onRepoUpdate={(updated) => setData((d) => ({ ...d, scan: updated }))}
              pendingFiles={pendingFiles}
              onPendingChange={onPendingChange}
            />
          </>
        )
      })()}
    </div>
  )
}
