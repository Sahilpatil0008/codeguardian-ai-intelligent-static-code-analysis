import React from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowLeft, GitCompare } from 'lucide-react'
import { useAppState } from '../state/AppStateContext.jsx'
import { PageHeader } from '../shell/PageHeader.jsx'
import { Button } from '../components/ui/Button.jsx'
import { SeverityBadge } from '../components/ui/Badge.jsx'
import { Card, CardBody } from '../components/ui/Card.jsx'
import { EmptyState } from '../components/ui/EmptyState.jsx'
import FixPanel from '../components/FixPanel.jsx'

/**
 * A dedicated, full-width view for reviewing ONE patch before Accept/Reject
 * - separate from the compact inline panel embedded in Issues' detail pane
 * and the Analyze page's finding cards, but built on the exact same
 * FixPanel component (same generate/verify/diff/accept pipeline, same
 * DiffView renderer) - no new fix logic, just more room to actually read
 * a diff before deciding.
 */
export default function DiffReview() {
  const navigate = useNavigate()
  const {
    activeFinding, code, filename, setCode, setActiveSample,
    runAnalysisWith, recordFixAttempt, isStale,
  } = useAppState()

  if (!activeFinding) {
    return (
      <div className="space-y-5">
        <PageHeader title="Diff Review" subtitle="Review one finding's patch, full-width, before deciding." />
        <EmptyState
          icon={GitCompare}
          title="No finding selected"
          description="Select a finding on the Issues or Fix Center page first - Diff Review always works on whichever finding is currently selected."
          action={<Button variant="secondary" onClick={() => navigate('/issues')}>Go to Issues</Button>}
        />
      </div>
    )
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Diff Review"
        subtitle={`${filename} - line ${activeFinding.line}`}
        actions={<Button variant="secondary" size="sm" onClick={() => navigate('/issues')}><ArrowLeft className="size-4" /> Back to Issues</Button>}
      />

      {isStale && (
        <div className="rounded-md border border-medium/30 bg-medium/10 px-3 py-2 text-sm text-medium">
          The editor has changed since this finding was found - re-analyze before generating a fix, or the patch may target stale line numbers.
        </div>
      )}

      <Card>
        <CardBody className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <SeverityBadge severity={activeFinding.severity} />
            <span className="font-mono text-xs text-dim">{activeFinding.rule_id}</span>
            {activeFinding.cwe && <span className="font-mono text-xs text-dim">{activeFinding.cwe}</span>}
          </div>
          <h2 className="text-base font-semibold text-text">{activeFinding.title}</h2>
          <p className="text-sm text-muted">{activeFinding.explanation}</p>
        </CardBody>
      </Card>

      <FixPanel
        finding={activeFinding}
        code={code}
        filename={filename}
        onApply={(fixed) => { setCode(fixed); setActiveSample(null); runAnalysisWith(fixed) }}
        onAttempt={recordFixAttempt}
        onRevert={(prev) => { setCode(prev); setActiveSample(null); runAnalysisWith(prev) }}
      />
    </div>
  )
}
