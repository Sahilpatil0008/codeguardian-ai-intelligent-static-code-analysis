import React, { useEffect, useMemo, useState } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { Map as MapIcon, ArrowLeft } from 'lucide-react'
import { useAppState } from '../state/AppStateContext.jsx'
import { fetchRepository, fetchRepoFile, analyzeCode, normalizeError } from '../api.js'
import { PageHeader } from '../shell/PageHeader.jsx'
import { Button } from '../components/ui/Button.jsx'
import { Card, CardBody } from '../components/ui/Card.jsx'
import { Skeleton } from '../components/ui/Skeleton.jsx'
import { EmptyState } from '../components/ui/EmptyState.jsx'
import { CodeCity } from '../components/overview/CodeCity.jsx'
import { repoFilesToCityBlocks } from '../lib/repoAggregate.js'

/**
 * Dedicated drill-down map: repo (one block per file) -> file (re-analyzed
 * live, one block per function) -> function. Real data at every level -
 * the file-level view re-runs the SAME analyze_code the Analyze page uses
 * on that file's real stored content, it never estimates function hotspots
 * from the file-level aggregate.
 */
export default function CodeHealthMap() {
  const { id } = useParams()
  const navigate = useNavigate()
  const { repoReport: liveRepo, report: fileReport, filename, jump } = useAppState()
  const [stored, setStored] = useState(null)
  const [storedError, setStoredError] = useState(null)
  const [selectedPath, setSelectedPath] = useState(null)
  const [fileFunctions, setFileFunctions] = useState(null)
  const [fileError, setFileError] = useState(null)
  const [loadingFile, setLoadingFile] = useState(false)

  useEffect(() => {
    if (!id) return
    setStored(null); setStoredError(null)
    fetchRepository(id).then((d) => setStored(d)).catch((e) => setStoredError(e.message))
  }, [id])

  const repo = id ? stored?.scan : liveRepo
  const repoStoredId = id ? Number(id) : liveRepo?.stored_id
  const hasRepo = !!repo

  useEffect(() => {
    setSelectedPath(null); setFileFunctions(null); setFileError(null)
  }, [repo])

  const drillIntoFile = async (path) => {
    if (!repoStoredId) {
      setFileError('This scan has no stored file content to re-analyze (no stored_id).')
      return
    }
    setSelectedPath(path); setLoadingFile(true); setFileFunctions(null); setFileError(null)
    try {
      const content = await fetchRepoFile(repoStoredId, path)
      const report = await analyzeCode(content, path)
      setFileFunctions(report.hotspots || [])
    } catch (e) {
      setFileError(normalizeError(e, 'Could not re-analyze this file.'))
    } finally {
      setLoadingFile(false)
    }
  }

  const fileBlocks = useMemo(() => (hasRepo ? repoFilesToCityBlocks(repo) : []), [hasRepo, repo])

  if (id && !stored && !storedError) {
    return <div className="space-y-3"><Skeleton className="h-24 w-full" /><Skeleton className="h-96 w-full" /></div>
  }
  if (storedError) return <EmptyState title="Could not load this scan" description={storedError} />

  if (!hasRepo && !fileReport) {
    return (
      <div className="space-y-5">
        <PageHeader title="Code Health Map" subtitle="Drill down from repository to file to function - real data at every level." />
        <EmptyState icon={MapIcon} title="Nothing to map yet" description="Analyze a file or scan a repository first." />
      </div>
    )
  }

  // No repo loaded, just a single analyzed file - skip straight to function level.
  if (!hasRepo) {
    return (
      <div className="space-y-5">
        <PageHeader title="Code Health Map" subtitle={`Function-level map of ${filename} (no repository loaded - scan one for the repo -> file -> function drill-down).`} />
        <CodeCity mode="function" hotspots={fileReport.hotspots || []} onSelect={(b) => jump({ rule_id: 'HOTSPOT', line: b.line })} />
      </div>
    )
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Code Health Map"
        subtitle={selectedPath ? `${repo.repository || 'Repository'} → ${selectedPath}` : `${repo.repository || 'Repository'} - click a file to drill into its functions`}
        actions={selectedPath && (
          <Button variant="secondary" size="sm" onClick={() => { setSelectedPath(null); setFileFunctions(null) }}>
            <ArrowLeft className="size-4" /> Back to repository
          </Button>
        )}
      />

      {!selectedPath && (
        <CodeCity mode="file" hotspots={fileBlocks} onSelect={(b) => drillIntoFile(b.path)} />
      )}

      {selectedPath && (
        <>
          {loadingFile && <Skeleton className="h-64 w-full" />}
          {fileError && <Card><CardBody><EmptyState title="Could not load this file" description={fileError} /></CardBody></Card>}
          {!loadingFile && !fileError && fileFunctions && (
            <CodeCity mode="function" hotspots={fileFunctions} onSelect={() => {}} />
          )}
        </>
      )}
    </div>
  )
}
