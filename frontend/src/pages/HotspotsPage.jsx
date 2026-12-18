import React from 'react'
import { useNavigate } from 'react-router-dom'
import { Flame, Info } from 'lucide-react'
import { useAppState } from '../state/AppStateContext.jsx'
import { PageHeader } from '../shell/PageHeader.jsx'
import { EmptyState } from '../components/ui/EmptyState.jsx'
import Hotspots from '../components/Hotspots.jsx'

/** Shown only when a REAL trained model backs the probabilities (Python
 * synthetic or C/DiverseVul) - never for a heuristic-only language, where
 * there is no dataset base rate to compare against. */
export function ModelContextBanner({ model }) {
  const ds = model?.dataset
  if (!model?.data_source || !ds) return null
  const positive = ds.buggy ?? ds.vulnerable ?? 0
  const total = ds.total ?? (positive + (ds.clean ?? 0))
  const baseRate = total ? Math.round((positive / total) * 1000) / 10 : null
  const m = model.test_metrics || {}

  return (
    <div className="panel" style={{ padding: '12px 16px', marginBottom: 12, display: 'flex', gap: 10, alignItems: 'flex-start' }}>
      <Info className="size-4" style={{ flexShrink: 0, marginTop: 2, color: 'var(--app-accent)' }} />
      <div style={{ fontSize: 12.5, color: 'var(--muted)', lineHeight: 1.6 }}>
        <div>
          <b style={{ color: 'var(--text)' }}>{model.name}</b> — trained on {model.data_source}.
          {baseRate != null && <> Dataset base rate: <b>{baseRate}%</b> labelled positive ({positive}/{total}).</>}
          {m.roc_auc != null && <> Test ROC-AUC <b>{m.roc_auc.toFixed(2)}</b>, PR-AUC <b>{(m.pr_auc ?? 0).toFixed(2)}</b>,
            precision <b>{(m.precision ?? 0).toFixed(2)}</b>, recall <b>{(m.recall ?? 0).toFixed(2)}</b>.</>}
        </div>
        <div style={{ marginTop: 4 }}>
          Low absolute probabilities are expected because most functions are safe — compare against the base rate,
          not against 50%. ML signal, not proof of a bug.
        </div>
      </div>
    </div>
  )
}

export default function HotspotsPage() {
  const { report, setJumpLine } = useAppState()
  const navigate = useNavigate()

  if (!report) {
    return (
      <EmptyState
        icon={Flame}
        title="No hotspots yet"
        description="Run an analysis on the Analyze page to see per-function defect probability here."
        action={<button className="btn btn-primary" onClick={() => navigate('/analyze')}>Go to Analyze</button>}
      />
    )
  }

  return (
    <div>
      <PageHeader title="Hotspots" subtitle="Per-function defect probability (ML signal, not proof of a bug) alongside security findings in the same function." />
      <ModelContextBanner model={report.model} />
      <div className="panel">
        <Hotspots
          hotspots={report.hotspots}
          onJump={(h) => { setJumpLine({ line: h.line, ts: Date.now() }); navigate('/analyze') }}
        />
      </div>
    </div>
  )
}
