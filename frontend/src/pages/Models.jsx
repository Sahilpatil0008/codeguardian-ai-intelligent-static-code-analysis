import React, { useEffect, useState } from 'react'
import { fetchModelInfo, fetchLanguages } from '../api.js'
import { PageHeader } from '../shell/PageHeader.jsx'
import { Card, CardHeader, CardBody } from '../components/ui/Card.jsx'
import { Skeleton } from '../components/ui/Skeleton.jsx'
import { Badge } from '../components/ui/Badge.jsx'
import { EmptyState } from '../components/ui/EmptyState.jsx'
import { BrainCircuit } from 'lucide-react'

// ROC-AUC/PR-AUC/precision/recall lead - these stay meaningful under heavy
// class imbalance; accuracy is listed last (a nearly-free 93% on a ~7%
// positive-rate dataset by predicting "clean" every time), never the headline.
const METRIC_LABELS = ['roc_auc', 'pr_auc', 'precision', 'recall', 'f1', 'mcc', 'auc', 'accuracy']
const HEADLINE_METRICS = new Set(['roc_auc', 'pr_auc', 'precision', 'recall'])

/** Real model card from GET /api/model/info + GET /api/languages. No invented numbers.
 * One card group per language that has either a trained model (Python: synthetic
 * bug-injection data; C: real DiverseVul data) or an honestly-labelled heuristic. */
export default function Models() {
  const [info, setInfo] = useState(null)
  const [languages, setLanguages] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    Promise.all([fetchModelInfo(), fetchLanguages()])
      .then(([i, l]) => { setInfo(i); setLanguages(l) })
      .catch((e) => setError(e.message))
  }, [])

  if (error) return <EmptyState icon={BrainCircuit} title="Could not load model info" description={error} />
  if (!info || !languages) {
    return <div className="space-y-3"><Skeleton className="h-32 w-full" /><Skeleton className="h-64 w-full" /></div>
  }

  const langCards = info.languages || {}
  // Order: languages with a trained model first (python, c, ...), then pure-heuristic ones.
  const order = Object.keys(langCards).sort((a, b) => {
    const am = langCards[a]?.available && langCards[a]?.data_source ? 0 : 1
    const bm = langCards[b]?.available && langCards[b]?.data_source ? 0 : 1
    return am - bm
  })

  return (
    <div className="space-y-5">
      <PageHeader
        title="Models"
        subtitle="Every language is labelled honestly below: a real trained model with its real test metrics, or a transparent heuristic - never upgraded silently."
      />

      <Card>
        <CardHeader title="Language coverage" subtitle="Which languages use a trained ML model (live) vs. a heuristic risk score." />
        <CardBody className="flex flex-wrap gap-2">
          {languages.map((l) => (
            <Badge key={l.name} tone={l.ml_available ? 'success' : 'neutral'}>
              {l.display}: {l.ml_available ? 'trained model loaded' : 'heuristic'}
            </Badge>
          ))}
        </CardBody>
      </Card>

      {order.map((name) => {
        const card = langCards[name]
        const display = languages.find((l) => l.name === name)?.display || name
        return <LanguageModelCard key={name} display={display} card={card} />
      })}
    </div>
  )
}

