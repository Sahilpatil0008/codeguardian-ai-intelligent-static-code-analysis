import { clsx } from 'clsx'

/** Thin wrapper so every primitive imports class-merging from one place. */
export function cn(...args) {
  return clsx(...args)
}
