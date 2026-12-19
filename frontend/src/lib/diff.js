/**
 * Real line diff (DP-based LCS, not the old greedy resync heuristic that
 * could badly misalign on repeated-looking lines) with long unchanged runs
 * collapsed - callers should diff a single patch hunk's before/after text
 * (bounded, see patch_model.py's MAX_CONTEXT_LINES on the backend), never a
 * whole large file, since this is O(n*m).
 */

/** [{type:'same'|'add'|'del', text}] in document order. */
export function computeLineDiff(beforeText, afterText) {
  const a = (beforeText ?? '').split('\n')
  const b = (afterText ?? '').split('\n')
  const n = a.length, m = b.length
  const dp = Array.from({ length: n + 1 }, () => new Array(m + 1).fill(0))
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1])
    }
  }
  const ops = []
  let i = 0, j = 0
  while (i < n && j < m) {
    if (a[i] === b[j]) { ops.push({ type: 'same', text: a[i] }); i++; j++ }
    else if (dp[i + 1][j] >= dp[i][j + 1]) { ops.push({ type: 'del', text: a[i] }); i++ }
    else { ops.push({ type: 'add', text: b[j] }); j++ }
  }
  while (i < n) { ops.push({ type: 'del', text: a[i] }); i++ }
  while (j < m) { ops.push({ type: 'add', text: b[j] }); j++ }
  return ops
}

/** Collapses interior unchanged runs longer than 2*keep into one
 * {type:'context', count} marker (keeping `keep` lines of context on each
 * side of every change) - a large hunk's diff stays readable instead of a
 * wall of identical lines. */
export function collapseUnchanged(ops, keep = 3) {
  const out = []
  let i = 0
  while (i < ops.length) {
    if (ops[i].type !== 'same') { out.push(ops[i]); i++; continue }
    let j = i
    while (j < ops.length && ops[j].type === 'same') j++
    const runLen = j - i
    const atStart = i === 0
    const atEnd = j === ops.length
    if (runLen <= keep * (atStart || atEnd ? 1 : 2)) {
      for (let k = i; k < j; k++) out.push(ops[k])
    } else {
      const headKeep = atStart ? 0 : keep
      const tailKeep = atEnd ? 0 : keep
      for (let k = i; k < i + headKeep; k++) out.push(ops[k])
      out.push({ type: 'context', count: runLen - headKeep - tailKeep })
      for (let k = j - tailKeep; k < j; k++) out.push(ops[k])
    }
    i = j
  }
  return out
}

/** Unified-diff-style text (for "Download patch (.diff)") from a single hunk. */
export function unifiedDiffText(filename, beforeText, afterText, startLine = 1) {
  const ops = computeLineDiff(beforeText, afterText)
  const before = (beforeText ?? '').split('\n')
  const after = (afterText ?? '').split('\n')
  const header = [
    `--- a/${filename}`,
    `+++ b/${filename}`,
    `@@ -${startLine},${before.length} +${startLine},${after.length} @@`,
  ]
  const body = ops.map((op) => (op.type === 'same' ? ' ' : op.type === 'del' ? '-' : '+') + op.text)
  return [...header, ...body].join('\n') + '\n'
}
