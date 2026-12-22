import React, { useEffect, useState } from 'react'
import { Outlet, useLocation, useNavigate } from 'react-router-dom'
import { TopBar } from './TopBar.jsx'
import { LeftNav } from './LeftNav.jsx'
import { TabBar } from './TabBar.jsx'
import { StatusBar } from './StatusBar.jsx'
import { Breadcrumbs } from './Breadcrumbs.jsx'
import { CommandPalette } from './CommandPalette.jsx'
import Assistant from '../components/Assistant.jsx'
import ErrorBoundary from '../ErrorBoundary.jsx'
import { useAppState } from '../state/AppStateContext.jsx'

export function AppShell() {
  const [paletteOpen, setPaletteOpen] = useState(false)
  const [assistantOpen, setAssistantOpen] = useState(false)
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const { code, filename, report, activeFinding, jump, repoUrl, repoReport, fixAttempts } = useAppState()
  // Phase 14: the assistant is scoped to whichever page it was opened from -
  // "repository" context never sees a (possibly stale, unrelated) single-file
  // report/code left over from the Editor, and "analyze" context never sees
  // repo fields - each gets exactly the state that's actually relevant, not
  // a single context object blending both regardless of where you are.
  const assistantScope = pathname.startsWith('/repository') ? 'repository' : 'analyze'

  useEffect(() => {
    const onKey = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        setPaletteOpen((o) => !o)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  return (
    <div className="flex h-screen bg-bg text-text">
      <LeftNav />
      <div className="flex min-h-0 flex-1 flex-col">
        <TopBar onOpenPalette={() => setPaletteOpen(true)} onToggleAssistant={() => setAssistantOpen((o) => !o)} />
        <TabBar />
        <main className="min-w-0 flex-1 overflow-y-auto">
          <div className="border-b border-border px-6 py-2">
            <Breadcrumbs />
          </div>
          <div className="p-6">
            <ErrorBoundary scope="page" resetKey={pathname}>
              <Outlet />
            </ErrorBoundary>
          </div>
        </main>
        <StatusBar />
      </div>

      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} onOpenAssistant={() => setAssistantOpen(true)} />

      <Assistant
        open={assistantOpen}
        onClose={() => setAssistantOpen(false)}
        context={assistantScope === 'repository' ? {
          scope: 'repository',
          repo: repoUrl ? { url: repoUrl, stored_id: repoReport?.stored_id } : null,
        } : {
          scope: 'analyze',
          code, filename, report, selectedFinding: activeFinding, fixAttempts,
        }}
        onAction={(a) => {
          if (a.type === 'run-code') {
            navigate('/analyze')
          } else if (a.type === 'open-fix' && a.payload) {
            jump(a.payload)
            navigate('/analyze')
          } else if (a.type === 'fix-all-security' && report?.findings?.length) {
            jump(report.findings[0])
            navigate('/analyze')
          } else if (a.type === 'open-repo') {
            navigate('/repository')
          } else if (a.type === 'open-analyze') {
            navigate('/analyze')
          }
        }}
      />
    </div>
  )
}
