/**
 * Pure fix-status derivation for the Fix Center (Phase 9). Reuses exactly
 * the data Phase 4's real patch pipeline already produces - the fixable
 * rule-id registry from GET /api/fix/coverage, and the session's own
 * fixAttempts log (AppStateContext) - never guesses or calls the real
 * generate-fix pipeline just to label a row.
 *
 * Five honest states:
 *   no-fix   - this rule has no deterministic fix generator at all
 *   candidate - a fix generator exists, nothing attempted yet
 *   verified  - a fix was generated and PASSED verification, not applied
 *   applied   - a fix was generated, verified, and applied
 *   stale     - the current code has changed since this finding's report
 *               was generated, so any fix-attempt data below is for an
 *               out-of-date version of the file
 */
export function findingKey(f) {
  return `${f.rule_id}:${f.line}`
}

export function latestAttemptFor(finding, fixAttempts) {
  const key = findingKey(finding)
  const matches = (fixAttempts || []).filter((a) => `${a.rule_id}:${a.line}` === key)
  return matches.length ? matches[matches.length - 1] : null
}

export function deriveFixStatus(finding, fixAttempts, fixableRuleIds, isStale) {
  if (isStale) return 'stale'
  const attempt = latestAttemptFor(finding, fixAttempts)
  const isFixable = (fixableRuleIds || []).includes(finding.rule_id)
  if (attempt) {
    if (attempt.applied) return 'applied'
    if (attempt.fixStatus === 'VERIFIED' || attempt.fixStatus === 'VERIFIED_WITH_WARNINGS') return 'verified'
    // a REJECTED_BY_USER (manual reject) or a REJECTED verification result both mean
    // the one real attempt for this exact finding didn't end in a usable patch
    return 'no-fix'
  }
  return isFixable ? 'candidate' : 'no-fix'
}

export const STATUS_META = {
  'no-fix':   { label: 'No fix available', tone: 'neutral' },
  candidate:  { label: 'Candidate', tone: 'info' },
  verified:   { label: 'Verified', tone: 'success' },
  applied:    { label: 'Applied', tone: 'accent' },
  stale:      { label: 'Stale', tone: 'warning' },
}
