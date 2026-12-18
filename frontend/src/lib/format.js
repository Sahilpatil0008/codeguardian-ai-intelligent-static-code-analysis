/**
 * The one place that turns a possibly-missing number into display text.
 * Several backend fields (security_score, bug_probability, quality.score)
 * are `null` whenever a file does not parse (see pipeline.py's syntax-error
 * report) - `null * 100` is `0` in JS, not NaN, so without this helper a
 * "not computable" score silently renders as a real-looking "0%"/"0". Every
 * one of these must read as "N/A", never a number that looks real.
 */
function isRealNumber(v) {
  return typeof v === 'number' && Number.isFinite(v)
}

/** Plain number, rounded. `formatNumber(null)` -> 'N/A'. */
export function formatNumber(value, { digits = 0 } = {}) {
  if (!isRealNumber(value)) return 'N/A'
  return digits > 0 ? value.toFixed(digits) : String(Math.round(value))
}

/** `value` is a 0..1 fraction -> "NN%". `formatPercent(null)` -> 'N/A'. */
export function formatPercent(value, { digits = 0 } = {}) {
  if (!isRealNumber(value)) return 'N/A'
  return `${(value * 100).toFixed(digits)}%`
}

/** A 0-100 score with an optional suffix, e.g. formatScore(87, '/100'). */
export function formatScore(value, suffix = '') {
  if (!isRealNumber(value)) return 'N/A'
  return `${Math.round(value)}${suffix}`
}
