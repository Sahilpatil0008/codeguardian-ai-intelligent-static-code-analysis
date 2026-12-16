import React, { useRef } from 'react'
import { cn } from './cn.js'

/**
 * Accessible tab list: roving tabindex, Left/Right/Home/End navigation,
 * aria-selected + aria-controls wired to caller-supplied panel ids.
 */
export function Tabs({ tabs, active, onChange, className }) {
  const refs = useRef([])

  const onKeyDown = (e, idx) => {
    let next = null
    if (e.key === 'ArrowRight') next = (idx + 1) % tabs.length
    else if (e.key === 'ArrowLeft') next = (idx - 1 + tabs.length) % tabs.length
    else if (e.key === 'Home') next = 0
    else if (e.key === 'End') next = tabs.length - 1
    if (next !== null) {
      e.preventDefault()
      onChange(tabs[next].id)
      refs.current[next]?.focus()
    }
  }

  return (
    <div role="tablist" className={cn('flex items-center gap-1 border-b border-border', className)}>
      {tabs.map((t, idx) => {
        const selected = t.id === active
        return (
          <button
            key={t.id}
            ref={(el) => (refs.current[idx] = el)}
            role="tab"
            id={`tab-${t.id}`}
            aria-selected={selected}
            aria-controls={`tabpanel-${t.id}`}
            tabIndex={selected ? 0 : -1}
            onClick={() => onChange(t.id)}
            onKeyDown={(e) => onKeyDown(e, idx)}
            className={cn(
              'relative px-3 py-2 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded-t-sm',
              selected ? 'text-text' : 'text-muted hover:text-text'
            )}
          >
            {t.label}
            {t.count != null && (
              <span className="ml-1.5 rounded-full bg-panel-2 px-1.5 py-0.5 text-[10px] tabular-nums text-muted">
                {t.count}
              </span>
            )}
            {selected && <span className="absolute inset-x-0 -bottom-px h-0.5 bg-accent rounded-full" />}
          </button>
        )
      })}
    </div>
  )
}

export function TabPanel({ id, active, children, className }) {
  if (id !== active) return null
  return (
    <div role="tabpanel" id={`tabpanel-${id}`} aria-labelledby={`tab-${id}`} className={className} tabIndex={0}>
      {children}
    </div>
  )
}
