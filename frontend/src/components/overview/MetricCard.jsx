import React from 'react'
import { Card, CardBody } from '../ui/Card.jsx'
import { RatingBadge } from '../ui/RatingBadge.jsx'

/** `rating` is optional - only pass one when the number naturally supports
 * an A-E quality judgement (bug risk, hotspots reviewed %). A plain count
 * (lines, functions) never gets a fabricated rating. */
export function MetricCard({ label, value, sub, valueClassName = '', rating }) {
  return (
    <Card>
      <CardBody className="flex items-center gap-3">
        {rating && <RatingBadge rating={rating} size="md" />}
        <div className="min-w-0 flex-1">
          <div className="text-xs font-semibold uppercase tracking-wide text-dim">{label}</div>
          <div className={`mt-1 text-2xl font-bold tabular-nums text-text ${valueClassName}`}>{value}</div>
          {sub && <div className="mt-0.5 text-xs text-dim truncate">{sub}</div>}
        </div>
      </CardBody>
    </Card>
  )
}
