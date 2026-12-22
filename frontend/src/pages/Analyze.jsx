import React, { useMemo, useState } from 'react'
import { ShieldCheck, Sparkles } from 'lucide-react'
import { useAppState } from '../state/AppStateContext.jsx'
import { suggestLanguageMismatch } from '../lib/languageMismatch.js'
import { PageHeader } from '../shell/PageHeader.jsx'
import Editor from '../components/Editor.jsx'
import RunPanel from '../components/RunPanel.jsx'
import ErrorBoundary from '../ErrorBoundary.jsx'
import ScoreGauge from '../components/ScoreGauge.jsx'
import Findings from '../components/Findings.jsx'
import Hotspots from '../components/Hotspots.jsx'
import Metrics from '../components/Metrics.jsx'
import QualityPanel from '../components/QualityPanel.jsx'
import { FixAllButton, FixAllStatus } from '../components/FixAllPanel.jsx'
import { Button } from '../components/ui/Button.jsx'
import { Drawer } from '../components/ui/Drawer.jsx'
import { WalkthroughPanel } from '../components/codeviewer/WalkthroughPanel.jsx'
import { IssueDetailPane } from '../components/issues/IssueDetailPane.jsx'
import { formatPercent, formatScore } from '../lib/format.js'

const SEV_COLOR = { critical: 'var(--critical)', high: 'var(--high)', medium: 'var(--medium)', low: 'var(--low)' }
const RISK_GAUGE_COLOR = { CRITICAL: '#f43f5e', HIGH: '#fb923c', MEDIUM: '#facc15', LOW: '#34d399' }

/**
 * Paste-and-analyze workspace. This is a direct relocation of what used to
 * be App.jsx's `mode === 'editor'` branch (same components, same API calls)
 * - the SonarQube-style Overview redesign (quality gate, rating cards) is
 * Phase 2, not this move.
 */
