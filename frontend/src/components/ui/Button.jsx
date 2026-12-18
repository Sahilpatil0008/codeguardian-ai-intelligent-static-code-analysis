import React from 'react'
import { Loader2 } from 'lucide-react'
import { cn } from './cn.js'

// Primary/secondary follow SPEC_UI_V2's "inverted" button: solid flat fill
// (text color on bg color, swapped - never a gradient, never a glow),
// mono uppercase label with wide tracking.
const VARIANTS = {
  primary: 'bg-text text-bg hover:brightness-110 font-mono uppercase tracking-[0.08em]',
  secondary: 'bg-transparent text-text border border-border-lite hover:bg-panel-2 font-mono uppercase tracking-[0.08em]',
  ghost: 'bg-transparent text-muted hover:bg-panel-2 hover:text-text',
  danger: 'bg-critical/10 text-critical border border-critical/40 hover:bg-critical/20',
}

const SIZES = {
  sm: 'h-7 px-2.5 text-[11.5px] gap-1.5 rounded-btn',
  md: 'h-9 px-3.5 text-[11.5px] gap-2 rounded-btn',
  lg: 'h-11 px-5 text-[11.5px] gap-2 rounded-btn',
}

/**
 * Base button primitive. Icon-only buttons MUST pass `aria-label` since
 * there is no visible text for assistive tech to read.
 */
export const Button = React.forwardRef(function Button(
  { className, variant = 'secondary', size = 'md', loading = false, disabled, children, ...props },
  ref
) {
  return (
    <button
      ref={ref}
      disabled={disabled || loading}
      className={cn(
        'inline-flex items-center justify-center font-medium transition-colors',
        'disabled:opacity-50 disabled:cursor-not-allowed',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-bg',
        VARIANTS[variant],
        SIZES[size],
        className
      )}
      {...props}
    >
      {loading && <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />}
      {children}
    </button>
  )
})

export const IconButton = React.forwardRef(function IconButton(
  { className, variant = 'ghost', size = 'md', 'aria-label': ariaLabel, children, ...props },
  ref
) {
  const dims = { sm: 'size-7', md: 'size-9', lg: 'size-11' }
  if (!ariaLabel && import.meta.env.DEV) {
    console.warn('IconButton rendered without aria-label')
  }
  return (
    <button
      ref={ref}
      aria-label={ariaLabel}
      className={cn(
        'inline-flex items-center justify-center rounded-md transition-colors',
        'disabled:opacity-50 disabled:cursor-not-allowed',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-bg',
        VARIANTS[variant] ?? VARIANTS.ghost,
        dims[size],
        className
      )}
      {...props}
    >
      {children}
    </button>
  )
})
