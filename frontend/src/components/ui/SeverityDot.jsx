import React from 'react'
import { cn } from './cn.js'

const COLOR = {
  critical: 'bg-critical',
  high: 'bg-high',
  medium: 'bg-medium',
  low: 'bg-low',
  info: 'bg-info',
  ok: 'bg-ok',
}

/** Small solid severity indicator for dense rows (Issues table, file trees). */
export function SeverityDot({ severity, className, title }) {
  const tone = COLOR[severity] ?? COLOR.info
  const label = title || (severity ? severity[0].toUpperCase() + severity.slice(1) : 'Unknown')
  return (
    <span
      role="img"
      aria-label={label}
      title={label}
      className={cn('inline-block size-2 shrink-0 rounded-full', tone, className)}
    />
  )
}
