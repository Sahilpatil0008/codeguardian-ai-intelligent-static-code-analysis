import React, { useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useNavigate } from 'react-router-dom'
import {
  Search, LayoutDashboard, ShieldCheck, ListChecks, Flame, Gauge,
  GitFork, History, BookOpen, BrainCircuit, Settings, FileCode, AlertTriangle, Palette,
  Wrench, ShieldAlert, Map as MapIcon, GitCompare, MessageSquare, PlayCircle, FileText,
} from 'lucide-react'
import { useAppState } from '../state/AppStateContext.jsx'

const PAGES = [
  { id: 'overview', label: 'Overview', to: '/', icon: LayoutDashboard },
  { id: 'analyze', label: 'Analyze', to: '/analyze', icon: ShieldCheck },
  { id: 'issues', label: 'Issues', to: '/issues', icon: ListChecks },
  { id: 'hotspots', label: 'Hotspots', to: '/hotspots', icon: Flame },
  { id: 'security-center', label: 'Security Command Center', to: '/security', icon: ShieldAlert },
  { id: 'fix-center', label: 'Fix Center', to: '/fix-center', icon: Wrench },
  { id: 'code-map', label: 'Code Health Map', to: '/code-map', icon: MapIcon },
  { id: 'reports', label: 'Reports', to: '/reports', icon: FileText },
  { id: 'quality', label: 'Code Quality', to: '/quality', icon: Gauge },
  { id: 'repository', label: 'Repository', to: '/repository', icon: GitFork },
  { id: 'history', label: 'History', to: '/history', icon: History },
  { id: 'rules', label: 'Rules', to: '/rules', icon: BookOpen },
  { id: 'models', label: 'Models', to: '/models', icon: BrainCircuit },
  { id: 'settings', label: 'Settings', to: '/settings', icon: Settings },
  { id: 'design-system', label: 'Design System', to: '/design-system', icon: Palette },
]

/**
 * Cmd/Ctrl+K palette. Jumps between pages, samples, real findings from the
 * current report, and - only when they'd actually do something real right
 * now - "run a repo scan" (only offered once a repo URL is set) and
 * "open the assistant". Every item here either navigates to a route that
 * exists or triggers a real, already-wired state action - never a stub.
 */
export function CommandPalette({ open, onClose, onOpenAssistant }) {
  const navigate = useNavigate()
  const { samples, loadSample, report, jump, activeFinding, repoUrl, runRepoScan } = useAppState()
  const [query, setQuery] = useState('')
  const [activeIdx, setActiveIdx] = useState(0)
  const inputRef = useRef(null)

  useEffect(() => {
    if (open) { setQuery(''); setActiveIdx(0); setTimeout(() => inputRef.current?.focus(), 0) }
  }, [open])

  const items = useMemo(() => {
    const q = query.trim().toLowerCase()
    const pageItems = PAGES.map((p) => ({
      key: `page-${p.id}`, group: 'Pages', label: p.label, Icon: p.icon,
      run: () => { navigate(p.to); onClose() },
    }))
    const sampleItems = samples.map((s) => ({
      key: `sample-${s.id}`, group: 'Samples', label: `Analyze: ${s.label}`, Icon: FileCode,
      run: () => { loadSample(s); navigate('/analyze'); onClose() },
    }))
    const findingItems = (report?.findings || []).map((f) => ({
      key: `finding-${f.id}`, group: 'Findings in current analysis', label: `${f.title} — line ${f.line}`, Icon: AlertTriangle,
      run: () => { jump(f); navigate('/analyze'); onClose() },
    }))
    const actionItems = []
    if (onOpenAssistant) {
      actionItems.push({
        key: 'action-assistant', group: 'Actions', label: 'Open the Assistant', Icon: MessageSquare,
        run: () => { onOpenAssistant(); onClose() },
      })
    }
    if (repoUrl?.trim()) {
      actionItems.push({
        key: 'action-scan-repo', group: 'Actions', label: `Scan repository: ${repoUrl}`, Icon: PlayCircle,
        run: () => { navigate('/repository'); runRepoScan(); onClose() },
      })
    }
    if (activeFinding) {
      actionItems.push({
        key: 'action-diff-review', group: 'Actions', label: `Review diff: ${activeFinding.title}`, Icon: GitCompare,
        run: () => { navigate('/diff-review'); onClose() },
      })
    }
    const all = [...actionItems, ...pageItems, ...sampleItems, ...findingItems]
    if (!q) return all
    return all.filter((i) => i.label.toLowerCase().includes(q))
  }, [query, samples, report, loadSample, jump, navigate, onClose, onOpenAssistant, repoUrl, runRepoScan, activeFinding])

  useEffect(() => {
    if (!open) return
    const onKeyDown = (e) => {
      if (e.key === 'Escape') { onClose(); return }
      if (e.key === 'ArrowDown') { e.preventDefault(); setActiveIdx((i) => Math.min(i + 1, items.length - 1)) }
      if (e.key === 'ArrowUp') { e.preventDefault(); setActiveIdx((i) => Math.max(i - 1, 0)) }
      if (e.key === 'Enter') { e.preventDefault(); items[activeIdx]?.run() }
    }
    document.addEventListener('keydown', onKeyDown, true)
    return () => document.removeEventListener('keydown', onKeyDown, true)
  }, [open, items, activeIdx, onClose])

  if (!open) return null

  let lastGroup = null

  return createPortal(
    <div className="fixed inset-0 z-50 flex items-start justify-center pt-24">
      <div className="absolute inset-0 bg-[var(--app-overlay)]" onClick={onClose} aria-hidden="true" />
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Command palette"
        className="relative z-10 w-full max-w-lg overflow-hidden rounded-lg border border-border bg-panel shadow-[var(--app-shadow)]"
      >
        <div className="flex items-center gap-2 border-b border-border px-3 py-2.5">
          <Search className="size-4 text-dim" aria-hidden="true" />
          <input
            ref={inputRef}
            value={query}
            onChange={(e) => { setQuery(e.target.value); setActiveIdx(0) }}
            placeholder="Jump to a page, sample, or finding…"
            aria-label="Command palette search"
            className="w-full bg-transparent text-sm text-text placeholder:text-dim focus:outline-none"
          />
        </div>
        <ul role="listbox" className="max-h-80 overflow-y-auto py-1">
          {items.length === 0 && (
            <li className="px-3 py-6 text-center text-sm text-dim">No matches.</li>
          )}
          {items.map((item, idx) => {
            const showGroup = item.group !== lastGroup
            lastGroup = item.group
            return (
              <React.Fragment key={item.key}>
                {showGroup && (
                  <li className="px-3 pb-1 pt-2 text-[10px] font-semibold uppercase tracking-wide text-dim" role="presentation">
                    {item.group}
                  </li>
                )}
                <li role="option" aria-selected={idx === activeIdx}>
                  <button
                    onClick={item.run}
                    onMouseEnter={() => setActiveIdx(idx)}
                    className={`flex w-full items-center gap-2.5 px-3 py-2 text-left text-sm ${
                      idx === activeIdx ? 'bg-accent/10 text-accent' : 'text-text'
                    }`}
                  >
                    <item.Icon className="size-4 shrink-0" aria-hidden="true" />
                    <span className="truncate">{item.label}</span>
                  </button>
                </li>
              </React.Fragment>
            )
          })}
        </ul>
      </div>
    </div>,
    document.body
  )
}
