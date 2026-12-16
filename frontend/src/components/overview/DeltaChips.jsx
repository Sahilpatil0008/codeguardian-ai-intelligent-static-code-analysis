import React from 'react'
import { ArrowUp, ArrowDown, Minus } from 'lucide-react'

function Chip({ label, delta, higherIsBetter }) {
  if (delta === 0 || delta == null || Number.isNaN(delta)) {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-border-lite bg-panel-2 px-2 py-1 text-xs text-dim">
        <Minus className="size-3" /> {label} unchanged
      </span>
    )
  }
  const improved = higherIsBetter ? delta > 0 : delta < 0
  const Icon = delta > 0 ? ArrowUp : ArrowDown
  return (
    <span className={`inline-flex items-center gap-1 rounded-full border px-2 py-1 text-xs ${improved ? 'border-ok/30 bg-ok/10 text-ok' : 'border-critical/30 bg-critical/10 text-critical'}`}>
      <Icon className="size-3" /> {label} {delta > 0 ? '+' : ''}{delta}
    </span>
  )
}

/**
 * Delta chips vs. the previous scan of the same file, from GET /api/history.
 * `previous` / `current` are history rows (see HistoryPage.jsx for shape) -
 * if there's no earlier scan of this file yet, renders nothing.
 */
export function DeltaChips({ previous, current }) {
  if (!previous || !current) return null
  return (
    <div className="flex flex-wrap gap-2">
      <Chip label="Security" delta={current.security_score - previous.security_score} higherIsBetter />
      <Chip label="Quality" delta={current.quality_score - previous.quality_score} higherIsBetter />
      <Chip label="Findings" delta={(current.counts?.total ?? 0) - (previous.counts?.total ?? 0)} higherIsBetter={false} />
      <Chip
        label="Bug risk"
        delta={Math.round(((current.bug_probability ?? 0) - (previous.bug_probability ?? 0)) * 100)}
        higherIsBetter={false}
      />
    </div>
  )
}
