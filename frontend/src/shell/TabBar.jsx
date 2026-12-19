import React from 'react'
import { NavLink } from 'react-router-dom'
import { cn } from '../components/ui/cn.js'
import { useAppState } from '../state/AppStateContext.jsx'

/**
 * 40px tab bar (SPEC_UI_V2): per-project views, underline on the active
 * tab. Wired to real routes only - every tab here has a working page.
 */
const TABS = [
  { to: '/', label: 'Overview', end: true },
  { to: '/issues', label: 'Issues', count: (s) => s.report?.summary?.counts?.total },
  { to: '/hotspots', label: 'Security hotspots', count: (s) => s.report?.hotspots?.length },
  { to: '/security', label: 'Security Center', count: (s) => s.report?.summary?.counts?.by_type?.security },
  { to: '/fix-center', label: 'Fix Center' },
  { to: '/code-map', label: 'Code Map' },
  { to: '/reports', label: 'Reports' },
  { to: '/analyze', label: 'Code' },
  { to: '/quality', label: 'Measures' },
  { to: '/history', label: 'Activity' },
  { to: '/rules', label: 'Rules' },
]

export function TabBar() {
  const state = useAppState()
  return (
    <nav aria-label="Project" className="flex h-[40px] shrink-0 items-stretch gap-1 border-b border-border bg-panel px-3 overflow-x-auto">
      {TABS.map((tab) => {
        const n = tab.count?.(state)
        return (
          <NavLink
            key={tab.to}
            to={tab.to}
            end={tab.end}
            className={({ isActive }) =>
              cn(
                'flex items-center gap-1.5 border-b-2 px-3 text-[12.5px] font-medium transition-colors whitespace-nowrap',
                'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent',
                isActive ? 'border-accent text-accent' : 'border-transparent text-muted hover:text-text'
              )
            }
          >
            {tab.label}
            {!!n && <span className="tabular-nums text-[10.5px] text-dim">{n}</span>}
          </NavLink>
        )
      })}
    </nav>
  )
}
