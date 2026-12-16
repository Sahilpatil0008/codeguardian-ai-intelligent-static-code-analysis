import React from 'react'

const COLOR = { critical: 'var(--app-critical)', high: 'var(--app-high)', medium: 'var(--app-medium)', low: 'var(--app-low)' }

/**
 * Minimap-like rail along the editor's right edge: one tick per finding,
 * positioned proportionally to its line within the file, so the overall
 * density/location of issues is visible without scrolling. Separate from
 * Monaco's own code minimap, which can be toggled off independently.
 */
export function FindingsRail({ findings, totalLines, onJump }) {
  if (!totalLines) return null
  return (
    <div
      className="absolute right-0 top-0 bottom-0 w-2.5 border-l border-border bg-bg-soft/60"
      role="list"
      aria-label="Finding positions"
    >
      {findings.map((f) => (
        <button
          key={`${f.rule_id}-${f.line}`}
          type="button"
          role="listitem"
          aria-label={`${f.severity} finding at line ${f.line}: ${f.title}`}
          title={`L${f.line} · ${f.title}`}
          onClick={() => onJump?.(f)}
          className="absolute left-0 h-1 w-full focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-accent"
          style={{ top: `${(f.line / totalLines) * 100}%`, background: COLOR[f.severity] || 'var(--app-info)' }}
        />
      ))}
    </div>
  )
}
