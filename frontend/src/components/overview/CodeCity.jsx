import React, { useMemo, useState } from 'react'
import { Card, CardHeader } from '../ui/Card.jsx'
import { EmptyState } from '../ui/EmptyState.jsx'
import { Building2 } from 'lucide-react'

const SEVERITY_COLOR = {
  CRITICAL: 'var(--app-critical)',
  HIGH: 'var(--app-high)',
  MEDIUM: 'var(--app-medium)',
  LOW: 'var(--app-low)',
  NONE: 'var(--app-dim)',
}

const LEGEND = [
  ['CRITICAL', 'Critical'],
  ['HIGH', 'High'],
  ['MEDIUM', 'Medium'],
  ['LOW', 'Low'],
  ['NONE', 'Clean'],
]

const TILE_W = 46
const TILE_H = 26
const MAX_BLOCK_H = 70
// Hard cap on rendered blocks (Part 47 performance acceptance: must not
// choke on a large repository tree) - beyond this, only the riskiest blocks
// are drawn and a note says how many were omitted.
const MAX_BLOCKS = 150

/** Isometric projection: grid (col,row) -> screen (x,y). Standard 2:1 iso. */
function project(col, row) {
  return { x: (col - row) * (TILE_W / 2), y: (col + row) * (TILE_H / 2) }
}

/** Rough label bounding box in SVG units (monospace-ish at fontSize 9). */
function labelWidth(text) {
  return Math.min(text.length, 14) * 5.4
}

/**
 * Greedy label placement with real collision avoidance (fixes the Phase 2b
 * overlap bug: labels used to render at a fixed offset per-block regardless
 * of how close neighbouring blocks were in screen space, so adjacent/short
 * columns produced overlapping text). Blocks are offered in priority order
 * (tallest/riskiest first) and a label is skipped - not just hidden on
 * hover - if its estimated box collides with one already accepted.
 */
function pickNonOverlappingLabels(ordered, priority) {
  const accepted = []
  const chosen = new Set()
  const byPriority = [...ordered].sort((a, b) => priority(b) - priority(a))
  for (const b of byPriority) {
    const w = labelWidth(b.name)
    const cx = b.x
    const cy = b.y - b.height - TILE_H - 6
    const box = { left: cx - w / 2, right: cx + w / 2, top: cy - 6, bottom: cy + 6 }
    const collides = accepted.some((o) =>
      box.left < o.right + 4 && box.right > o.left - 4 && box.top < o.bottom + 2 && box.bottom > o.top - 2)
    if (!collides) { accepted.push(box); chosen.add(b.key) }
  }
  return chosen
}

/**
 * Code City (SPEC_UI_V2): isometric blocks - one per function (file mode:
 * `mode="function"`, the default) or one per file in a scanned repository
 * (`mode="file"`). Height = issues (or a size proxy when clean), colour =
 * worst severity. Labels use real collision avoidance (see
 * pickNonOverlappingLabels) rather than an all-or-nothing hover toggle, so
 * the busiest blocks stay legible without ever overlapping.
 */
