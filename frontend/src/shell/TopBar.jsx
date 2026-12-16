import React from 'react'
import { useLocation } from 'react-router-dom'
import { Search, MessageSquareText } from 'lucide-react'
import { Kbd } from '../components/ui/Kbd.jsx'
import { Button } from '../components/ui/Button.jsx'
import { useAppState } from '../state/AppStateContext.jsx'
import { ThemeToggle } from './ThemeToggle.jsx'
import { HealthIndicator } from './HealthIndicator.jsx'

const Shield = () => (
  <svg width="22" height="22" viewBox="0 0 32 32" fill="none" aria-hidden="true">
    <defs>
      <linearGradient id="tb-lg" x1="0" y1="0" x2="1" y2="1">
        <stop offset="0" stopColor="#6366f1" /><stop offset="1" stopColor="#22d3ee" />
      </linearGradient>
    </defs>
    <path fill="url(#tb-lg)" d="M16 2l12 5v8c0 7.5-5 12.5-12 15C9 27.5 4 22.5 4 15V7z" />
    <path fill="#0b1020" d="M14.5 20.5l-4.2-4.2 2-2 2.2 2.2 5.2-5.2 2 2z" />
  </svg>
)

export function TopBar({ onOpenPalette, onToggleAssistant }) {
  const { filename, language, repoUrl } = useAppState()
  const { pathname } = useLocation()
  const onRepoPages = pathname.startsWith('/repository')

  return (
    <header className="flex h-14 shrink-0 items-center gap-4 border-b border-border bg-bg-soft px-4">
      <div className="flex items-center gap-2.5">
        <Shield />
        <div className="leading-tight">
          <div className="text-sm font-semibold text-text">
            CodeGuardian <span className="bg-gradient-to-r from-accent to-accent-2 bg-clip-text text-transparent">AI</span>
          </div>
          <div className="text-[10px] text-dim">Static Analysis &amp; Bug Prediction</div>
        </div>
      </div>

      <div className="hidden items-center gap-1.5 rounded-full border border-border-lite bg-panel-2 px-2.5 py-1 text-xs text-muted sm:flex">
        {onRepoPages ? (
          <span className="truncate max-w-56">{repoUrl || 'No repository scanned yet'}</span>
        ) : (
          <>
            <span className="truncate max-w-40 font-mono">{filename}</span>
            <span className="rounded bg-panel px-1.5 py-0.5 text-[10px] uppercase text-dim">{language}</span>
          </>
        )}
      </div>

      <button
        onClick={onOpenPalette}
        className="ml-auto flex min-w-0 max-w-xs flex-1 items-center gap-2 rounded-md border border-border-lite bg-panel-2 px-3 py-1.5 text-xs text-dim hover:text-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      >
        <Search className="size-3.5 shrink-0" aria-hidden="true" />
        <span className="flex-1 truncate text-left">Search pages, samples, findings…</span>
        <span className="hidden shrink-0 sm:inline-flex"><Kbd>⌘K</Kbd></span>
      </button>

      <Button variant="ghost" size="sm" className="shrink-0" onClick={onToggleAssistant}>
        <MessageSquareText className="size-4" aria-hidden="true" />
        <span className="hidden md:inline">Assistant</span>
      </Button>
      <div className="shrink-0"><HealthIndicator /></div>
      <div className="shrink-0"><ThemeToggle /></div>
    </header>
  )
}
