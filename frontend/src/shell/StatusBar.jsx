import React, { useEffect, useState } from 'react'
import { GitBranch, GitCommitHorizontal } from 'lucide-react'
import { useAppState } from '../state/AppStateContext.jsx'
import { fetchModelInfo, fetchRules } from '../api.js'

function timeAgo(iso) {
  if (!iso) return null
  const ms = Date.now() - new Date(iso).getTime()
  if (!Number.isFinite(ms) || ms < 0) return null
  const s = Math.round(ms / 1000)
  if (s < 60) return 'just now'
  const m = Math.round(s / 60)
  if (m < 60) return `${m}m ago`
  const h = Math.round(m / 60)
  if (h < 24) return `${h}h ago`
  return `${Math.round(h / 24)}d ago`
}

/** 26px status bar (SPEC_UI_V2): engine, model version, rule count, last
 * scan time, branch, commit - every field real or omitted, never invented. */
export function StatusBar() {
  const { modelOk, report, repoReport } = useAppState()
  const [modelInfo, setModelInfo] = useState(null)
  const [ruleCount, setRuleCount] = useState(null)

  useEffect(() => {
    fetchModelInfo().then(setModelInfo).catch(() => setModelInfo(null))
    fetchRules().then((rows) => setRuleCount(rows.length)).catch(() => setRuleCount(null))
  }, [])

  const lastScan = timeAgo(repoReport?.timestamp || report?.timestamp)
  const branch = repoReport?.ref || repoReport?.default_branch
  const commit = repoReport?.commit_sha

  return (
    <div className="statusbar">
      <span className={`sb-dot ${modelOk ? 'ok' : 'err'}`} aria-hidden="true" />
      <span>{modelOk ? 'Engine ready' : 'Heuristic mode'}</span>
      {modelInfo?.model_version && (<><span className="sb-sep">·</span><span className="mono">{modelInfo.model_version}</span></>)}
      {ruleCount != null && (<><span className="sb-sep">·</span><span>{ruleCount} rules</span></>)}
      {lastScan && (<><span className="sb-sep">·</span><span>last scan {lastScan}</span></>)}
      <span className="sb-spacer" />
      {branch && (
        <span className="inline-flex items-center gap-1"><GitBranch className="size-3" aria-hidden="true" /> {branch}</span>
      )}
      {commit && (
        <span className="mono inline-flex items-center gap-1" title={commit}>
          <GitCommitHorizontal className="size-3" aria-hidden="true" /> {commit.slice(0, 7)}
        </span>
      )}
    </div>
  )
}
