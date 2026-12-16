import React from 'react'
import { Tooltip } from '../components/ui/Tooltip.jsx'
import { useAppState } from '../state/AppStateContext.jsx'

/** Backend reachability + model-loaded status, polled once on load via AppStateContext. */
export function HealthIndicator() {
  const { modelOk } = useAppState()
  return (
    <Tooltip content={modelOk ? 'Backend reachable, ML model loaded' : 'Backend unreachable or model not loaded — heuristic fallback in use'}>
      <span tabIndex={0} className="inline-flex items-center gap-1.5 rounded-full border border-border-lite bg-panel-2 px-2.5 py-1 text-xs text-muted">
        <span
          className={`size-1.5 rounded-full ${modelOk ? 'bg-ok' : 'bg-critical'}`}
          aria-hidden="true"
        />
        {modelOk ? 'Engine ready' : 'Heuristic mode'}
      </span>
    </Tooltip>
  )
}
