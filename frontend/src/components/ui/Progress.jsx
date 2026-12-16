import React from 'react'
import { cn } from './cn.js'

const TONE = {
  accent: 'bg-accent',
  ok: 'bg-ok',
  critical: 'bg-critical',
  high: 'bg-high',
  medium: 'bg-medium',
}

export function Progress({ value, max = 100, tone = 'accent', className, label }) {
  const pct = Math.max(0, Math.min(100, (value / max) * 100))
  return (
    <div
      role="progressbar"
      aria-valuenow={Math.round(value)}
      aria-valuemin={0}
      aria-valuemax={max}
      aria-label={label}
      className={cn('h-1.5 w-full overflow-hidden rounded-full bg-panel-2', className)}
    >
      <div
        className={cn('h-full rounded-full transition-[width] motion-reduce:transition-none', TONE[tone] ?? TONE.accent)}
        style={{ width: `${pct}%` }}
      />
    </div>
  )
}
