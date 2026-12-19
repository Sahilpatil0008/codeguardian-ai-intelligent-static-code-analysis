import React from 'react'
import { FileText } from 'lucide-react'
import { useAppState } from '../state/AppStateContext.jsx'
import { PageHeader } from '../shell/PageHeader.jsx'
import { Card, CardHeader, CardBody } from '../components/ui/Card.jsx'
import { Button } from '../components/ui/Button.jsx'
import { EmptyState } from '../components/ui/EmptyState.jsx'
import { downloadBlob } from '../lib/download.js'
import { buildReportHtml } from '../lib/reportHtml.js'
import { flattenRepoFindings } from '../lib/repoAggregate.js'

function openPrintable(html) {
  const w = window.open('', '_blank')
  if (!w) return   // popup blocked - the download/JSON buttons still work
  w.document.write(html)
  w.document.close()
  w.focus()
  setTimeout(() => w.print(), 300)
}

/**
 * Export the CURRENT analysis or repo scan - real data only, no new
 * analysis logic. JSON export is the raw report object already in memory;
 * the HTML/PDF report is built from the exact same data by
 * lib/reportHtml.js, then handed to the browser's own print dialog
 * ("Save as PDF" is a print-destination choice, not a PDF library here).
 */
export default function Reports() {
  const { report, filename, repoReport } = useAppState()
  const isRepoMode = !report && !!repoReport

  if (!report && !repoReport) {
    return (
      <div className="space-y-5">
        <PageHeader title="Reports" subtitle="Export the current analysis or repository scan - JSON or a printable HTML/PDF report." />
        <EmptyState icon={FileText} title="Nothing to export yet" description="Analyze a file or scan a repository first." />
      </div>
    )
  }

  const reportData = isRepoMode
    ? {
        title: repoReport.repository || 'Repository scan',
        subtitle: `Repository scan - ${repoReport.files_scanned ?? repoReport.files?.length ?? 0} file(s)`,
        generatedAt: new Date().toLocaleString(),
        securityScore: repoReport.avg_security_score,
        qualityScore: repoReport.avg_quality_score,
        overallScore: undefined,
        riskLevel: repoReport.risk_level,
        counts: repoReport.findings || {},
        findings: flattenRepoFindings(repoReport),
      }
    : {
        title: filename,
        subtitle: 'Single-file analysis',
        generatedAt: new Date().toLocaleString(),
        securityScore: report.summary?.security_score,
        qualityScore: report.quality?.score,
        overallScore: report.risk?.overall_score,
        riskLevel: report.summary?.risk_level,
        counts: report.summary?.counts || {},
        findings: (report.findings || []).map((f) => ({ ...f, file: filename })),
      }

  const rawJson = isRepoMode ? repoReport : report
  const baseName = (isRepoMode ? (repoReport.repository || 'repository') : filename).replace(/[\/\\]/g, '_')

  return (
    <div className="space-y-5">
      <PageHeader
        title="Reports"
        subtitle={isRepoMode ? `Export the current repository scan (${reportData.title}).` : `Export the current analysis of ${filename}.`}
      />

      <Card>
        <CardHeader title="Export" subtitle="Both exports reflect exactly what's loaded right now - no placeholder sections." />
        <CardBody className="flex flex-wrap gap-3">
          <Button variant="secondary" onClick={() => downloadBlob(`${baseName}.json`, JSON.stringify(rawJson, null, 2))}>
            ⬇ Download JSON
          </Button>
          <Button variant="secondary" onClick={() => downloadBlob(`${baseName}-report.html`, buildReportHtml(reportData), 'text/html')}>
            ⬇ Download HTML report
          </Button>
          <Button variant="primary" onClick={() => openPrintable(buildReportHtml(reportData))}>
            🖨 Print / Save as PDF
          </Button>
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Preview" subtitle="What the HTML/PDF report contains" />
        <CardBody className="grid grid-cols-2 gap-4 sm:grid-cols-5">
          {[
            ['Security', reportData.securityScore],
            ['Quality', reportData.qualityScore],
            ['Overall', reportData.overallScore],
            ['Risk level', reportData.riskLevel],
            ['Findings', reportData.counts.total ?? reportData.findings.length],
          ].map(([label, value]) => (
            <div key={label}>
              <div className="text-xs uppercase tracking-wide text-dim">{label}</div>
              <div className="mt-1 text-xl font-bold tabular-nums text-text">{value ?? '—'}</div>
            </div>
          ))}
        </CardBody>
      </Card>
    </div>
  )
}
