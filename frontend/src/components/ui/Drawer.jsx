import React from 'react'
import { createPortal } from 'react-dom'
import { X } from 'lucide-react'
import { cn } from './cn.js'
import { useFocusTrap } from './useFocusTrap.js'
import { IconButton } from './Button.jsx'

/**
 * Side panel, slides from the right. Used for the issue detail pane on
 * small screens, Assistant, etc. `rootClassName` hides the WHOLE drawer
 * (backdrop included) at a breakpoint - putting a responsive class only on
 * the sliding panel would still leave the full-screen backdrop intercepting
 * clicks on viewports where the panel itself is hidden.
 */
export function Drawer({ open, onClose, title, children, side = 'right', widthClass = 'w-full sm:w-[420px]', rootClassName = '' }) {
  const ref = useFocusTrap(open, onClose)
  if (!open) return null

  const sideClass = side === 'right' ? 'right-0 translate-x-0' : 'left-0 translate-x-0'

  return createPortal(
    <div className={cn('fixed inset-0 z-50', rootClassName)}>
      <div className="absolute inset-0 bg-[var(--app-overlay)]" onClick={onClose} aria-hidden="true" />
      <div
        ref={ref}
        role="dialog"
        aria-modal="true"
        aria-labelledby="drawer-title"
        className={cn(
          'absolute top-0 bottom-0 flex flex-col border-border bg-panel shadow-[var(--app-shadow)]',
          side === 'right' ? 'border-l' : 'border-r',
          sideClass,
          widthClass
        )}
      >
        <div className="flex items-center justify-between border-b border-border px-4 py-3 shrink-0">
          <h2 id="drawer-title" className="text-sm font-semibold text-text">{title}</h2>
          <IconButton aria-label="Close panel" size="sm" onClick={onClose}>
            <X className="size-4" />
          </IconButton>
        </div>
        <div className="flex-1 overflow-y-auto">{children}</div>
      </div>
    </div>,
    document.body
  )
}
