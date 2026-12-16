import React from 'react'
import { Check } from 'lucide-react'
import { cn } from './cn.js'

export const Checkbox = React.forwardRef(function Checkbox({ className, label, ...props }, ref) {
  return (
    <label className={cn('inline-flex cursor-pointer items-center gap-2 text-sm text-text', className)}>
      <span className="relative inline-flex">
        <input ref={ref} type="checkbox" className="peer sr-only" {...props} />
        <span
          aria-hidden="true"
          className={cn(
            'flex size-4 items-center justify-center rounded border border-border-lite bg-panel-2',
            'peer-checked:border-accent peer-checked:bg-accent peer-checked:[&>svg]:opacity-100',
            'peer-focus-visible:ring-2 peer-focus-visible:ring-accent peer-focus-visible:ring-offset-1 peer-focus-visible:ring-offset-bg'
          )}
        >
          <Check className="size-3 text-white opacity-0" />
        </span>
      </span>
      {label}
    </label>
  )
})
