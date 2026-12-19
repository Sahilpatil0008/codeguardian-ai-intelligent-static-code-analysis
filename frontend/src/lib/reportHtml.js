/**
 * Builds a self-contained, printable HTML report from REAL analysis data
 * only - every number comes from the caller's `data` object (itself built
 * from a real report/repo scan), nothing is computed or guessed here.
 * Used both for the downloadable .html file and the "Print / Save as PDF"
 * flow (a new window with this HTML, then window.print() - the standard
 * browser-native way to get a PDF without a PDF-generation dependency).
 */
function escapeHtml(s) {
  return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))
}

const SEV_COLOR = { critical: '#e5484d', high: '#f5a623', medium: '#f7c948', low: '#5ac8a8' }

export function buildReportHtml(data) {
  const {
    title, generatedAt, subtitle,
    securityScore, qualityScore, overallScore, riskLevel,
    counts = {}, findings = [],
  } = data

  const findingRows = findings.map((f) => `
    <tr>
      <td>${escapeHtml(f.file || '')}</td>
      <td><span class="sev sev-${escapeHtml(f.severity)}">${escapeHtml(f.severity)}</span></td>
      <td><code>${escapeHtml(f.rule_id)}</code></td>
      <td>${escapeHtml(f.title)}</td>
      <td>${escapeHtml(f.line ?? '')}</td>
      <td>${escapeHtml(f.cwe || '')}</td>
    </tr>`).join('')

  return `<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>${escapeHtml(title)} - CodeGuardian AI report</title>
<style>
  body { font-family: -apple-system, Segoe UI, sans-serif; color: #1a1a1a; margin: 2rem; }
  h1 { font-size: 1.4rem; margin-bottom: 0.1rem; }
  .subtitle { color: #666; font-size: 0.85rem; margin-bottom: 1.5rem; }
  .scores { display: flex; gap: 1.5rem; margin-bottom: 1.5rem; }
  .score-card { border: 1px solid #ddd; border-radius: 8px; padding: 0.75rem 1rem; min-width: 110px; }
  .score-card .label { font-size: 0.7rem; text-transform: uppercase; color: #888; }
  .score-card .value { font-size: 1.6rem; font-weight: 700; }
  table { width: 100%; border-collapse: collapse; font-size: 0.82rem; }
  th, td { text-align: left; padding: 6px 8px; border-bottom: 1px solid #eee; }
  th { background: #f6f6f6; text-transform: uppercase; font-size: 0.68rem; color: #777; }
  .sev { padding: 1px 7px; border-radius: 999px; color: #fff; font-size: 0.72rem; }
  ${Object.entries(SEV_COLOR).map(([k, c]) => `.sev-${k} { background: ${c}; }`).join('\n  ')}
  .note { margin-top: 1.5rem; font-size: 0.75rem; color: #888; }
  @media print { body { margin: 0.5in; } }
</style>
</head>
<body>
  <h1>${escapeHtml(title)}</h1>
  <div class="subtitle">${escapeHtml(subtitle)} &middot; generated ${escapeHtml(generatedAt)}</div>

  <div class="scores">
    ${securityScore != null ? `<div class="score-card"><div class="label">Security</div><div class="value">${escapeHtml(securityScore)}</div></div>` : ''}
    ${qualityScore != null ? `<div class="score-card"><div class="label">Quality</div><div class="value">${escapeHtml(qualityScore)}</div></div>` : ''}
    ${overallScore != null ? `<div class="score-card"><div class="label">Overall</div><div class="value">${escapeHtml(overallScore)}</div></div>` : ''}
    ${riskLevel ? `<div class="score-card"><div class="label">Risk level</div><div class="value">${escapeHtml(riskLevel)}</div></div>` : ''}
    <div class="score-card"><div class="label">Findings</div><div class="value">${escapeHtml(counts.total ?? findings.length)}</div></div>
  </div>

  <table>
    <thead><tr><th>File</th><th>Severity</th><th>Rule</th><th>Title</th><th>Line</th><th>CWE</th></tr></thead>
    <tbody>${findingRows || '<tr><td colspan="6">No findings.</td></tr>'}</tbody>
  </table>

  <p class="note">
    CodeGuardian AI - ML scores are a structural signal, not proof of a bug. This report reflects the
    real analysis loaded in the app at generation time - no placeholder sections, no invented findings.
  </p>
</body>
</html>`
}
