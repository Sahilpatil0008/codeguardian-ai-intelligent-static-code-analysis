import React, { useEffect, useRef, useState } from 'react'
import { sendChat } from '../api.js'

const ANALYZE_QUICK = [
  'Find all vulnerabilities',
  'Why is my security score low?',
  'Fix the highest priority issue',
  'What is wrong with this code?',
  'What is the riskiest function?',
]

const REPOSITORY_QUICK = [
  'Scan this repository',
  'What is the riskiest file?',
  'How many critical findings are there?',
  'Summarize this repository\'s risk',
]

/** Per-answer honesty badge - never a blanket claim, always what THIS reply
 * actually used. "deterministic" -> no LLM; "llm:<model>" -> real model name. */
function EngineBadge({ engine }) {
  if (!engine) return null
  const isLlm = engine.startsWith('llm:')
  const label = isLlm ? `LLM: ${engine.slice(4)}` : 'Built-in engine (no LLM)'
  return (
    <div className="assistant-engine-note" title={isLlm
      ? 'This specific answer was produced by a tool-calling LLM configured via LLM_API_KEY.'
      : 'Deterministic intent router + real tool calls over your current analysis - no language model involved in this answer.'}>
      {isLlm ? '✨' : '⚙'} {label}
    </div>
  )
}

const INTRO_TEXT = {
  analyze: "I'm the CodeGuardian Code Assistant. I work on your **current single-file analysis** — ask why something is risky, request fixes (they're verified before applying), or query findings by type. Select a finding in the list first if you want \"fix this\" to target it.",
  repository: "I'm the CodeGuardian Repository Assistant. I work on your **currently scanned GitHub repository** — ask me to scan one, find the riskiest file, or summarize its risk. There's no single-file editor here; switch to Analyze for findings/scores/fixes on one file.",
}

/** Assistant drawer — actions are REAL buttons wired to the app via onAction.
 * Phase 14: scoped to whichever page it was opened from ("analyze" - a
 * single open file, or "repository" - a scanned repo, never both at once). */
export default function Assistant({ open, onClose, context, onAction }) {
  const scope = context?.scope === 'repository' ? 'repository' : 'analyze'
  const [messages, setMessages] = useState([
    { role: 'assistant', text: INTRO_TEXT[scope] },
  ])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const endRef = useRef(null)

  useEffect(() => { endRef.current?.scrollIntoView({ behavior: 'smooth' }) }, [messages, open])

  const send = async (text) => {
    const msg = text ?? input
    if (!msg.trim() || busy) return
    setInput('')
    setMessages((m) => [...m, { role: 'user', text: msg }])
    setBusy(true)
    try {
      const r = await sendChat(msg, context)
      setMessages((m) => [...m, { role: 'assistant', text: r.reply, agent: r.agent, actions: r.actions || [], engine: r.engine }])
    } catch (e) {
      setMessages((m) => [...m, { role: 'assistant', text: `⚠ ${e.message}` }])
    } finally {
      setBusy(false)
    }
  }

  const runAction = (a) => {
    if (a.type === 'reply') return   // informational only
    onAction?.(a)
  }

  if (!open) return null

  return (
    <div className="assistant-drawer">
      <div className="assistant-head">
        💬 CodeGuardian {scope === 'repository' ? 'Repository' : 'Code'} Assistant
        <span className="assistant-agent">
          {scope === 'repository'
            ? (context?.repo?.url ? `context: ${context.repo.url}` : 'no repository scanned yet')
            : (context?.report ? `context: ${context.report.filename}` : 'no analysis yet')}
        </span>
        <button className="icon-btn" onClick={onClose}>✕</button>
      </div>
      <div className="assistant-body">
        {messages.map((m, i) => (
          <div key={i} className={`msg ${m.role}`}>
            {m.role === 'assistant' && m.agent && <div className="msg-agent">agent: {m.agent}</div>}
            {m.role === 'assistant' && <EngineBadge engine={m.engine} />}
            <div className="msg-text">{renderMd(m.text)}</div>
            {m.actions?.length > 0 && (
              <div className="msg-actions">
                {m.actions.map((a, j) => (
                  <button key={j} className="sample-btn active act-real" onClick={() => runAction(a)}>
                    {a.label} →
                  </button>
                ))}
              </div>
            )}
          </div>
        ))}
        {busy && <div className="msg assistant"><div className="msg-text"><span className="spin" style={{ display: 'inline-block' }} /> analyzing context…</div></div>}
        <div ref={endRef} />
      </div>

      <div className="assistant-quick">
        {(scope === 'repository' ? REPOSITORY_QUICK : ANALYZE_QUICK).map((q) => (
          <button key={q} className="sample-btn" onClick={() => send(q)} disabled={busy}>{q}</button>
        ))}
      </div>

      <div className="assistant-input-row">
        <input
          className="repo-input" style={{ flex: 1 }}
          placeholder={scope === 'repository'
            ? (context?.repo?.url ? 'Ask about the current repository…' : 'Scan a repository first, then ask…')
            : (context?.report ? 'Ask about the current analysis…' : 'Analyze code first, then ask…')}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && send()}
          disabled={busy}
        />
        <button className="btn btn-primary" style={{ padding: '9px 16px' }} onClick={() => send()} disabled={busy || !input.trim()}>Send</button>
      </div>
    </div>
  )
}

function renderMd(text) {
  const parts = []
  let key = 0
  for (const rawLine of String(text).split('\n')) {
    const sections = ['ANALYZED', 'RESULT', 'MOST IMPORTANT', 'ALSO FOUND', 'HIGHEST-RISK FUNCTION', 'RECOMMENDED ORDER', 'VERIFY']
    let label = null, body = rawLine
    for (const s of sections) {
      if (rawLine.startsWith(s + ' —')) { label = s; body = rawLine.slice(s.length + 2); break }
    }
    const line = body
      .split(/(\*\*[^*]+\*\*|`[^`]+`)/g)
      .map((chunk) => {
        if (chunk.startsWith('**') && chunk.endsWith('**')) return <b key={key++}>{chunk.slice(2, -2)}</b>
        if (chunk.startsWith('`') && chunk.endsWith('`')) return <code key={key++} className="inline-code">{chunk.slice(1, -1)}</code>
        return chunk
      })
    parts.push(
      <div key={key++} className={`md-line${label ? ' md-section' : ''}`}>
        {label && <span className="md-label">{label}</span>}
        {line}
      </div>
    )
  }
  return parts
}
