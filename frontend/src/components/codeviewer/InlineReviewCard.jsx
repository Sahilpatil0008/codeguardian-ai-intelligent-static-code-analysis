import React from 'react'
import { SeverityBadge } from '../ui/Badge.jsx'
import { Button } from '../ui/Button.jsx'

/**
 * CodeRabbit-style inline review comment, mounted inside a Monaco view zone
 * (fixed height, so the explanation is clamped to 2 lines - "Explain" opens
 * the full detail pane instead of growing the card).
 */
export function InlineReviewCard({ finding, onExplain, onSuggestFix, onDismiss, editable }) {
  return (
    <div className="mx-3 my-1.5 flex h-[calc(100%-12px)] flex-col gap-1.5 rounded-md border border-border-lite bg-panel p-2.5 shadow-[var(--app-shadow)]">
      <div className="flex items-center gap-2">
        <SeverityBadge severity={finding.severity} type={finding.type} compact />
        <span className="truncate text-xs font-semibold text-text">{finding.title}</span>
        <span className="ml-auto shrink-0 text-[10px] text-dim">confidence {Math.round((finding.confidence ?? 1) * 100)}%</span>
      </div>
      <p className="line-clamp-2 flex-1 text-xs text-muted">{finding.explanation}</p>
      <div className="flex items-center gap-1.5">
        <Button size="sm" variant="secondary" onClick={onExplain}>Explain</Button>
        {editable && <Button size="sm" variant="primary" onClick={onSuggestFix}>Suggest fix</Button>}
        <Button size="sm" variant="ghost" className="ml-auto" onClick={onDismiss}>Dismiss</Button>
      </div>
    </div>
  )
}
