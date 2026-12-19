import React, { useMemo } from 'react'
import { computeLineDiff, collapseUnchanged } from '../lib/diff.js'

/**
 * Proper line diff (real LCS, collapses long unchanged runs) - replaces the
 * old greedy "advance until mismatch, resync forward" diff that could
 * misalign badly on repeated-looking lines and dump the rest of a file as
 * all-changed. Pass a single patch hunk's before/after text (bounded), not
 * a whole file - this is O(n*m).
 */
export function DiffView({ before, after, startLine = 1 }) {
  const rows = useMemo(() => {
    const ops = collapseUnchanged(computeLineDiff(before, after), 3)
    let beforeLn = startLine
    let afterLn = startLine
    return ops.map((op, idx) => {
      if (op.type === 'context') {
        beforeLn += op.count; afterLn += op.count
        return { key: idx, type: 'context', label: `⋯ ${op.count} unchanged line(s) ⋯` }
      }
      if (op.type === 'same') {
        const row = { key: idx, type: 'same', ln: beforeLn, text: op.text }
        beforeLn++; afterLn++
        return row
      }
      if (op.type === 'del') {
        const row = { key: idx, type: 'del', ln: beforeLn, text: op.text }
        beforeLn++
        return row
      }
      const row = { key: idx, type: 'add', ln: afterLn, text: op.text }
      afterLn++
      return row
    })
  }, [before, after, startLine])

  return (
    <pre className="diff-view diff-view-v2">
      {rows.map((r) => {
        if (r.type === 'context') {
          return <div key={r.key} className="diff-row diff-ctx">{r.label}</div>
        }
        const sign = r.type === 'add' ? '+' : r.type === 'del' ? '-' : ' '
        return (
          <div key={r.key} className={`diff-row diff-${r.type}`}>
            <span className="diff-ln">{r.ln}</span>
            <span className="diff-sign">{sign}</span>
            <span className="diff-txt">{r.text}</span>
          </div>
        )
      })}
    </pre>
  )
}
