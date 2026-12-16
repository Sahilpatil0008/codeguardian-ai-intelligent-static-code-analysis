import React, { useId, useState } from 'react'
import { cn } from './cn.js'

/**
 * Hover/focus tooltip. Wraps a single child; shows a floating label linked
 * via aria-describedby so screen readers announce it on focus too, not just
 * on mouse hover.
 */
export function Tooltip({ content, children, side = 'top', className }) {
  const id = useId()
  const [open, setOpen] = useState(false)
  if (!content) return children

  const sideClass = {
    top: 'bottom-full left-1/2 -translate-x-1/2 mb-1.5',
    bottom: 'top-full left-1/2 -translate-x-1/2 mt-1.5',
    left: 'right-full top-1/2 -translate-y-1/2 mr-1.5',
    right: 'left-full top-1/2 -translate-y-1/2 ml-1.5',
  }[side]

  const child = React.cloneElement(children, { 'aria-describedby': id })

  return (
    <span
      className="relative inline-flex"
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
      onFocus={() => setOpen(true)}
      onBlur={() => setOpen(false)}
    >
      {child}
      <span
        id={id}
        role="tooltip"
        className={cn(
          'pointer-events-none absolute z-50 whitespace-nowrap rounded-md border border-border-lite bg-panel-2 px-2 py-1 text-xs text-text shadow-[var(--app-shadow)] transition-opacity',
          sideClass,
          open ? 'opacity-100' : 'opacity-0',
          className
        )}
      >
        {content}
      </span>
    </span>
  )
}
