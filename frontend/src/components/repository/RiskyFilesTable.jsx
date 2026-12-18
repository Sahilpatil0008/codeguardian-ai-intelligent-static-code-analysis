import React, { useMemo } from 'react'
import { Card, CardHeader } from '../ui/Card.jsx'
import { DataTable } from '../ui/DataTable.jsx'
import { Badge } from '../ui/Badge.jsx'
import { formatScore } from '../../lib/format.js'

const RISK_TONE = { CRITICAL: 'danger', HIGH: 'danger', MEDIUM: 'warning', LOW: 'success', NONE: 'neutral' }

const columns = [
  { key: 'file', label: 'File', sortable: true, mono: true, accent: true },
  { key: 'findings', label: 'Findings', sortable: true, align: 'right', sortValue: (f) => f.counts?.total ?? 0, render: (f) => f.counts?.total ?? 0 },
  { key: 'security_score', label: 'Security', sortable: true, align: 'right', render: (f) => formatScore(f.security_score) },
  { key: 'risk_level', label: 'Risk', sortable: true, render: (f) => <Badge tone={RISK_TONE[f.risk_level] || 'neutral'}>{f.risk_level}</Badge> },
]

/** Sortable table of every file with at least one finding. */
export function RiskyFilesTable({ files, onOpen }) {
  const risky = useMemo(() => (files || []).filter((f) => (f.counts?.total ?? 0) > 0), [files])

  return (
    <Card>
      <CardHeader title="Top risky files" subtitle={`${risky.length} of ${files.length} file(s)`} />
      <DataTable
        columns={columns}
        rows={risky}
        rowKey={(f) => f.file}
        defaultSort={{ key: 'findings', dir: 'desc' }}
        pageSize={15}
        onRowClick={onOpen}
        emptyTitle="No files with findings"
      />
    </Card>
  )
}
