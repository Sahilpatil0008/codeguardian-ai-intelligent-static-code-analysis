/**
 * SonarQube-style A-E ratings and the quality gate, computed entirely in the
 * frontend from real analysis data (findings, quality score, risk level).
 * These are a presentation layer on top of the backend's own numbers - they
 * are NOT the same as the backend's internal `summary.grade` / `quality.grade`
 * fields, which use different bands for a different purpose. Every rule
 * here is deliberately simple and documented so a tooltip can show it
 * verbatim; change the bands here (and in the matching test file) if the
 * rule ever changes - never let the UI and the tooltip text drift apart.
 */

const SEVERITY_RANK = { low: 1, medium: 2, high: 3, critical: 4 }
const RATING_ORDER = ['A', 'B', 'C', 'D', 'E']

function worstSeverity(findings) {
  let worst = null
  for (const f of findings) {
    if (worst == null || SEVERITY_RANK[f.severity] > SEVERITY_RANK[worst]) worst = f.severity
  }
  return worst
}

const SEVERITY_TO_RATING = { critical: 'E', high: 'D', medium: 'C', low: 'B' }

/** none -> A, low -> B, medium -> C, high -> D, critical -> E. */
function ratingFromWorstSeverity(findings) {
  const worst = worstSeverity(findings)
  return worst ? SEVERITY_TO_RATING[worst] : 'A'
}

/**
 * The backend's rule files use five distinct `type` strings, not three:
 * security, bug, quality, correctness, performance (security_rules.py,
 * rules_c.py, rules_js.py use security/bug/quality; rules_correctness.py
 * alone adds correctness/performance). `correctness` findings (e.g. "use of
 * an undefined variable - NameError when this code runs") are exactly the
 * kind of thing a Reliability rating should reflect, so both types count -
 * matching only 'bug' silently hid every correctness finding behind a false
 * "A, 0 findings" rating, caught by scanning a real repository that had
 * zero security findings but real correctness ones.
 */
const RELIABILITY_TYPES = ['bug', 'correctness']

/** Security rating: highest severity among `type === 'security'` findings. */
export function computeSecurityRating(findings = []) {
  return ratingFromWorstSeverity(findings.filter((f) => f.type === 'security'))
}

/** Reliability rating: highest severity among bug/correctness findings. */
export function computeReliabilityRating(findings = []) {
  return ratingFromWorstSeverity(findings.filter((f) => RELIABILITY_TYPES.includes(f.type)))
}

/** Same classification computeReliabilityRating uses, exported so callers can count consistently (e.g. "N bug findings" next to the rating). */
export function isReliabilityFinding(f) {
  return RELIABILITY_TYPES.includes(f.type)
}

/** Maintainability rating: bands over the backend's 0-100 quality score. */
export function computeMaintainabilityRating(qualityScore) {
  if (qualityScore == null || Number.isNaN(qualityScore)) return 'E'
  if (qualityScore >= 90) return 'A'
  if (qualityScore >= 80) return 'B'
  if (qualityScore >= 70) return 'C'
  if (qualityScore >= 50) return 'D'
  return 'E'
}

/** Bug risk rating: bands over the XGBoost bug_probability (0..1). Null
 * (file does not parse, Phase 1) has no rating - caller must handle that
 * before calling this, never pass null/NaN here. */
export function computeBugRiskRating(bugProbability) {
  if (typeof bugProbability !== 'number' || Number.isNaN(bugProbability)) return null
  if (bugProbability < 0.2) return 'A'
  if (bugProbability < 0.4) return 'B'
  if (bugProbability < 0.6) return 'C'
  if (bugProbability < 0.8) return 'D'
  return 'E'
}

/** Hotspots-reviewed %: findings with at least one recorded fix attempt
 * this session (generated, applied or rejected) out of total findings -
 * real session data, never invented. Returns null with no findings at all
 * (nothing to review, not "0% reviewed"). */
export function computeHotspotsReviewedPct(findings = [], fixAttempts = []) {
  if (!findings.length) return null
  const reviewed = new Set(fixAttempts.map((a) => `${a.rule_id}:${a.line}`))
  const n = findings.filter((f) => reviewed.has(`${f.rule_id}:${f.line}`)).length
  return Math.round((n / findings.length) * 100)
}

