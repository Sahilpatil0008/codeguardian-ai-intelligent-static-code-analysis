import React from 'react'
import { Card, CardBody } from '../ui/Card.jsx'

export function MetricCard({ label, value, sub, valueClassName = '' }) {
  return (
    <Card>
      <CardBody>
        <div className="text-xs font-semibold uppercase tracking-wide text-dim">{label}</div>
        <div className={`mt-1 text-2xl font-bold tabular-nums text-text ${valueClassName}`}>{value}</div>
        {sub && <div className="mt-0.5 text-xs text-dim">{sub}</div>}
      </CardBody>
    </Card>
  )
}
