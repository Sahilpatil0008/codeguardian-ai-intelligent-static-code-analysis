import React from 'react'
import { ChevronDown } from 'lucide-react'
import { cn } from './cn.js'

/**
 * Wraps a native <select> (not a custom listbox) so keyboard and screen
 * reader behaviour comes free from the browser.
 */
export const Select = React.forwardRef(function Select({ className, label, options, ...props }, ref) {
  const select = (
    <div className="relative">
      <select
        ref={ref}
        className={cn(
          'h-9 w-full appearance-none rounded-md border border-border-lite bg-panel-2 pl-3 pr-8 text-sm text-text',
          'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent',
          className
        )}
        {...props}
      >
        {options?.map((o) => (
          <option key={o.value} value={o.value}>{o.label}</option>
        ))}
      </select>
      <ChevronDown className="pointer-events-none absolute right-2 top-1/2 size-4 -translate-y-1/2 text-dim" aria-hidden="true" />
    </div>
  )
  if (!label) return select
  return (
    <label className="flex flex-col gap-1 text-xs font-medium text-muted">
      {label}
      {select}
    </label>
  )
})
