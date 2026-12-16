import React from 'react'
import { CheckCircle2, XCircle } from 'lucide-react'
import { Card } from '../ui/Card.jsx'
import { cn } from '../ui/cn.js'

/**
 * Large Passed/Failed banner with every gate condition listed as a row
 * (condition, actual, threshold, status) - per SonarQube convention, a
 * failed gate always shows exactly which condition(s) broke it.
 */
export function QualityGateBanner({ gate }) {
  return (
    <Card className={cn('overflow-hidden border-2', gate.passed ? 'border-ok/40' : 'border-critical/40')}>
      <div
        className={cn(
          'flex items-center gap-3 px-5 py-4',
          gate.passed ? 'bg-ok/10' : 'bg-critical/10'
        )}
      >
        {gate.passed ? (
          <CheckCircle2 className="size-7 shrink-0 text-ok" aria-hidden="true" />
        ) : (
          <XCircle className="size-7 shrink-0 text-critical" aria-hidden="true" />
        )}
        <div>
          <div className={cn('text-lg font-bold', gate.passed ? 'text-ok' : 'text-critical')}>
            Quality Gate {gate.passed ? 'Passed' : 'Failed'}
          </div>
          <div className="text-xs text-muted">
            {gate.passed
              ? 'All conditions met.'
              : `${gate.conditions.filter((c) => !c.passed).length} of ${gate.conditions.length} condition(s) failed.`}
          </div>
        </div>
      </div>
      <div className="divide-y divide-border">
        {gate.conditions.map((c) => (
          <div key={c.id} className="flex items-center justify-between gap-3 px-5 py-2.5 text-sm">
            <span className="flex items-center gap-2 text-text">
              {c.passed ? (
                <CheckCircle2 className="size-4 shrink-0 text-ok" aria-hidden="true" />
              ) : (
                <XCircle className="size-4 shrink-0 text-critical" aria-hidden="true" />
              )}
              {c.label}
            </span>
            <span className="shrink-0 font-mono text-xs text-muted">
              actual <b className="text-text">{c.actual}</b> · threshold <b className="text-text">{c.threshold}</b>
            </span>
          </div>
        ))}
      </div>
    </Card>
  )
}
