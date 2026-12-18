import React, { useMemo, useState } from 'react'
import { ArrowUpDown } from 'lucide-react'
import { Card, CardHeader } from '../ui/Card.jsx'
import { Table, THead, TRow, TH, TD } from '../ui/Table.jsx'
import { Badge } from '../ui/Badge.jsx'
import { formatScore } from '../../lib/format.js'

const RISK_TONE = { CRITICAL: 'danger', HIGH: 'danger', MEDIUM: 'warning', LOW: 'success', NONE: 'neutral' }
const SORTERS = {
  findings: (a, b) => (b.counts?.total ?? 0) - (a.counts?.total ?? 0),
  security: (a, b) => (a.security_score ?? 100) - (b.security_score ?? 100),
  file: (a, b) => a.file.localeCompare(b.file),
}

/** Sortable table of every file with at least one finding. */
export function RiskyFilesTable({ files, onOpen }) {
  const [sortBy, setSortBy] = useState('findings')
  const risky = useMemo(
    () => (files || []).filter((f) => (f.counts?.total ?? 0) > 0).sort(SORTERS[sortBy]),
    [files, sortBy]
  )

  const SortHeader = ({ id, children, className }) => (
    <TH className={className}>
      <button
        type="button"
        onClick={() => setSortBy(id)}
        className={`inline-flex items-center gap-1 ${sortBy === id ? 'text-text' : ''}`}
      >
        {children} <ArrowUpDown className="size-3" />
      </button>
    </TH>
  )

  if (risky.length === 0) {
    return (
      <Card>
        <CardHeader title="Top risky files" />
        <p className="px-4 pb-4 text-sm text-muted">No files with findings.</p>
      </Card>
    )
  }

  return (
    <Card>
      <CardHeader title="Top risky files" subtitle={`${risky.length} of ${files.length} file(s)`} />
      <div className="overflow-hidden">
        <Table>
          <THead>
            <TRow>
              <SortHeader id="file">File</SortHeader>
              <SortHeader id="findings" className="text-right">Findings</SortHeader>
              <SortHeader id="security" className="text-right">Security</SortHeader>
              <TH>Risk</TH>
            </TRow>
          </THead>
          <tbody>
            {risky.slice(0, 15).map((f) => (
              <TRow key={f.file} className="cursor-pointer" onClick={() => onOpen?.(f)}>
                <TD className="font-mono text-accent">{f.file}</TD>
                <TD className="text-right tabular-nums">{f.counts?.total ?? 0}</TD>
                <TD className="text-right tabular-nums">{formatScore(f.security_score)}</TD>
                <TD><Badge tone={RISK_TONE[f.risk_level] || 'neutral'}>{f.risk_level}</Badge></TD>
              </TRow>
            ))}
          </tbody>
        </Table>
      </div>
    </Card>
  )
}
