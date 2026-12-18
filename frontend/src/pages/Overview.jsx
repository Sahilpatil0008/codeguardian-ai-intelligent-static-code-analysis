import React, { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ShieldCheck, GitFork, History as HistoryIcon } from 'lucide-react'
import { useAppState } from '../state/AppStateContext.jsx'
import { PageHeader } from '../shell/PageHeader.jsx'
import { EmptyState } from '../components/ui/EmptyState.jsx'
import { Logo } from '../components/ui/Logo.jsx'
import { Skeleton } from '../components/ui/Skeleton.jsx'
import { Button } from '../components/ui/Button.jsx'
import { Tooltip } from '../components/ui/Tooltip.jsx'
import { fetchModelInfo, fetchHistory } from '../api.js'
import {
  computeSecurityRating, computeReliabilityRating, computeMaintainabilityRating, isReliabilityFinding,
  computeBugRiskRating, computeHotspotsReviewedPct, computeHotspotsReviewedRating,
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
import { CodeCity } from '../components/overview/CodeCity.jsx'
import { FindingsOverTime } from '../components/overview/FindingsOverTime.jsx'
import { IssuesTable } from '../components/overview/IssuesTable.jsx'

export default function Overview() {
  const { report, filename, language, loading, setJumpLine, fixAttempts } = useAppState()
  const { settings } = useSettings()
  const navigate = useNavigate()
  const [modelInfo, setModelInfo] = useState(null)
  const [fileHistory, setFileHistory] = useState([])

  useEffect(() => {
    fetchModelInfo().then(setModelInfo).catch(() => setModelInfo(null))
  }, [])

  useEffect(() => {
    if (!report) { setFileHistory([]); return }
    fetchHistory(50)
      .then((items) => setFileHistory(items.filter((h) => h.name === filename)))
      .catch(() => setFileHistory([]))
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
        icon={Logo}
        title="Understand your code before attackers do."
        description="Analyze some code or scan a repository to see the quality gate, ratings and findings breakdown here."
        action={
          <div className="flex flex-wrap justify-center gap-2">
            <Button variant="primary" onClick={() => navigate('/analyze')}><ShieldCheck className="size-4" /> Analyze Code</Button>
            <Button variant="secondary" onClick={() => navigate('/repository')}><GitFork className="size-4" /> Scan Repository</Button>
            <Button variant="secondary" onClick={() => navigate('/history')}><HistoryIcon className="size-4" /> Open Recent</Button>
          </div>
        }
      />
    )
  }

  const s = report.summary
  const findings = report.findings || []
  const disabledRuleIds = new Set(settings.disabledRuleIds || [])
  const visibleFindings = disabledRuleIds.size ? findings.filter((f) => !disabledRuleIds.has(f.rule_id)) : findings
  const securityRating = computeSecurityRating(findings)
  const reliabilityRating = computeReliabilityRating(findings)
  const maintainabilityRating = computeMaintainabilityRating(report.quality?.score)
  const bugRiskRating = computeBugRiskRating(s.bug_probability)
  const reviewedPct = computeHotspotsReviewedPct(findings, fixAttempts)
  const reviewedRating = computeHotspotsReviewedRating(reviewedPct)
  const gate = evaluateQualityGate(report, makeGateConditions(settings))
  const securityCount = findings.filter((f) => f.type === 'security').length
  const bugCount = findings.filter((f) => isReliabilityFinding(f)).length
  const testMetrics = modelInfo?.metrics?.test
  const historyPair = { current: fileHistory[0] || null, previous: fileHistory[1] || null }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Overview"
        subtitle={`${filename} · ${language}`}
        actions={fileHistory.length > 0 && <DeltaChips current={historyPair.current} previous={historyPair.previous} />}
      />

      <QualityGateBanner gate={gate} />

      {/* 6 metric tiles: Security / Reliability / Maintainability (ratings),
          Bug risk ML / Hotspots reviewed (derived ratings), Lines analysed
          (a plain count never gets a fabricated letter grade). */}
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
          metricValue={report.quality?.score ?? 'N/A'}
          metricLabel="/ 100 quality score"
          explanation={RATING_EXPLANATIONS.maintainability}
        />
      </div>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <Tooltip content={`${RATING_EXPLANATIONS.bugRisk} See the Models page for how this model was trained and evaluated.`}>
          <div tabIndex={0} className="rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent">
            <MetricCard
              label="Bug risk (ML)"
              value={s.bug_probability == null ? 'N/A' : `${Math.round(s.bug_probability * 100)}%`}
              rating={bugRiskRating}
              sub={modelInfo ? `${modelInfo.name.split(' ')[0]}${testMetrics ? ` · test AUC ${testMetrics.auc?.toFixed(2)}` : ''}` : 'ML signal, not proof of a bug'}
            />
          </div>
        </Tooltip>
        <Tooltip content={RATING_EXPLANATIONS.hotspotsReviewed}>
          <div tabIndex={0} className="rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent">
            <MetricCard
              label="Hotspots reviewed"
              value={reviewedPct == null ? 'N/A' : `${reviewedPct}%`}
              rating={reviewedRating}
              sub="findings with a recorded fix attempt this session"
            />
          </div>
        </Tooltip>
        <MetricCard label="Lines analysed" value={report.metrics?.lines ?? 'N/A'} sub={`${report.hotspots?.length ?? 0} function(s)`} />
      </div>

      <CodeCity
        hotspots={report.hotspots || []}
        onSelect={(b) => { setJumpLine({ line: b.line, ts: Date.now() }); navigate('/analyze') }}
      />

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <FindingsOverTime history={fileHistory} />
        <TypeDonut findings={findings} />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <SeverityBar counts={s.counts} />
        <TopRules findings={findings} />
      </div>

      <RiskiestFunctions
        hotspots={report.hotspots || []}
        onJump={(h) => { setJumpLine({ line: h.line, ts: Date.now() }); navigate('/analyze') }}
      />

      <IssuesTable
        findings={visibleFindings}
        filename={filename}
        onOpen={(f) => { setJumpLine({ line: f.line, ts: Date.now() }); navigate('/analyze') }}
      />
    </div>
  )
}
