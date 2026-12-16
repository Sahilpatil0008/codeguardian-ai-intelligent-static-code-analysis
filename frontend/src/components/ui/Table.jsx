import React from 'react'
import { cn } from './cn.js'

export function Table({ className, children }) {
  return (
    <div className="w-full overflow-x-auto">
      <table className={cn('w-full border-collapse text-sm', className)}>{children}</table>
    </div>
  )
}

export function THead({ children, className }) {
  return (
    <thead className={cn('sticky top-0 z-10 bg-panel text-xs uppercase tracking-wide text-dim', className)}>
      {children}
    </thead>
  )
}

export function TRow({ children, className, ...props }) {
  return (
    <tr className={cn('border-b border-border last:border-0 hover:bg-panel-2/60', className)} {...props}>
      {children}
    </tr>
  )
}

export function TH({ children, className, scope = 'col', ...props }) {
  return (
    <th scope={scope} className={cn('px-3 py-2 text-left font-medium', className)} {...props}>
      {children}
    </th>
  )
}

export function TD({ children, className, ...props }) {
  return (
    <td className={cn('px-3 py-2 align-middle text-text', className)} {...props}>
      {children}
    </td>
  )
}
