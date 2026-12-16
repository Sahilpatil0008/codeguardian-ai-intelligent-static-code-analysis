import { flattenRepoFindings } from './repoAggregate.js'

function keyOf(f) {
  return `${f.file}:${f.rule_id}:${f.line}`
}

/**
 * Diffs two repo scans (same shape as the live scan payload) by finding
 * identity (file + rule_id + line). Returns the findings that are new,
 * fixed (present before, gone now) and unchanged, plus the headline score
 * deltas - everything here is derived only from the two real scan payloads,
 * no fabricated trend line.
 */
export function compareRepoScans(current, previous) {
  const currentFindings = flattenRepoFindings(current)
  const previousFindings = flattenRepoFindings(previous)
  const currentKeys = new Map(currentFindings.map((f) => [keyOf(f), f]))
  const previousKeys = new Map(previousFindings.map((f) => [keyOf(f), f]))

  const added = currentFindings.filter((f) => !previousKeys.has(keyOf(f)))
  const fixed = previousFindings.filter((f) => !currentKeys.has(keyOf(f)))
  const unchanged = currentFindings.filter((f) => previousKeys.has(keyOf(f)))

  return {
    added,
    fixed,
    unchanged,
    deltas: {
      security: (current.avg_security_score ?? 0) - (previous.avg_security_score ?? 0),
      quality: (current.avg_quality_score ?? 0) - (previous.avg_quality_score ?? 0),
      findings: (current.findings?.total ?? 0) - (previous.findings?.total ?? 0),
    },
  }
}
