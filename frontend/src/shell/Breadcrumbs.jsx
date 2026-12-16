import React from 'react'
import { Link, useLocation } from 'react-router-dom'
import { ChevronRight } from 'lucide-react'

const LABELS = {
  '': 'Overview',
  analyze: 'Analyze',
  issues: 'Issues',
  hotspots: 'Hotspots',
  quality: 'Code Quality',
  repository: 'Repository',
  history: 'History',
  rules: 'Rules',
  models: 'Models',
  run: 'Run Code',
  settings: 'Settings',
  'design-system': 'Design System',
}

export function Breadcrumbs() {
  const { pathname } = useLocation()
  const parts = pathname.split('/').filter(Boolean)
  const crumbs = [{ to: '/', label: 'CodeGuardian' }, ...parts.map((p, i) => ({
    to: '/' + parts.slice(0, i + 1).join('/'),
    label: LABELS[p] ?? p,
  }))]

  return (
    <nav aria-label="Breadcrumb" className="flex items-center gap-1 text-xs text-dim">
      {crumbs.map((c, i) => (
        <span key={c.to} className="flex items-center gap-1">
          {i > 0 && <ChevronRight className="size-3" aria-hidden="true" />}
          {i === crumbs.length - 1 ? (
            <span className="font-medium text-muted" aria-current="page">{c.label}</span>
          ) : (
            <Link to={c.to} className="hover:text-text">{c.label}</Link>
          )}
        </span>
      ))}
    </nav>
  )
}