function LanguageModelCard({ display, card }) {
  const m = card.metrics || {}
  const hasRealModel = !!card.data_source

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2 pt-2">
        <h2 className="text-base font-semibold text-text">{display}</h2>
        <Badge tone={hasRealModel ? 'success' : 'neutral'}>{card.name}</Badge>
        {card.version && <Badge tone="neutral">version: {card.version}</Badge>}
      </div>

      {!hasRealModel && (
        <Card>
          <CardBody>
            <p className="text-sm text-muted">
              No trained model for {display} - findings come from the rule engine and a transparent
              structural heuristic only (never presented as a calibrated probability).
            </p>
          </CardBody>
        </Card>
      )}

      {m.dataset && (
        <Card>
          <CardHeader
            title="Training data"
            subtitle={card.data_source}
          />
          <CardBody className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <Stat label="Total samples" value={m.dataset.total ?? m.dataset.vulnerable + m.dataset.clean} />
            <Stat label="Vulnerable/buggy" value={m.dataset.buggy ?? m.dataset.vulnerable} />
            <Stat label="Clean" value={m.dataset.clean} />
            <Stat label="Features" value={m.features} />
            <Stat label="Base rate (% positive)" value={baseRatePct(m.dataset) != null ? `${baseRatePct(m.dataset)}%` : '—'} />
            {m.dataset.projects != null && <Stat label="Projects (grouped split)" value={m.dataset.projects} />}
            {m.dataset.split_method && <Stat label="Split method" value={m.dataset.split_method} small />}
          </CardBody>
          {m.dataset.licence_note && (
            <CardBody className="pt-0 text-xs text-dim">{m.dataset.licence_note}</CardBody>
          )}
        </Card>
      )}

      {(m.train || m.test) && (
        <Card>
          <CardHeader
            title="Test metrics"
            subtitle="Evaluated on a held-out split. Train metrics (if shown) make overfitting visible, not a claim of accuracy."
          />
          <CardBody>
            <div className="w-full overflow-x-auto">
              <table className="w-full border-collapse text-sm">
                <thead>
                  <tr className="text-xs uppercase tracking-wide text-dim">
                    <th className="px-3 py-2 text-left">Split</th>
                    {METRIC_LABELS.filter((k) => m.test?.[k] != null || m.train?.[k] != null).map((k) => (
                      <th key={k} className={`px-3 py-2 text-right ${HEADLINE_METRICS.has(k) ? 'text-text' : 'text-dim'}`}>{k}</th>
                    ))}
                    <th className="px-3 py-2 text-right">samples</th>
                  </tr>
                </thead>
                <tbody>
                  {['train', 'test'].map((split) => m[split] && (
                    <tr key={split} className="border-t border-border">
                      <td className="px-3 py-2 font-medium capitalize">{split}</td>
                      {METRIC_LABELS.filter((k) => m.test?.[k] != null || m.train?.[k] != null).map((k) => (
                        <td key={k} className={`px-3 py-2 text-right tabular-nums ${HEADLINE_METRICS.has(k) ? 'font-semibold text-text' : 'text-dim'}`}>
                          {m[split][k] != null ? m[split][k].toFixed(3) : '—'}
                        </td>
                      ))}
                      <td className="px-3 py-2 text-right tabular-nums">{m[split].samples ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {m.test?.brier != null && (
              <p className="mt-2 text-xs text-muted">
                Brier score (calibration quality, lower = better): {m.test.brier.toFixed(4)}
                {m.test_brier_before_calibration != null && ` (was ${m.test_brier_before_calibration.toFixed(4)} before calibration)`}
              </p>
            )}
            {baseRatePct(m.dataset) != null && (
              <p className="mt-2 text-xs text-muted">
                Dataset base rate: <b>{baseRatePct(m.dataset)}%</b> positive. Accuracy alone is misleading here
                (predicting "clean" every time would already score ~{100 - baseRatePct(m.dataset)}% accuracy) -
                ROC-AUC, PR-AUC, precision and recall are the metrics that matter, shown first above.
              </p>
            )}
            <p className="mt-2 text-xs text-muted">
              ML signal, not proof of a bug. Low absolute probabilities are expected because most functions are
              safe — compare against the base rate, not against 50%. Function-level defect/vulnerability
              prediction from structural features alone is a hard problem - these are the real, unfiltered
              numbers from the last training run, not a target.
            </p>
          </CardBody>
        </Card>
      )}

      {Array.isArray(m.test?.confusion_matrix) && (
        <Card>
          <CardHeader title="Confusion matrix (test split)" subtitle="Rows: actual · Columns: predicted" />
          <CardBody>
            <ConfusionMatrix matrix={m.test.confusion_matrix} />
          </CardBody>
        </Card>
      )}

      {Array.isArray(m.validation_comparison) && m.validation_comparison.length > 0 && (
        <Card>
          <CardHeader title="Model comparison (validation split)" subtitle="Logistic Regression vs. Random Forest vs. XGBoost - hyperparameters and threshold chosen here, never on test." />
          <CardBody className="overflow-x-auto">
            <table className="w-full border-collapse text-sm">
              <thead>
                <tr className="text-xs uppercase tracking-wide text-dim">
                  <th className="px-3 py-2 text-left">Model</th>
                  <th className="px-3 py-2 text-right">F1</th>
                  <th className="px-3 py-2 text-right">ROC-AUC</th>
                  <th className="px-3 py-2 text-right">PR-AUC</th>
                  <th className="px-3 py-2 text-right">MCC</th>
                  <th className="px-3 py-2 text-right">Threshold</th>
                </tr>
              </thead>
              <tbody>
                {m.validation_comparison.map((c) => (
                  <tr key={c.model} className={`border-t border-border ${c.model === m.model ? 'bg-accent/5' : ''}`}>
                    <td className="px-3 py-2 font-medium">{c.model}{c.model === m.model ? ' (winner)' : ''}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{c.validation.f1?.toFixed(3) ?? '—'}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{c.validation.roc_auc?.toFixed(3) ?? '—'}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{c.validation.pr_auc?.toFixed(3) ?? '—'}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{c.validation.mcc?.toFixed(3) ?? '—'}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{c.threshold}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardBody>
        </Card>
      )}

      {Array.isArray(card.feature_importance) && card.feature_importance.length > 0 && (
        <Card>
          <CardHeader title="Top features by importance" />
          <CardBody className="space-y-1.5">
            {card.feature_importance.slice(0, 10).map((f) => (
              <div key={f.feature} className="flex items-center gap-2 text-sm">
                <span className="w-40 shrink-0 truncate font-mono text-xs text-muted">{f.feature}</span>
                <div className="h-1.5 flex-1 rounded-full bg-panel-2">
                  <div className="h-full rounded-full bg-accent" style={{ width: `${Math.min(100, f.importance * 100 * 3)}%` }} />
                </div>
                <span className="w-12 shrink-0 text-right tabular-nums text-xs text-dim">{(f.importance * 100).toFixed(1)}%</span>
              </div>
            ))}
          </CardBody>
        </Card>
      )}
      {m.feature_importance_note && (
        <p className="text-xs text-dim">{m.feature_importance_note}</p>
      )}

      {Array.isArray(card.candidate_versions) && card.candidate_versions.length > 0 && (
        <div className="space-y-3 border-t border-dashed border-border pt-3">
          <p className="text-xs font-medium uppercase tracking-wide text-dim">
            Candidate model(s) - registered, not yet active
          </p>
          {card.candidate_versions.map((cv) => (
            <CandidateModelCard key={cv.version} display={display} candidate={cv} />
          ))}
        </div>
      )}
    </div>
  )
}

/** A trained-but-not-yet-served model version (registry.json lists it, but
 * "active" still points elsewhere pending human review of its real
 * metrics) - same honest-numbers rendering as the active card, with a
 * visible "pending review" badge so it's never mistaken for what's live. */
function CandidateModelCard({ display, candidate }) {
  const m = candidate.metrics || {}
  return (
    <Card className="border-dashed">
      <CardHeader
        title={`${display} - ${candidate.version}`}
        subtitle={candidate.data_source}
      />
      <CardBody className="space-y-3">
        <Badge tone="warning">{candidate.status}</Badge>
        {m.dataset && (
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <Stat label="Total samples" value={m.dataset.total} />
            <Stat label="Vulnerable" value={m.dataset.vulnerable} />
            <Stat label="Clean" value={m.dataset.clean} />
            <Stat label="Projects" value={m.dataset.projects} />
          </div>
        )}
        {m.test && (
          <div className="w-full overflow-x-auto">
            <table className="w-full border-collapse text-sm">
              <thead>
                <tr className="text-xs uppercase tracking-wide text-dim">
                  {METRIC_LABELS.filter((k) => m.test?.[k] != null).map((k) => (
                    <th key={k} className={`px-3 py-2 text-right ${HEADLINE_METRICS.has(k) ? 'text-text' : 'text-dim'}`}>{k}</th>
                  ))}
                  <th className="px-3 py-2 text-right">samples</th>
                </tr>
              </thead>
              <tbody>
                <tr className="border-t border-border">
                  {METRIC_LABELS.filter((k) => m.test?.[k] != null).map((k) => (
                    <td key={k} className={`px-3 py-2 text-right tabular-nums ${HEADLINE_METRICS.has(k) ? 'font-semibold text-text' : 'text-dim'}`}>
                      {m.test[k] != null ? m.test[k].toFixed(3) : '—'}
                    </td>
                  ))}
                  <td className="px-3 py-2 text-right tabular-nums">{m.test.samples ?? '—'}</td>
                </tr>
              </tbody>
            </table>
          </div>
        )}
        {m.paired_accuracy?.paired_accuracy != null && (
          <p className="text-xs text-muted">
            Paired accuracy (vulnerable scored above its own fixed twin): {(m.paired_accuracy.paired_accuracy * 100).toFixed(1)}%
            {' '}over {m.paired_accuracy.pairs_evaluated} pair(s).
          </p>
        )}
        <p className="text-xs text-dim">
          Not served yet - the active model for {display} is still the one above. This card exists so the
          real numbers can be reviewed before anything is switched over.
        </p>
      </CardBody>
    </Card>
  )
}

function ConfusionMatrix({ matrix }) {
  const [[tn, fp], [fn, tp]] = matrix
  const total = tn + fp + fn + tp
  const cells = [
    { label: 'True negative', value: tn, tone: 'bg-ok/15 text-ok' },
    { label: 'False positive', value: fp, tone: 'bg-critical/15 text-critical' },
    { label: 'False negative', value: fn, tone: 'bg-critical/15 text-critical' },
    { label: 'True positive', value: tp, tone: 'bg-ok/15 text-ok' },
  ]
  return (
    <div className="max-w-xs">
      <div className="grid grid-cols-2 gap-2">
        {cells.map((c) => (
          <div key={c.label} className={`rounded-md p-3 text-center ${c.tone}`}>
            <div className="text-xl font-bold tabular-nums">{c.value}</div>
            <div className="text-[11px]">{c.label}</div>
          </div>
        ))}
      </div>
      <p className="mt-2 text-xs text-dim">{total} test sample(s) total.</p>
    </div>
  )
}

function baseRatePct(dataset) {
  if (!dataset) return null
  const positive = dataset.buggy ?? dataset.vulnerable
  const total = dataset.total ?? (positive != null && dataset.clean != null ? positive + dataset.clean : null)
  if (positive == null || !total) return null
  return Math.round((positive / total) * 1000) / 10
}

function Stat({ label, value, small }) {
  return (
    <div>
      <div className="text-xs uppercase tracking-wide text-dim">{label}</div>
      <div className={`mt-1 font-bold text-text ${small ? 'text-xs' : 'text-xl tabular-nums'}`}>{value ?? '—'}</div>
    </div>
  )
}
