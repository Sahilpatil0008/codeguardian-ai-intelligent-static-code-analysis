import React, { useEffect, useState } from 'react'
import { Card, CardHeader } from '../ui/Card.jsx'
import { SeverityDot } from '../ui/SeverityDot.jsx'
import { EmptyState } from '../ui/EmptyState.jsx'
import { CheckCircle2 } from 'lucide-react'

const TYPE_LABEL = { security: 'Vulnerability', bug: 'Bug', quality: 'Smell', correctness: 'Bug', performance: 'Smell' }

/**
 * Dense issues table (SPEC_UI_V2): severity dot, mono rule id, message,
 * clickable path:line, type tag, confidence. J/K moves the selection,
 * Enter opens it in the editor, ? toggles the shortcuts hint.
 */
export function IssuesTable({ findings = [], filename, onOpen }) {
  const [selected, setSelected] = useState(0)
  const [showHelp, setShowHelp] = useState(false)

  useEffect(() => { if (selected >= findings.length) setSelected(Math.max(0, findings.length - 1)) }, [findings.length, selected])

  const onKeyDown = (e) => {
    if (e.key === '?') { setShowHelp((v) => !v); return }
    if (!findings.length) return
    if (e.key === 'j' || e.key === 'J') { e.preventDefault(); setSelected((i) => Math.min(findings.length - 1, i + 1)) }
    else if (e.key === 'k' || e.key === 'K') { e.preventDefault(); setSelected((i) => Math.max(0, i - 1)) }
    else if (e.key === 'Enter') { e.preventDefault(); onOpen?.(findings[selected]) }
  }

  if (!findings.length) {
    return (
      <Card>
        <CardHeader title="Issues" subtitle="0 findings" />
        <EmptyState icon={CheckCircle2} title="No issues found" description="This file has no findings from the current analysis." />
      </Card>
    )
  }

  return (
    <Card tabIndex={0} onKeyDown={onKeyDown} className="outline-none">
      <CardHeader
        title="Issues"
        subtitle={`${findings.length} finding(s) - J/K to move, Enter to open, ? for shortcuts`}
      />
      {showHelp && (
        <div className="border-b border-border bg-panel-2 px-4 py-2 text-xs text-muted">
          <b className="text-text">J</b>/<b className="text-text">K</b> move selection ·{' '}
          <b className="text-text">Enter</b> open in editor · <b className="text-text">?</b> toggle this hint
        </div>
      )}
      <div className="divide-y divide-border">
        {findings.map((f, i) => (
          <button
            key={f.id || `${f.rule_id}:${f.line}`}
            onClick={() => { setSelected(i); onOpen?.(f) }}
            className={`flex w-full items-center gap-3 px-4 py-2.5 text-left text-sm transition-colors ${
              i === selected ? 'bg-accent/10' : 'hover:bg-panel-2'
            }`}
          >
            <SeverityDot severity={f.severity} />
            <span className="w-24 shrink-0 truncate font-mono text-[11px] text-muted">{f.rule_id}</span>
            <span className="min-w-0 flex-1 truncate text-text">{f.title}</span>
            <span className="shrink-0 font-mono text-xs text-accent">{filename}:{f.line}</span>
            <span className="shrink-0 rounded border border-border-lite px-1.5 py-0.5 text-[10px] uppercase tracking-wide text-dim">
              {TYPE_LABEL[f.type] || f.type}
            </span>
            <span className="w-10 shrink-0 text-right text-xs tabular-nums text-dim">{Math.round((f.confidence || 0) * 100)}%</span>
          </button>
        ))}
      </div>
    </Card>
  )
}
