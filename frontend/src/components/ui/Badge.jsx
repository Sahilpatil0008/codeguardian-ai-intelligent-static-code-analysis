import React from 'react'
import { ShieldAlert, Bug, Sparkles, CircleAlert, Info } from 'lucide-react'
import { cn } from './cn.js'

const TONE = {
  neutral: 'bg-panel-2 text-muted border-border-lite',
  accent: 'bg-accent/10 text-accent border-accent/30',
  success: 'bg-ok/10 text-ok border-ok/30',
  warning: 'bg-medium/10 text-medium border-medium/30',
  danger: 'bg-critical/10 text-critical border-critical/30',
  info: 'bg-low/10 text-low border-low/30',
}

/** Generic coloured pill. For findings, prefer SeverityBadge. */
export function Badge({ className, tone = 'neutral', children, ...props }) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium leading-none',
        TONE[tone] ?? TONE.neutral,
        className
      )}
      {...props}
    >
      {children}
    </span>
  )
}

const SEVERITY = {
  critical: { tone: 'danger', Icon: ShieldAlert, label: 'Critical' },
  high: { tone: 'warning', Icon: CircleAlert, label: 'High' },
  medium: { tone: 'warning', Icon: CircleAlert, label: 'Medium' },
  low: { tone: 'info', Icon: Info, label: 'Low' },
  info: { tone: 'neutral', Icon: Info, label: 'Info' },
}

const SEVERITY_COLOR = {
  critical: 'text-critical',
  high: 'text-high',
  medium: 'text-medium',
  low: 'text-low',
  info: 'text-info',
}

/** Severity badge for findings. `type` lets the icon distinguish bug vs security vs quality. */
export function SeverityBadge({ severity, type, className, compact = false }) {
  const meta = SEVERITY[severity] ?? SEVERITY.info
  const Icon = type === 'bug' ? Bug : type === 'quality' ? Sparkles : meta.Icon
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium leading-none',
        TONE[meta.tone],
        className
      )}
    >
      <Icon className={cn('size-3', SEVERITY_COLOR[severity])} aria-hidden="true" />
      {!compact && <span className="capitalize">{severity}</span>}
    </span>
  )
}
