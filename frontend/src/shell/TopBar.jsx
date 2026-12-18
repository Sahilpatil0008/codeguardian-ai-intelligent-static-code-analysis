import React from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { Search, MessageSquareText, ShieldCheck } from 'lucide-react'
import { Kbd } from '../components/ui/Kbd.jsx'
import { Button } from '../components/ui/Button.jsx'
import { useAppState } from '../state/AppStateContext.jsx'
import { ThemeToggle } from './ThemeToggle.jsx'
import { HealthIndicator } from './HealthIndicator.jsx'
import { Logo } from '../components/ui/Logo.jsx'

export function TopBar({ onOpenPalette, onToggleAssistant }) {
  const { filename, language, repoUrl, runAnalysis } = useAppState()
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const onRepoPages = pathname.startsWith('/repository')

  return (
    <header className="flex h-[48px] shrink-0 items-center gap-3 border-b border-border bg-panel px-4">
      <div className="flex items-center gap-2 text-sm font-semibold text-text">
        <Logo size={20} />
        CodeGuardian AI
      </div>

      <div className="hidden items-center gap-1.5 rounded-md border border-border-lite bg-panel-2 px-2.5 py-1 text-xs text-muted sm:flex">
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

      <div className="shrink-0"><HealthIndicator /></div>

      <Button variant="ghost" size="sm" className="shrink-0" onClick={onToggleAssistant}>
        <MessageSquareText className="size-4" aria-hidden="true" />
        <span className="hidden md:inline">Assistant</span>
      </Button>

      <Button
        variant="primary" size="sm" className="shrink-0"
        onClick={() => { navigate('/analyze'); runAnalysis?.() }}
      >
        <ShieldCheck className="size-4" aria-hidden="true" />
        Analyze code
      </Button>

      <div className="shrink-0"><ThemeToggle /></div>
    </header>
  )
}
