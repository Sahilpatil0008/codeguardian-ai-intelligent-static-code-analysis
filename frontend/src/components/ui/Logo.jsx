import React from 'react'

/**
 * Brand mark: a flat shield silhouette (teal, the one accent colour the
 * app uses anywhere) with a code-bracket `</>` cut-out rendered in the
 * current background colour - no gradient, no glow, no second colour.
 * Used in the icon rail, top bar, Overview empty state and the favicon
 * (which duplicates this path as a static data: URI, since a favicon
 * can't read CSS variables).
 */
export function Logo({ size = 22, className }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" fill="none" aria-hidden="true" className={className}>
      <path fill="var(--app-accent)" d="M16 2l12 5v8c0 7.5-5 12.5-12 15C9 27.5 4 22.5 4 15V7z" />
      <path
        d="M14 11.5 9.5 16 14 20.5 M17.6 9.5 14.4 22.5 M18 11.5 22.5 16 18 20.5"
        stroke="var(--app-bg)"
        strokeWidth="2.1"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}
