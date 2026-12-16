import React, { useEffect, useState } from 'react'
import { Dialog } from '../ui/Dialog.jsx'
import { Select } from '../ui/Select.jsx'
import { Button } from '../ui/Button.jsx'
import { Skeleton } from '../ui/Skeleton.jsx'
import { SeverityBadge } from '../ui/Badge.jsx'
import { fetchRepositoryHistory, fetchRepository } from '../../api.js'
import { compareRepoScans } from '../../lib/repoCompare.js'

function DeltaLabel({ value, higherIsBetter = true }) {
  if (!value) return <span className="text-dim">unchanged</span>
  const improved = higherIsBetter ? value > 0 : value < 0
  return <span className={improved ? 'text-ok' : 'text-critical'}>{value > 0 ? '+' : ''}{value}</span>
}

/** Compares the live scan against a previously stored scan of the same repo URL. */
export function CompareDialog({ open, onClose, repo }) {
  const [history, setHistory] = useState(null)
  const [selectedId, setSelectedId] = useState('')
  const [previous, setPrevious] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    if (!open) return
    setHistory(null); setPrevious(null); setSelectedId(''); setError(null)
    fetchRepositoryHistory(repo.url)
      .then((rows) => setHistory(rows.filter((r) => r.id !== repo.stored_id)))
      .catch((e) => setError(e.message))
  }, [open, repo])

  useEffect(() => {
    if (!selectedId) { setPrevious(null); return }
    fetchRepository(selectedId).then((d) => setPrevious(d.scan)).catch((e) => setError(e.message))
  }, [selectedId])

  const diff = previous ? compareRepoScans(repo, previous) : null

  return (
    <Dialog open={open} onClose={onClose} title="Compare scans" className="max-w-2xl">
      {error && <p className="text-sm text-critical">{error}</p>}
      {history === null && !error && <Skeleton className="h-8 w-full" />}
      {history && history.length === 0 && (
        <p className="text-sm text-muted">No other stored scans of this repository yet.</p>
      )}
      {history && history.length > 0 && (
        <Select
          label="Compare current scan against"
          value={selectedId}
          onChange={(e) => setSelectedId(e.target.value)}
          options={[
            { value: '', label: 'Select a past scan…' },
            ...history.map((h) => ({ value: h.id, label: `#${h.id} · ${new Date(h.ts * 1000).toLocaleString()} · ${h.findings_total ?? '?'} finding(s)` })),
          ]}
        />
      )}

      {previous && diff && (
        <div className="mt-4 space-y-4">
          <div className="flex gap-6 text-sm">
            <span>Security <DeltaLabel value={diff.deltas.security} /></span>
            <span>Quality <DeltaLabel value={diff.deltas.quality} /></span>
            <span>Findings <DeltaLabel value={diff.deltas.findings} higherIsBetter={false} /></span>
          </div>

          {[
            { label: `New (${diff.added.length})`, rows: diff.added, tone: 'critical' },
            { label: `Fixed (${diff.fixed.length})`, rows: diff.fixed, tone: 'ok' },
          ].map(({ label, rows, tone }) => (
            <div key={label}>
              <div className={`mb-1 text-xs font-semibold uppercase tracking-wide ${tone === 'ok' ? 'text-ok' : 'text-critical'}`}>{label}</div>
              {rows.length === 0 ? (
                <p className="text-xs text-dim">None.</p>
              ) : (
                <ul className="max-h-40 space-y-1 overflow-y-auto">
                  {rows.slice(0, 20).map((f) => (
                    <li key={`${f.file}:${f.rule_id}:${f.line}`} className="flex items-center gap-2 text-xs">
                      <SeverityBadge severity={f.severity} type={f.type} compact />
                      <span className="truncate text-text">{f.title}</span>
                      <span className="shrink-0 font-mono text-dim">{f.file}:{f.line}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          ))}
          <p className="text-xs text-dim">{diff.unchanged.length} finding(s) unchanged.</p>
        </div>
      )}

      <div className="mt-4 flex justify-end">
        <Button variant="secondary" onClick={onClose}>Close</Button>
      </div>
    </Dialog>
  )
}
