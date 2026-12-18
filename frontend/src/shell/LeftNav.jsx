import React from 'react'
import { NavLink } from 'react-router-dom'
import { LayoutDashboard, ShieldCheck, GitFork, Flame, History, Settings, ShieldHalf } from 'lucide-react'
import { cn } from '../components/ui/cn.js'
import { Tooltip } from '../components/ui/Tooltip.jsx'

/**
 * 56px icon-only rail (SPEC_UI_V2): logo + top-level sections. Per-project
 * views (Issues, Measures, Rules, ...) live in the 40px tab bar instead -
 * this rail never expands and never carries text labels.
 */
const ITEMS = [
  { to: '/', icon: LayoutDashboard, label: 'Overview', end: true },
  { to: '/analyze', icon: ShieldCheck, label: 'Code' },
  { to: '/repository', icon: GitFork, label: 'Repositories' },
  { to: '/hotspots', icon: Flame, label: 'Security' },
  { to: '/history', icon: History, label: 'History' },
  { to: '/settings', icon: Settings, label: 'Settings' },
]

export function LeftNav() {
  return (
    <nav aria-label="Primary" className="flex w-[56px] shrink-0 flex-col items-center border-r border-border bg-rail py-2">
      <NavLink to="/" aria-label="CodeGuardian AI home" className="mb-2 flex size-9 items-center justify-center rounded-md text-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent">
        <ShieldHalf className="size-5" aria-hidden="true" />
      </NavLink>
      <ul className="flex flex-1 flex-col items-center gap-1">
        {ITEMS.map((item) => {
          const Icon = item.icon
          return (
            <li key={item.to}>
              <Tooltip content={item.label} side="right">
                <NavLink
                  to={item.to}
                  end={item.end}
                  aria-label={item.label}
                  className={({ isActive }) =>
                    cn(
                      'flex size-9 items-center justify-center rounded-md transition-colors',
                      'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent',
                      isActive ? 'bg-accent/10 text-accent' : 'text-muted hover:bg-panel-2 hover:text-text'
                    )
                  }
                >
                  <Icon className="size-4.5" aria-hidden="true" />
                </NavLink>
              </Tooltip>
            </li>
          )
        })}
      </ul>
    </nav>
  )
}
