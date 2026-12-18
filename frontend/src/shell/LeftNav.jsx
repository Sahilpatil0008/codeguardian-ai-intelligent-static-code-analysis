import React from 'react'
import { NavLink } from 'react-router-dom'
import {
  LayoutDashboard, ShieldCheck, ListChecks, Flame, Gauge,
  GitFork, History, BookOpen, BrainCircuit, Settings, ChevronsLeft, ChevronsRight,
} from 'lucide-react'
import { cn } from '../components/ui/cn.js'
import { useAppState } from '../state/AppStateContext.jsx'

// "Run Code" lives inline under the editor on Analyze now (not a separate
// page) - Program Input and the running program belong next to the code.
const ITEMS = [
  { to: '/', icon: LayoutDashboard, label: 'Overview', end: true },
  { to: '/analyze', icon: ShieldCheck, label: 'Analyze' },
  { to: '/issues', icon: ListChecks, label: 'Issues', count: (s) => s.report?.summary?.counts?.total },
  { to: '/hotspots', icon: Flame, label: 'Hotspots', count: (s) => s.report?.hotspots?.length },
  { to: '/quality', icon: Gauge, label: 'Code Quality' },
  { to: '/repository', icon: GitFork, label: 'Repository' },
  { to: '/history', icon: History, label: 'History' },
  { to: '/rules', icon: BookOpen, label: 'Rules' },
  { to: '/models', icon: BrainCircuit, label: 'Models' },
  { to: '/settings', icon: Settings, label: 'Settings' },
]

export function LeftNav({ open, onToggle }) {
  const state = useAppState()
  return (
    <nav
      aria-label="Primary"
      className={cn(
        'flex shrink-0 flex-col border-r border-border bg-bg-soft transition-[width] motion-reduce:transition-none',
        open ? 'w-56' : 'w-14'
      )}
    >
      <ul className="flex-1 space-y-0.5 overflow-y-auto p-2">
        {ITEMS.map((item) => {
          const Icon = item.icon
          const { to, label, end, count } = item
          const n = count?.(state)
          return (
            <li key={to}>
              <NavLink
                to={to}
                end={end}
                title={open ? undefined : label}
                className={({ isActive }) =>
                  cn(
                    'flex items-center gap-3 rounded-md px-2.5 py-2 text-sm font-medium transition-colors',
                    'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent',
                    isActive ? 'bg-accent/10 text-accent' : 'text-muted hover:bg-panel-2 hover:text-text'
                  )
                }
              >
                <Icon className="size-4 shrink-0" aria-hidden="true" />
                {open && <span className="truncate">{label}</span>}
                {open && !!n && (
                  <span className="ml-auto rounded-full bg-panel-2 px-1.5 py-0.5 text-[10px] tabular-nums text-muted">
                    {n}
                  </span>
                )}
              </NavLink>
            </li>
          )
        })}
      </ul>
      <button
        onClick={onToggle}
        aria-label={open ? 'Collapse navigation' : 'Expand navigation'}
        className="flex items-center justify-center gap-2 border-t border-border p-2.5 text-xs text-dim hover:text-text focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      >
        {open ? <ChevronsLeft className="size-4" /> : <ChevronsRight className="size-4" />}
      </button>
    </nav>
  )
}
