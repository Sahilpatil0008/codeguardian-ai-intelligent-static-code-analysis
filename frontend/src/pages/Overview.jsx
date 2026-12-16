import React, { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { LayoutDashboard, ShieldCheck, GitFork } from 'lucide-react'
import { useAppState } from '../state/AppStateContext.jsx'
import { PageHeader } from '../shell/PageHeader.jsx'
import { EmptyState } from '../components/ui/EmptyState.jsx'
import { Skeleton } from '../components/ui/Skeleton.jsx'
import { Button } from '../components/ui/Button.jsx'
import { Tooltip } from '../components/ui/Tooltip.jsx'
import { fetchModelInfo, fetchHistory } from '../api.js'
import {
  computeSecurityRating, computeReliabilityRating, computeMaintainabilityRating, isReliabilityFinding,
  evaluateQualityGate, makeGateConditions, RATING_EXPLANATIONS,
} from '../lib/ratings.js'
import { useSettings } from '../state/useSettings.js'
import { QualityGateBanner } from '../components/overview/QualityGateBanner.jsx'
import { RatingCard } from '../components/overview/RatingCard.jsx'
import { MetricCard } from '../components/overview/MetricCard.jsx'
import { SeverityBar } from '../components/overview/SeverityBar.jsx'
import { TypeDonut } from '../components/overview/TypeDonut.jsx'
import { TopRules } from '../components/overview/TopRules.jsx'
import { RiskiestFunctions } from '../components/overview/RiskiestFunctions.jsx'
import { DeltaChips } from '../components/overview/DeltaChips.jsx'

export default function Overview() {
  const { report, filename, language, loading, setJumpLine } = useAppState()
  const { settings } = useSettings()
  const navigate = useNavigate()
  const [modelInfo, setModelInfo] = useState(null)
  const [historyPair, setHistoryPair] = useState(null)

  useEffect(() => {
    fetchModelInfo().then(setModelInfo).catch(() => setModelInfo(null))
  }, [])

  useEffect(() => {
    if (!report) { setHistoryPair(null); return }
    fetchHistory(50)
      .then((items) => {
        const matching = items.filter((h) => h.name === filename)
        setHistoryPair({ current: matching[0] || null, previous: matching[1] || null })
      })
      .catch(() => setHistoryPair(null))
  }, [report, filename])

  if (loading) {
    return (
      <div className="space-y-4">
        <PageHeader title="Overview" subtitle="Analyzing…" />
        <Skeleton className="h-20 w-full" />
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-24 w-full" />)}
        </div>
        <Skeleton className="h-64 w-full" />
      </div>
    )
  }

  if (!report) {
    return (
      <EmptyState
        icon={LayoutDashboard}
        title="Nothing analysed yet"
        description="Analyze some code or scan a repository to see the quality gate, ratings and findings breakdown here."
        action={
          <div className="flex gap-2">
            <Button variant="primary" onClick={() => navigate('/analyze')}><ShieldCheck className="size-4" /> Analyze code</Button>
            <Button variant="secondary" onClick={() => navigate('/repository')}><GitFork className="size-4" /> Scan a repository</Button>
          </div>
        }
      />
    )
  }

  const s = report.summary
  const findings = report.findings || []
  const securityRating = computeSecurityRating(findings)
  const reliabilityRating = computeReliabilityRating(findings)
  const maintainabilityRating = computeMaintainabilityRating(report.quality?.score)
  const gate = evaluateQualityGate(report, makeGateConditions(settings))
  const securityCount = findings.filter((f) => f.type === 'security').length
  const bugCount = findings.filter((f) => isReliabilityFinding(f)).length
  const testMetrics = modelInfo?.metrics?.test

  return (
    <div className="space-y-5">
      <PageHeader
        title="Overview"
        subtitle={`${filename} · ${language}`}
        actions={historyPair && <DeltaChips current={historyPair.current} previous={historyPair.previous} />}
      />

      <QualityGateBanner gate={gate} />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <RatingCard
          title="Security"
          rating={securityRating}
          metricValue={securityCount}
          metricLabel={securityCount === 1 ? 'security finding' : 'security findings'}
          explanation={RATING_EXPLANATIONS.security}
        />
        <RatingCard
          title="Reliability"
          rating={reliabilityRating}
          metricValue={bugCount}
          metricLabel={bugCount === 1 ? 'bug finding' : 'bug findings'}
          explanation={RATING_EXPLANATIONS.reliability}
        />
        <RatingCard
          title="Maintainability"
          rating={maintainabilityRating}
          metricValue={report.quality?.score ?? '—'}
          metricLabel="/ 100 quality score"
          explanation={RATING_EXPLANATIONS.maintainability}
        />
      </div>

      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <Tooltip content="ML signal, not proof of a bug. See the Models page for how this model was trained and evaluated.">
          <div tabIndex={0} className="rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent">
            <MetricCard
              label="Bug probability"
              value={`${Math.round(s.bug_probability * 100)}%`}
              sub={modelInfo ? `${modelInfo.name.split(' ')[0]}${testMetrics ? ` · test AUC ${testMetrics.auc?.toFixed(2)}` : ''}` : 'ML signal, not proof of a bug'}
            />
          </div>
        </Tooltip>
        <MetricCard label="Lines analysed" value={report.metrics?.lines ?? '—'} />
        <MetricCard label="Functions analysed" value={report.hotspots?.length ?? 0} />
        <MetricCard label="Language" value={language} />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <SeverityBar counts={s.counts} />
        <TypeDonut findings={findings} />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <TopRules findings={findings} />
        <RiskiestFunctions
          hotspots={report.hotspots || []}
          onJump={(h) => { setJumpLine({ line: h.line, ts: Date.now() }); navigate('/analyze') }}
        />
      </div>
    </div>
  )
}
