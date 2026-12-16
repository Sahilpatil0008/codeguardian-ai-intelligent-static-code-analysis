import React from 'react'
import { CheckCircle2 } from 'lucide-react'
import { cn } from '../ui/cn.js'
import { SeverityBadge } from '../ui/Badge.jsx'

/**
 * One issue row: severity icon, title, rule id, CWE chip, file:line,
 * confidence. No "effort" field - the backend doesn't estimate one, so
 * showing it would be fabricated.
 */
export function IssueRow({ issue, active, onSelect }) {
  const fixed = issue.status === 'fixed'
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-current={active}
      className={cn(
        'flex w-full items-start gap-3 border-l-2 px-3 py-2.5 text-left transition-colors',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-inset',
        active ? 'border-accent bg-accent/10' : 'border-transparent hover:bg-panel-2',
        fixed && 'opacity-60'
      )}
    >
      <span className="mt-0.5 shrink-0">
        {fixed ? <CheckCircle2 className="size-4 text-ok" aria-label="Fixed this session" /> : <SeverityBadge severity={issue.severity} type={issue.type} compact />}
      </span>
      <span className="min-w-0 flex-1">
        <span className={cn('block truncate text-sm', fixed ? 'text-muted line-through' : 'text-text')}>{issue.title}</span>
        <span className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-dim">
          <span className="font-mono">{issue.rule_id}</span>
          {issue.cwe && <span className="rounded bg-panel-2 px-1 py-0.5 font-mono">{issue.cwe}</span>}
          <span className="font-mono">{issue.where || `L${issue.line}`}</span>
          <span>confidence {Math.round((issue.confidence ?? 1) * 100)}%</span>
        </span>
      </span>
    </button>
  )
}
