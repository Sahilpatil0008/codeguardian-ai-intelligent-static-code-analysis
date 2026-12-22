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

/**
 * Recomputes the repo-level aggregates (languages, averages, findings
 * totals, risk level) from a list of per-file entries - a JS mirror of the
 * backend's `aggregate_file_entries` (github_scan.py) so a client-side
 * per-file update (on-demand analyze, apply-fix) and a server-side
 * recompute (retry-failed, repo-wide fix-all) always agree on the formula.
 * None scores (unparseable files) are excluded from averages rather than
 * treated as a real 0, same rule as the backend.
 */
export function aggregateFileEntries(filesList) {
  const n = filesList.length
  const totalFindings = { critical: 0, high: 0, medium: 0, low: 0, total: 0 }
  const probs = [], scores = [], qualityScores = []
  const langCounts = {}
  for (const f of filesList) {
    const c = f.counts || {}
    for (const k of Object.keys(totalFindings)) totalFindings[k] += c[k] || 0
    if (f.security_score != null) scores.push(f.security_score)
    if (f.bug_probability != null) probs.push(f.bug_probability)
    if (f.quality != null) qualityScores.push(f.quality)
    if (f.language) langCounts[f.language] = (langCounts[f.language] || 0) + 1
  }
  const avg = (arr) => arr.reduce((a, b) => a + b, 0) / arr.length
  const languages = {}
  if (n) {
    for (const [lang, count] of Object.entries(langCounts).sort((a, b) => b[1] - a[1])) {
      languages[lang] = Math.round((count / n) * 100) / 100
    }
  }
  return {
    files_scanned: n,
    languages,
    avg_bug_probability: probs.length ? Math.round(avg(probs) * 1000) / 1000 : 0.0,
    avg_security_score: scores.length ? Math.round(avg(scores)) : 100,
    avg_quality_score: qualityScores.length ? Math.round(avg(qualityScores)) : 100,
    findings: totalFindings,
    risk_level: totalFindings.critical > 0 ? 'CRITICAL'
      : totalFindings.high > 0 ? 'HIGH'
      : totalFindings.medium > 0 ? 'MEDIUM' : 'LOW',
  }
}

/**
 * Folds one freshly re-analyzed file (on-demand analyze, or a verified
 * apply-fix) into a repo-scan object and recomputes every aggregate the
 * dashboard reads, so the repository-level score/severity totals/coverage
 * reflect the new per-file state immediately - no manual rescan needed.
 * `patch` carries the same field names `aggregate_file_entries` reads
 * (counts, security_score, bug_probability, quality, language, findings).
 */
export function mergeFileIntoRepo(repo, filePath, patch) {
  return mergeManyFilesIntoRepo(repo, { [filePath]: patch })
}

/**
 * Same as `mergeFileIntoRepo`, but folds patches for several files into the
 * repo in one pass (one aggregate recompute, not N) - what "Re-analyze
 * repository" uses after re-running analysis on every file with pending,
 * unreconciled local edits (fixes applied in this session that a prior
 * on-demand analyze never successfully folded in, e.g. because that call
 * failed).
 */
export function mergeManyFilesIntoRepo(repo, patchesByPath) {
  const files = repo.files || []
  const byPath = new Map(files.map((f) => [f.file, f]))
  for (const [filePath, patch] of Object.entries(patchesByPath)) {
    const existing = byPath.get(filePath)
    byPath.set(filePath, existing ? { ...existing, ...patch, file: filePath } : { file: filePath, ...patch })
  }
  const nextFiles = [...byPath.values()]
  return { ...repo, files: nextFiles, ...aggregateFileEntries(nextFiles) }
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
