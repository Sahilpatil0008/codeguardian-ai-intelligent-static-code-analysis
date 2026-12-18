import React, { useEffect, useState } from 'react'
import { Clock3, GitFork } from 'lucide-react'
import { Card, CardHeader } from '../ui/Card.jsx'
import { Badge } from '../ui/Badge.jsx'
import { EmptyState } from '../ui/EmptyState.jsx'
import { getRecentRepos } from '../../lib/recentRepos.js'

const RISK_TONE = { CRITICAL: 'danger', HIGH: 'danger', MEDIUM: 'warning', LOW: 'success' }

function timeAgo(ts) {
  const s = Math.round((Date.now() - ts) / 1000)
  if (s < 60) return 'just now'
  const m = Math.round(s / 60)
  if (m < 60) return `${m}m ago`
  const h = Math.round(m / 60)
  if (h < 24) return `${h}h ago`
  return `${Math.round(h / 24)}d ago`
}

/** Real scans this browser has run, since the backend has no "list every
 * repo ever scanned" endpoint (only history for one known url) - this is
 * genuinely local data, not a fabricated list, and is labelled as such. */
export function RecentRepoScans({ onOpen }) {
  const [recents, setRecents] = useState([])

  useEffect(() => { setRecents(getRecentRepos()) }, [])

  if (!recents.length) {
    return (
      <Card>
        <EmptyState
          icon={GitFork}
          title="Repository security scan"
          description="Paste any public GitHub URL on the left — CodeGuardian analyzes up to 40 source files (Python, JavaScript, C) and ranks them by risk, with per-file AI explanations and fixes."
        />
      </Card>
    )
  }

  return (
    <Card>
      <CardHeader
        title="Recent scans"
        subtitle="Scanned in this browser - not a server-wide history"
      />
      <div className="divide-y divide-border">
        {recents.map((r) => (
          <button
            key={r.url}
            onClick={() => onOpen(r)}
            className="flex w-full items-center gap-3 px-4 py-2.5 text-left text-sm hover:bg-panel-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-inset"
          >
            <GitFork className="size-4 shrink-0 text-dim" aria-hidden="true" />
            <span className="min-w-0 flex-1 truncate font-mono text-accent">{r.repo || r.url}</span>
            {r.risk_level && <Badge tone={RISK_TONE[r.risk_level] || 'neutral'}>{r.risk_level}</Badge>}
            <span className="flex shrink-0 items-center gap-1 text-xs text-dim">
              <Clock3 className="size-3" aria-hidden="true" /> {timeAgo(r.ts)}
            </span>
          </button>
        ))}
      </div>
    </Card>
  )
}
