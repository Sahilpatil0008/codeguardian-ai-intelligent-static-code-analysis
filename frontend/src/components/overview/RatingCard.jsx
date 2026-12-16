import React from 'react'
import { HelpCircle } from 'lucide-react'
import { Card, CardBody } from '../ui/Card.jsx'
import { RatingBadge } from '../ui/RatingBadge.jsx'
import { Tooltip } from '../ui/Tooltip.jsx'

/** Security / Reliability / Maintainability card: big A-E badge + count + documented formula on hover. */
export function RatingCard({ title, rating, metricLabel, metricValue, explanation }) {
  return (
    <Card>
      <CardBody className="flex items-center gap-3">
        <RatingBadge rating={rating} size="lg" />
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1 text-xs font-semibold uppercase tracking-wide text-dim">
            {title}
            <Tooltip content={explanation} side="bottom">
              <button
                type="button"
                aria-label={`How is ${title} calculated?`}
                className="text-dim hover:text-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded-full"
              >
                <HelpCircle className="size-3.5" />
              </button>
            </Tooltip>
          </div>
          <div className="mt-0.5 text-sm text-text">{metricValue} <span className="text-muted">{metricLabel}</span></div>
        </div>
      </CardBody>
    </Card>
  )
}
