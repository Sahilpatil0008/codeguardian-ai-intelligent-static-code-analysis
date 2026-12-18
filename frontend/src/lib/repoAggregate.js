/**
 * Turns a repository scan payload into the same shape `ratings.js` already
 * consumes for a single-file report, so `evaluateQualityGate` /
 * `computeSecurityRating` / `computeReliabilityRating` work unmodified -
 * exactly the "same logic serves a repo-wide view with zero changes"
 * promise made when issueFilters.js/ratings.js were first built.
 */

/** Every finding across every scanned file, each tagged with its file path. */
export function flattenRepoFindings(repo) {
  const out = []
  for (const f of repo.files || []) {
    for (const finding of f.findings || []) {
      out.push({ ...finding, file: f.file, language: f.language })
    }
  }
  return out
}

/**
 * A single-file-report-shaped view of a repo scan: `summary.counts` comes
 * straight from the backend's own aggregated `findings` counts (so it
 * matches exactly what the repo header already shows), `findings` is the
 * flattened per-file list above.
 */
export function repoAsReportShape(repo) {
  const counts = repo.findings || { critical: 0, high: 0, medium: 0, low: 0, total: 0 }
  return {
    summary: { counts, risk_level: repo.risk_level, bug_probability: repo.avg_bug_probability },
    findings: flattenRepoFindings(repo),
    quality: { score: repo.avg_quality_score },
  }
}

/** Reshapes analyzed repo files into CodeCity's hotspot-block shape
 * (mode="file") - one real block per analyzed file, never a fabricated one. */
export function repoFilesToCityBlocks(repo) {
  return (repo.files || []).map((f) => ({
    name: f.file.split('/').pop(),
    key: f.file,
    path: f.file,
    security_findings: f.counts?.total || 0,
    security_risk: f.risk_level,
    security_score: f.security_score,
    probability: f.bug_probability,
    lines: 0,
  }))
}
