import React, { useState } from 'react'
import { Tabs, TabPanel } from '../ui/Tabs.jsx'
import { SeverityBadge } from '../ui/Badge.jsx'
import FixPanel from '../FixPanel.jsx'

function cweUrl(cwe) {
  const m = /CWE-(\d+)/.exec(cwe || '')
  return m ? `https://cwe.mitre.org/data/definitions/${m[1]}.html` : null
}

function WhereTab({ issue, code }) {
  if (!code) return <p className="text-sm text-muted">No source available.</p>
  const lines = code.split('\n')
  const start = Math.max(1, issue.line - 4)
  const end = Math.min(lines.length, (issue.end_line || issue.line) + 3)
  const window = []
  for (let n = start; n <= end; n++) window.push({ n, text: lines[n - 1] ?? '' })
  return (
    <div>
      <div className="mb-2 font-mono text-xs text-dim">{issue.where || `line ${issue.line}`}</div>
      <pre className="overflow-x-auto rounded-md border border-border bg-bg-soft p-2 font-mono text-xs leading-5">
        {window.map(({ n, text }) => {
          const flagged = n >= issue.line && n <= (issue.end_line || issue.line)
          return (
            <div key={n} className={flagged ? 'bg-critical/10 text-text' : 'text-muted'}>
              <span className="inline-block w-8 shrink-0 select-none text-right text-dim">{n}</span>
              <span className="ml-3 whitespace-pre">{text}</span>
            </div>
          )
        })}
      </pre>
    </div>
  )
}

function HowToFixTab({ issue }) {
  const url = cweUrl(issue.cwe)
  return (
    <div className="space-y-3">
      <p className="text-sm text-text">{issue.fix_summary}</p>
      {issue.fix_code && (
        <pre className="overflow-x-auto rounded-md border border-border bg-bg-soft p-2 font-mono text-xs leading-5 text-text">{issue.fix_code}</pre>
      )}
      <div className="flex flex-wrap gap-2">
        {issue.cwe && (
          url ? (
            <a href={url} target="_blank" rel="noreferrer" className="rounded-full border border-border-lite px-2 py-0.5 font-mono text-xs text-accent hover:underline">
              {issue.cwe} ↗
            </a>
          ) : (
            <span className="rounded-full border border-border-lite px-2 py-0.5 font-mono text-xs text-muted">{issue.cwe}</span>
          )
        )}
        {(issue.references || []).map((r) => (
          <span key={r} className="rounded-full border border-border-lite px-2 py-0.5 text-xs text-muted">{r}</span>
        ))}
      </div>
    </div>
  )
}

function ActivityTab({ issue, attempts, code, filename, onApply, onAttempt, onRevert, editable }) {
  return (
    <div className="space-y-4">
      {code && editable ? (
        <FixPanel finding={issue} code={code} filename={filename} onApply={onApply} onAttempt={onAttempt} onRevert={onRevert} />
      ) : (
        <p className="text-sm text-muted">
          {editable ? 'Open this finding from Analyze to generate a fix.' : 'Interactive fix generation is only available from the Analyze page.'}
        </p>
      )}
      {attempts.length > 0 && (
        <div>
          <div className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-dim">History ({attempts.length})</div>
          <ul className="space-y-1.5">
            {[...attempts].reverse().map((a) => (
              <li key={a.attemptId} className="rounded-md border border-border-lite px-2.5 py-1.5 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-medium text-text">{a.fixStatus}</span>
                  <span className="text-dim">{new Date(a.timestamp).toLocaleTimeString()}</span>
                </div>
                <div className="mt-0.5 text-dim">
                  {a.applied ? 'Applied' : 'Generated, not applied'} · via {a.source === 'fix-all' ? 'Auto-Fix All' : 'Generate Fix'}
                  {a.before && a.after && (
                    <> · security {a.before.security} → {a.after.security}</>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

/** Detail pane for the selected issue: Why / Where / How to fix / Activity. */
export function IssueDetailPane({ issue, code, filename, attempts, onApply, onAttempt, onRevert, initialTab = 'why', editable = true }) {
  const [tab, setTab] = useState(initialTab)
  if (!issue) {
    return <p className="p-4 text-sm text-muted">Select an issue to see details.</p>
  }

  return (
    <div>
      <div className="border-b border-border p-4">
        <div className="mb-1.5 flex items-center gap-2">
          <SeverityBadge severity={issue.severity} type={issue.type} />
          <span className="font-mono text-xs text-dim">{issue.rule_id}</span>
        </div>
        <h3 className="text-sm font-semibold text-text">{issue.title}</h3>
        <p className="mt-0.5 font-mono text-xs text-dim">{issue.where || `line ${issue.line}`}</p>
      </div>
      <Tabs
        className="px-4"
        tabs={[
          { id: 'why', label: 'Why' },
          { id: 'where', label: 'Where' },
          { id: 'fix', label: 'How to fix' },
          { id: 'activity', label: 'Activity', count: attempts.length || undefined },
        ]}
        active={tab}
        onChange={setTab}
      />
      <div className="p-4">
        <TabPanel id="why" active={tab}>
          <p className="text-sm text-text">{issue.explanation}</p>
        </TabPanel>
        <TabPanel id="where" active={tab}><WhereTab issue={issue} code={code} /></TabPanel>
        <TabPanel id="fix" active={tab}><HowToFixTab issue={issue} /></TabPanel>
        <TabPanel id="activity" active={tab}>
          <ActivityTab issue={issue} attempts={attempts} code={code} filename={filename} onApply={onApply} onAttempt={onAttempt} onRevert={onRevert} editable={editable} />
        </TabPanel>
      </div>
    </div>
  )
}
