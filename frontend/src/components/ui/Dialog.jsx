import React from 'react'
import { createPortal } from 'react-dom'
import { X } from 'lucide-react'
import { cn } from './cn.js'
import { useFocusTrap } from './useFocusTrap.js'
import { IconButton } from './Button.jsx'

export function Dialog({ open, onClose, title, children, className, footer }) {
  const ref = useFocusTrap(open, onClose)
  if (!open) return null

  return createPortal(
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <div
        className="absolute inset-0 bg-[var(--app-overlay)]"
        onClick={onClose}
        aria-hidden="true"
      />
      <div
        ref={ref}
        role="dialog"
        aria-modal="true"
        aria-labelledby="dialog-title"
        className={cn(
          'relative z-10 w-full max-w-lg rounded-lg border border-border bg-panel shadow-[var(--app-shadow)]',
          className
        )}
      >
        <div className="flex items-center justify-between border-b border-border px-4 py-3">
          <h2 id="dialog-title" className="text-sm font-semibold text-text">{title}</h2>
          <IconButton aria-label="Close dialog" size="sm" onClick={onClose}>
            <X className="size-4" />
          </IconButton>
        </div>
        <div className="p-4">{children}</div>
        {footer && <div className="border-t border-border px-4 py-3">{footer}</div>}
      </div>
    </div>,
    document.body
  )
}
