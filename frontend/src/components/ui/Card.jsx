import React from 'react'
import { cn } from './cn.js'

export function Card({ className, children, ...props }) {
  return (
    <div
      className={cn('rounded-lg border border-border bg-panel shadow-[var(--app-shadow)]', className)}
      {...props}
    >
      {children}
    </div>
  )
}

export function CardHeader({ className, title, subtitle, actions, children }) {
  return (
    <div className={cn('flex items-start justify-between gap-3 border-b border-border px-4 py-3', className)}>
      <div className="min-w-0">
        {title && <h3 className="text-sm font-semibold text-text truncate">{title}</h3>}
        {subtitle && <p className="text-xs text-muted mt-0.5">{subtitle}</p>}
        {children}
      </div>
      {actions && <div className="flex items-center gap-2 shrink-0">{actions}</div>}
    </div>
  )
}

export function CardBody({ className, children }) {
  return <div className={cn('p-4', className)}>{children}</div>
}

export function CardFooter({ className, children }) {
  return <div className={cn('border-t border-border px-4 py-3', className)}>{children}</div>
}