/** Higher reviewed % -> better rating (A = fully reviewed), same bands SonarQube uses. */
export function computeHotspotsReviewedRating(pct) {
  if (typeof pct !== 'number' || Number.isNaN(pct)) return null
  if (pct >= 90) return 'A'
  if (pct >= 70) return 'B'
  if (pct >= 50) return 'C'
  if (pct >= 20) return 'D'
  return 'E'
}

export const RATING_EXPLANATIONS = {
  security: 'Highest severity among security findings: none → A, low → B, medium → C, high → D, critical → E.',
  reliability: 'Highest severity among bug findings: none → A, low → B, medium → C, high → D, critical → E.',
  maintainability: 'From the quality score out of 100: ≥90 → A, ≥80 → B, ≥70 → C, ≥50 → D, else → E.',
  bugRisk: 'From the ML defect probability: <20% → A, <40% → B, <60% → C, <80% → D, else → E. Signal, not proof of a bug.',
  hotspotsReviewed: '% of findings with a recorded fix attempt (generated, applied or rejected) this session: ≥90% → A, ≥70% → B, ≥50% → C, ≥20% → D, else → E.',
}

function ratingAtLeast(rating, floor) {
  return RATING_ORDER.indexOf(rating) <= RATING_ORDER.indexOf(floor)
}

/**
 * Default quality-gate conditions. Each `evaluate(ctx)` reads only from the
 * context built in `evaluateQualityGate` below, so a caller can override
 * the condition list (e.g. from Settings in a later phase) without touching
 * this file.
 */
export const DEFAULT_GATE_CONDITIONS = [
  {
    id: 'no-critical-findings',
    label: 'No critical findings',
    evaluate: (ctx) => {
      const n = ctx.counts.critical ?? 0
      return { passed: n === 0, actual: String(n), threshold: '0' }
    },
  },
  {
    id: 'security-rating',
    label: 'Security rating is C or better',
    evaluate: (ctx) => ({
      passed: ratingAtLeast(ctx.securityRating, 'C'),
      actual: ctx.securityRating,
      threshold: 'C',
    }),
  },
  {
    id: 'ml-risk-not-critical',
    label: 'ML risk level is not CRITICAL',
    evaluate: (ctx) => ({
      passed: ctx.riskLevel !== 'CRITICAL',
      actual: ctx.riskLevel ?? 'UNKNOWN',
      threshold: 'not CRITICAL',
    }),
  },
]

/**
 * Builds a gate-conditions list with user-configurable thresholds (Settings
 * page), falling back to the same defaults as DEFAULT_GATE_CONDITIONS when
 * not overridden. The ML-risk condition is intentionally not parameterized -
 * "not CRITICAL" is the one fixed floor, not a number someone would tune.
 */
export function makeGateConditions({ maxCritical = 0, minSecurityRating = 'C' } = {}) {
  return [
    {
      id: 'no-critical-findings',
      label: maxCritical === 0 ? 'No critical findings' : `At most ${maxCritical} critical finding(s)`,
      evaluate: (ctx) => {
        const n = ctx.counts.critical ?? 0
        return { passed: n <= maxCritical, actual: String(n), threshold: String(maxCritical) }
      },
    },
    {
      id: 'security-rating',
      label: `Security rating is ${minSecurityRating} or better`,
      evaluate: (ctx) => ({
        passed: ratingAtLeast(ctx.securityRating, minSecurityRating),
        actual: ctx.securityRating,
        threshold: minSecurityRating,
      }),
    },
    DEFAULT_GATE_CONDITIONS[2],
  ]
}

/**
 * Evaluates the quality gate for one analysis report. Returns
 * { passed, conditions: [{ id, label, passed, actual, threshold }] } so the
 * banner can show exactly which condition failed, per SonarQube convention.
 */
export function evaluateQualityGate(report, conditions = DEFAULT_GATE_CONDITIONS) {
  const findings = report?.findings || []
  const ctx = {
    counts: report?.summary?.counts || {},
    riskLevel: report?.summary?.risk_level,
    securityRating: computeSecurityRating(findings),
  }
  const results = conditions.map((c) => ({ id: c.id, label: c.label, ...c.evaluate(ctx) }))
  return { passed: results.every((r) => r.passed), conditions: results }
}
