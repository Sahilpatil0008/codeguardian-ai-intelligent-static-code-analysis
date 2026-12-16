import React from 'react'
import { cn } from './cn.js'

export function Kbd({ children, className }) {
  return (
    <kbd
      className={cn(
        'inline-flex min-w-[1.4em] items-center justify-center rounded border border-border-lite bg-panel-2 px-1.5 py-0.5 font-mono text-[11px] text-muted',
        className
      )}
    >
      {children}
    </kbd>
  )
}
