import React, { useState } from 'react'
import { Card, CardHeader } from '../ui/Card.jsx'
import { DataTable } from '../ui/DataTable.jsx'
import { SeverityDot } from '../ui/SeverityDot.jsx'
import { CheckCircle2 } from 'lucide-react'

const TYPE_LABEL = { security: 'Vulnerability', bug: 'Bug', quality: 'Smell', correctness: 'Bug', performance: 'Smell' }
const SEV_RANK = { critical: 4, high: 3, medium: 2, low: 1 }

/**
 * Dense issues table (SPEC_UI_V2): severity dot, mono rule id, message,
 * clickable path:line, type tag, confidence. Built on the shared
 * DataTable, which already provides sorting, pagination and J/K/Enter/?
 * keyboard navigation.
 */
export function IssuesTable({ findings = [], filename, onOpen }) {
  const [showHelp, setShowHelp] = useState(false)

  const columns = [
    { key: 'severity', label: '', width: 28, sortable: true, sortValue: (f) => SEV_RANK[f.severity] || 0, render: (f) => <SeverityDot severity={f.severity} /> },
    { key: 'rule_id', label: 'Rule', sortable: true, mono: true },
    { key: 'title', label: 'Message', sortable: true },
    { key: 'line', label: 'Location', sortable: true, mono: true, accent: true, render: (f) => `${filename}:${f.line}` },
    { key: 'type', label: 'Type', sortable: true, render: (f) => <span className="rounded border border-border-lite px-1.5 py-0.5 text-[10px] uppercase tracking-wide text-dim">{TYPE_LABEL[f.type] || f.type}</span> },
    { key: 'confidence', label: 'Confidence', sortable: true, align: 'right', render: (f) => `${Math.round((f.confidence || 0) * 100)}%` },
  ]

  return (
    <Card>
      <CardHeader
        title="Issues"
        subtitle={`${findings.length} finding(s) - J/K to move, Enter to open, ? for shortcuts`}
        actions={
          <button className="text-xs text-dim hover:text-text" onClick={() => setShowHelp((v) => !v)} aria-label="Toggle keyboard shortcuts">?</button>
        }
      />
      {showHelp && (
        <div className="border-b border-border bg-panel-2 px-4 py-2 text-xs text-muted">
          <b className="text-text">J</b>/<b className="text-text">K</b> move selection ·{' '}
          <b className="text-text">Enter</b> open in editor · <b className="text-text">?</b> toggle this hint
        </div>
      )}
      <DataTable
        columns={columns}
        rows={findings}
        rowKey={(f) => f.id || `${f.rule_id}:${f.line}`}
        defaultSort={{ key: 'severity', dir: 'desc' }}
        pageSize={15}
        onRowClick={onOpen}
        emptyIcon={CheckCircle2}
        emptyTitle="No issues found"
        emptyDescription="This file has no findings from the current analysis."
      />
    </Card>
  )
}
