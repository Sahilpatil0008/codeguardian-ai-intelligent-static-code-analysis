import React from 'react'
import { cn } from './cn.js'

export function EmptyState({ icon: Icon, title, description, action, className }) {
  return (
    <div className={cn('flex flex-col items-center justify-center gap-3 px-6 py-16 text-center', className)}>
      {Icon && (
        <div className="flex size-12 items-center justify-center rounded-full bg-panel-2 text-muted">
          <Icon className="size-6" aria-hidden="true" />
        </div>
      )}
      <h3 className="text-sm font-semibold text-text">{title}</h3>
      {description && <p className="max-w-sm text-sm text-muted">{description}</p>}
      {action && <div className="mt-1">{action}</div>}
    </div>
  )
}
