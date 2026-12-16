import React from 'react'
import { Card, CardHeader, CardBody } from '../ui/Card.jsx'

const COLORS = ['var(--app-accent)', 'var(--app-accent-2)', 'var(--app-medium)', 'var(--app-low)', 'var(--app-high)']

/** `repo.languages` is { python: 0.82, javascript: 0.18, ... } - fraction of analysed files. */
export function LanguageBreakdown({ languages }) {
  const entries = Object.entries(languages || {})
  if (entries.length === 0) return null

  return (
    <Card>
      <CardHeader title="Language breakdown" subtitle="Share of analysed files" />
      <CardBody>
        <div className="flex h-2 overflow-hidden rounded-full bg-panel-2">
          {entries.map(([lang, frac], i) => (
            <div key={lang} style={{ width: `${frac * 100}%`, background: COLORS[i % COLORS.length] }} />
          ))}
        </div>
        <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
          {entries.map(([lang, frac], i) => (
            <span key={lang} className="inline-flex items-center gap-1.5">
              <span className="size-2 rounded-full" style={{ background: COLORS[i % COLORS.length] }} />
              {lang} <b className="text-text">{Math.round(frac * 100)}%</b>
            </span>
          ))}
        </div>
      </CardBody>
    </Card>
  )
}