export default function Analyze() {
  const {
    samples, activeSample, loadSample, code, setCode, setActiveSample,
    filename, language, report, loading, error,
    runAnalysis, runAnalysisWith, jump, explainFinding, recordFixAttempt, fixAttempts,
    activeFindingId, jumpLine, runtimeFinding, isStale, setRuntimeFinding,
  } = useAppState()
  const [detail, setDetail] = useState(null) // { issue, tab } | null
  const [dismissedMismatch, setDismissedMismatch] = useState(null) // the suggested language we last dismissed
  const suggestedLanguage = useMemo(() => suggestLanguageMismatch(code, language), [code, language])
  const showMismatchBanner = suggestedLanguage && suggestedLanguage !== dismissedMismatch

  return (
    <div className="space-y-5">
      {report && !isStale && (
        <ErrorBoundary scope="panel" label="Walkthrough" resetKey={report.analysis_id}>
          <WalkthroughPanel report={report} filename={filename} />
        </ErrorBoundary>
      )}
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
      <section className="panel">
        <PageHeader
          title="Analyze"
          subtitle="AST → features → ML → rules → AI explanations"
        />
        <div className="samples">
          {samples.map((sm) => (
            <button
              key={sm.id}
              className={`sample-btn ${activeSample === sm.id ? 'active' : ''}`}
              onClick={() => loadSample(sm)}
              title={sm.description}
            >
              {sm.label}
            </button>
          ))}
        </div>
        <div className="editor-toolbar">
          <span className="file-pill">{filename}</span>
          <span className="lang-badge" data-lang={language}>{language}</span>
          <span style={{ marginLeft: 'auto' }}>
            <span className="kbd">Ctrl</span> <span className="kbd">↵</span> to analyze
          </span>
        </div>
        {showMismatchBanner && (
          <div className="language-mismatch-banner" role="status">
            This looks like <strong>{suggestedLanguage}</strong> code, but the language is set to{' '}
            <strong>{language}</strong>. Analysis will still run - just a heads up in case that's not intended.
            <button
              type="button"
              className="language-mismatch-dismiss"
              onClick={() => setDismissedMismatch(suggestedLanguage)}
              aria-label="Dismiss language mismatch suggestion"
            >
              ✕
            </button>
          </div>
        )}
        <Editor
          filename={filename}
          code={code}
          onChange={(v) => { setCode(v); setActiveSample(null) }}
          findings={isStale ? [] : (runtimeFinding ? [runtimeFinding, ...(report?.findings || [])] : (report?.findings || []))}
          activeFindingId={activeFindingId}
          jumpToLine={jumpLine}
          coverage={report?.large_file ? { total: report.large_file.total_lines, chunks: report.large_file.chunks } : null}
          onExplain={(f) => setDetail({ issue: f, tab: 'why' })}
          onSuggestFix={(f) => setDetail({ issue: f, tab: 'activity' })}
        />
        <div className="analyze-row">
          <Button variant="primary" onClick={runAnalysis} disabled={loading} loading={loading}>
            {!loading && <ShieldCheck className="size-4" aria-hidden="true" />}
            {loading ? 'Analyzing…' : 'Analyze Code'}
          </Button>
          <span className="analyze-note">
            {report ? `Analyzed ${report.metrics.lines} lines in ${new Date(report.timestamp).toLocaleTimeString()}` : 'Paste code above, or pick a sample.'}
          </span>
        </div>
        {error && <div className="err-banner">{error}</div>}
        <ErrorBoundary scope="panel" label="Run Code">
          <RunPanel code={code} filename={filename} onRuntimeError={setRuntimeFinding} collapsible />
        </ErrorBoundary>
      </section>

      <section className="space-y-5">
        {!report ? (
          <div className="panel">
            <div className="empty">
              <h3>Your AI code-review dashboard</h3>
              <p>
                Load a sample or paste code, then hit <b>Analyze Code</b>.
                CodeGuardian parses the AST with Tree-sitter, extracts 45+ structural
                features, predicts defects with XGBoost, and explains every issue with
                concrete fix suggestions.
              </p>
            </div>
          </div>
        ) : (
          <>
            <ErrorBoundary scope="panel" label="Score summary" resetKey={report.analysis_id}>
            <div className="panel">
              <div className="score-grid">
                <div className="score-cell">
                  <div className="caption">Bug Probability</div>
                  <div className="gauge-wrap" style={{ marginTop: 8 }}>
                    <ScoreGauge
                      value={(report.summary.bug_probability ?? 0) * 100}
                      label="P(defect)"
                      color={RISK_GAUGE_COLOR[report.summary.risk_level] || RISK_GAUGE_COLOR.LOW}
                      display={formatPercent(report.summary.bug_probability)}
                    />
                  </div>
                </div>
                <div className="score-cell">
                  <div className="caption">Security Score</div>
                  <div className="gauge-wrap" style={{ marginTop: 8 }}>
                    <ScoreGauge value={report.summary.security_score ?? 0} label={`/ 100 · grade ${report.summary.grade}`}
                                color="#22d3ee" display={formatScore(report.summary.security_score)} />
                  </div>
                </div>
                <div className="score-cell">
                  <div className="caption">Verdict</div>
                  <div style={{ marginTop: 14 }}>
                    <span className={`risk-pill risk-${report.summary.risk_level}`}>{report.summary.risk_level} RISK</span>
                  </div>
                  <div className="value-line" style={{ marginTop: 10 }}>
                    <div className="sev-bar" style={{ justifyContent: 'center' }}>
                      {['critical', 'high', 'medium', 'low'].map((k) =>
                        report.summary.counts[k] ? (
                          <span key={k} className={`sev-count c-${k}`}>
                            <b style={{ color: SEV_COLOR[k] }}>{report.summary.counts[k]}</b> {k[0].toUpperCase()}
                          </span>
                        ) : null
                      )}
                    </div>
                  </div>
                  {!report.parse_ok && (
                    <div className="value-line" style={{ color: 'var(--critical)', fontSize: 11 }}>
                      ⚠ syntax errors at line(s) {report.syntax_error_lines.join(', ')}
                    </div>
                  )}
                </div>
              </div>
              <div className="ai-summary">
                <span className="lead"><Sparkles className="size-3.5" aria-hidden="true" /> AI Code Review</span>
                {report.summary.ai_summary.map((p, i) => {
                  const m = p.match(/^([A-Z ]+?) — (.*)$/s)
                  if (m) return <p key={i}><span className="md-label">{m[1]}</span>{m[2]}</p>
                  return <p key={i}>{p}</p>
                })}
              </div>
            </div>
            </ErrorBoundary>

            {report.quality && (
              <ErrorBoundary scope="panel" label="Code Quality" resetKey={report.analysis_id}>
                <QualityPanel quality={report.quality} />
              </ErrorBoundary>
            )}

            <ErrorBoundary scope="panel" label="Findings" resetKey={report.analysis_id}>
              <div className="panel">
                <div className="panel-head">
                  Findings
                  <FixAllButton />
                </div>
                <FixAllStatus />
                {report?.large_file && (
                  <div className="stale-banner" style={{ borderColor: 'rgba(124,197,232,.4)', color: 'var(--cyan)', background: 'rgba(124,197,232,.07)' }}>
                    ✓ Complete chunked analysis — all {report.large_file.total_lines.toLocaleString()} lines processed in {report.large_file.chunks} chunks. No lines skipped.
                  </div>
                )}
                {isStale && (
                  <div className="stale-banner">
                    ⚠ Code changed since analysis — findings above may not match the editor.
                    <button className="act-btn primary" style={{ marginLeft: 10 }} onClick={runAnalysis}>↻ Re-analyze</button>
                  </div>
                )}
                <Findings
                  findings={report.findings}
                  onJump={jump}
                  onExplain={explainFinding}
                  code={code}
                  filename={filename}
                  stale={isStale}
                  onAttempt={recordFixAttempt}
                  onApplyFix={(fixed) => { setCode(fixed); setActiveSample(null); runAnalysisWith(fixed) }}
                  onRevertFix={(prev) => { setCode(prev); setActiveSample(null); runAnalysisWith(prev) }}
                />
              </div>
            </ErrorBoundary>

            <ErrorBoundary scope="panel" label="ML Hotspots" resetKey={report.analysis_id}>
              <div className="panel">
                <div className="panel-head"><span className="ico">🔥</span> ML Hotspots — per-function defect probability</div>
                <Hotspots hotspots={report.hotspots} onJump={() => {}} />
              </div>
            </ErrorBoundary>

            <ErrorBoundary scope="panel" label="Code Metrics" resetKey={report.analysis_id}>
              <div className="panel">
                <div className="panel-head"><span className="ico">📊</span> Code Metrics (AST-derived)</div>
                <Metrics metrics={report.metrics} />
              </div>
            </ErrorBoundary>
          </>
        )}
      </section>
      </div>

      <Drawer open={!!detail} onClose={() => setDetail(null)} title="Finding detail">
        {detail && (
          <IssueDetailPane
            key={`${detail.issue.rule_id}:${detail.issue.line}:${detail.tab}`}
            issue={detail.issue}
            initialTab={detail.tab}
            code={isStale ? null : code}
            filename={filename}
            attempts={fixAttempts.filter((a) => a.rule_id === detail.issue.rule_id && a.line === detail.issue.line)}
            onApply={(fixed) => { setCode(fixed); setActiveSample(null); runAnalysisWith(fixed); setDetail(null) }}
            onRevert={(prev) => { setCode(prev); setActiveSample(null); runAnalysisWith(prev); setDetail(null) }}
            onAttempt={recordFixAttempt}
          />
        )}
      </Drawer>
    </div>
  )
}
