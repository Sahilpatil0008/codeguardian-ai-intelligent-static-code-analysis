import React from 'react'
import { Card, CardBody } from '../ui/Card.jsx'
import { Badge } from '../ui/Badge.jsx'
import { Table, THead, TRow, TH, TD } from '../ui/Table.jsx'

/**
 * CodeRabbit-style walkthrough: a short structured summary built only from
 * real fields already on `report` (metrics, summary, hotspots) - no prose
 * is generated beyond simple templating over those numbers.
 */
export function WalkthroughPanel({ report, filename }) {
  const s = report.summary
  const top = (report.hotspots || [])[0]
  const mix = ['critical', 'high', 'medium', 'low'].filter((k) => s.counts[k]).map((k) => `${s.counts[k]} ${k}`).join(', ')

  return (
    <Card>
      <CardBody>
        <p className="text-sm text-text">
          Analysed <b>{report.metrics?.lines ?? '—'}</b> lines of <b className="capitalize">{report.language}</b> across{' '}
          <b>{report.hotspots?.length ?? 0}</b> function(s), flagging <b>{s.counts.total}</b> finding(s)
          {mix ? <> ({mix})</> : ''}.
          {top && (
            <> Highest-risk function: <code className="rounded bg-panel-2 px-1 py-0.5 font-mono text-xs">{top.name}</code> at line {top.line}
              {' '}(ML probability {Math.round(top.probability * 100)}%, {top.security_findings > 0 ? `${top.security_findings} security finding(s)` : 'no security findings'}).</>
          )}
        </p>

        <div className="mt-3 overflow-hidden rounded-md border border-border">
          <Table>
            <THead>
              <TRow><TH>File</TH><TH className="text-right">Findings</TH><TH>Risk</TH></TRow>
            </THead>
            <tbody>
              <TRow>
                <TD className="font-mono">{filename}</TD>
                <TD className="text-right tabular-nums">{s.counts.total}</TD>
                <TD><Badge tone={s.risk_level === 'CRITICAL' || s.risk_level === 'HIGH' ? 'danger' : s.risk_level === 'MEDIUM' ? 'warning' : 'success'}>{s.risk_level}</Badge></TD>
              </TRow>
            </tbody>
          </Table>
        </div>
      </CardBody>
    </Card>
  )
}
