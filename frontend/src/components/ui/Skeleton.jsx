import React from 'react'
import { cn } from './cn.js'

export function Skeleton({ className }) {
  return (
    <div
      aria-hidden="true"
      className={cn('animate-pulse rounded-md bg-panel-2 motion-reduce:animate-none', className)}
    />
  )
}