export function CodeCity({ hotspots = [], onSelect, mode = 'function' }) {
  const [hovered, setHovered] = useState(null)
  const isFileMode = mode === 'file'

  const { blocks, omitted } = useMemo(() => {
    const sortedInput = [...hotspots].sort((a, b) => (b.security_findings || 0) - (a.security_findings || 0))
    const kept = sortedInput.slice(0, MAX_BLOCKS)
    const cols = Math.max(1, Math.ceil(Math.sqrt(kept.length)))
    const built = kept.map((h, i) => {
      const col = i % cols
      const row = Math.floor(i / cols)
      const findingCount = h.security_findings || 0
      const sizeProxy = Math.min(10, Math.max(1, Math.round((h.lines || 1) / 8)))
      const level = findingCount > 0 ? Math.min(10, findingCount * 2) : sizeProxy
      const height = 10 + (level / 10) * MAX_BLOCK_H
      const color = SEVERITY_COLOR[h.security_risk] || SEVERITY_COLOR.NONE
      return { ...h, col, row, height, color, key: h.key || `${h.name}-${h.line ?? i}` }
    })
    return { blocks: built, omitted: Math.max(0, sortedInput.length - kept.length) }
  }, [hotspots])

  if (!blocks.length) {
    return (
      <Card>
        <CardHeader title="Code City" subtitle={isFileMode ? 'One block per file - height = issues, colour = worst severity' : 'One block per function - height = issues, colour = worst severity'} />
        <EmptyState icon={Building2} title={isFileMode ? 'No files to render' : 'No functions to render'}
                   description={isFileMode ? 'Scan a repository to see its Code City.' : 'Analyze a file with at least one function to see its Code City.'} />
      </Card>
    )
  }

  const positions = blocks.map((b) => project(b.col, b.row))
  const minX = Math.min(...positions.map((p) => p.x)) - TILE_W
  const maxX = Math.max(...positions.map((p) => p.x)) + TILE_W
  const maxY = Math.max(...positions.map((p) => p.y)) + TILE_H + 24
  const minY = Math.min(...blocks.map((b, i) => positions[i].y - b.height - TILE_H)) - 30
  const width = maxX - minX
  const height = maxY - minY
  const viewBox = `${minX} ${minY} ${width} ${height}`

  const ordered = blocks
    .map((b, i) => ({ ...b, ...positions[i] }))
    .sort((a, b) => (a.row + a.col) - (b.row + b.col))

  const labeled = pickNonOverlappingLabels(ordered, (b) => b.height)

  return (
    <Card>
      <CardHeader
        title="Code City"
        subtitle={`${blocks.length} ${isFileMode ? 'file(s)' : 'function(s)'}${isFileMode ? '' : ' in this file'} - height = issues, colour = worst severity${omitted ? ` · ${omitted} more not shown (riskiest ${MAX_BLOCKS} only)` : ''}`}
      />
      <div className="flex justify-center overflow-x-auto p-4">
        <svg
          viewBox={viewBox}
          width={Math.min(560, width)}
          height={Math.min(340, height)}
          role="img"
          aria-label={isFileMode ? 'Code City: one block per file' : 'Code City: one block per function'}
        >
          {ordered.map((b) => {
            const hw = TILE_W / 2
            const hh = TILE_H / 2
            const H = b.height
            const isHover = hovered === b.key
            const showLabel = isHover || labeled.has(b.key)
            // local (0,0) = ground front corner; SVG y grows downward, so "up" is negative y.
            const rightFace = `0,0 0,${-H} ${hw},${-H - hh} ${hw},${-hh}`
            const leftFace = `0,0 0,${-H} ${-hw},${-H - hh} ${-hw},${-hh}`
            const topFace = `0,${-H} ${hw},${-H - hh} 0,${-H - TILE_H} ${-hw},${-H - hh}`
            return (
              <g
                key={b.key}
                onMouseEnter={() => setHovered(b.key)}
                onMouseLeave={() => setHovered(null)}
                onClick={() => onSelect?.(b)}
                style={{ cursor: 'pointer', transition: 'transform .15s ease', transform: isHover ? `translate(${b.x}px, ${b.y - 4}px)` : `translate(${b.x}px, ${b.y}px)` }}
              >
                <polygon points={leftFace} fill={b.color} opacity={0.55} />
                <polygon points={rightFace} fill={b.color} opacity={0.8} />
                <polygon points={topFace} fill={b.color} stroke="var(--app-bg)" strokeWidth="0.5" />
                {showLabel && (
                  <text x="0" y={-H - TILE_H - 6} textAnchor="middle" fontSize="9" fill="var(--app-text)" fontFamily="var(--app-font-mono)">
                    {b.name.length > 14 ? `${b.name.slice(0, 13)}…` : b.name}
                  </text>
                )}
              </g>
            )
          })}
        </svg>
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-border px-4 py-2 text-xs text-muted">
        {LEGEND.map(([key, label]) => (
          <span key={key} className="inline-flex items-center gap-1.5">
            <span className="inline-block size-2 rounded-sm" style={{ background: SEVERITY_COLOR[key] }} />
            {label}
          </span>
        ))}
      </div>
      {hovered && (() => {
        const b = ordered.find((x) => x.key === hovered)
        if (!b) return null
        return (
          <div className="border-t border-border px-4 py-2 text-xs text-muted">
            <span className="font-mono text-text">{b.name}</span>
            {isFileMode
              ? <> · {b.security_findings || 0} finding(s) · sec {b.security_score ?? 'N/A'} · P(defect) {Math.round((b.probability || 0) * 100)}%</>
              : <> · line {b.line} · {b.lines} line(s) · {b.security_findings || 0} finding(s) · P(defect) {Math.round((b.probability || 0) * 100)}%</>}
          </div>
        )
      })()}
    </Card>
  )
}
