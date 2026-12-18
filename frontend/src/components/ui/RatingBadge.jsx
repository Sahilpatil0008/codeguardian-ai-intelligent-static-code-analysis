import React from 'react'
import { cn } from './cn.js'

const COLOR = {
  A: 'bg-rating-a/15 text-rating-a border-rating-a/40',
  B: 'bg-rating-b/15 text-rating-b border-rating-b/40',
  C: 'bg-rating-c/15 text-rating-c border-rating-c/40',
  D: 'bg-rating-d/15 text-rating-d border-rating-d/40',
  E: 'bg-rating-e/15 text-rating-e border-rating-e/40',
}

const SIZE = {
  sm: 'size-6 text-xs',
  md: 'size-9 text-sm',
  lg: 'size-14 text-xl',
}

/**
 * SonarQube-style A-E rating circle. `rating` must be one of A/B/C/D/E -
 * callers compute the letter from `frontend/src/lib/ratings.js`, never here.
 */
export function RatingBadge({ rating, size = 'md', title, className }) {
  const r = (rating || 'E').toUpperCase()
  return (
    <span
      role="img"
      aria-label={title || `Rating ${r}`}
      title={title || `Rating ${r}`}
      className={cn(
        'inline-flex items-center justify-center rounded-full border-[1.5px] font-bold tabular-nums shrink-0',
        COLOR[r] ?? COLOR.E,
        SIZE[size] ?? SIZE.md,
        className
      )}
    >
      {r}
    </span>
  )
}
