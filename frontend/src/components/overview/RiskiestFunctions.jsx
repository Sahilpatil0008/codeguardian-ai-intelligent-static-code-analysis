import React from 'react'
import { Card, CardHeader } from '../ui/Card.jsx'
import { Table, THead, TRow, TH, TD } from '../ui/Table.jsx'
import { Badge } from '../ui/Badge.jsx'

const SEV_TONE = { CRITICAL: 'danger', HIGH: 'warning', MEDIUM: 'warning', LOW: 'neutral', NONE: 'neutral' }

/**
 * Hotspots table. ML probability and security severity are rendered as two
 * separate columns on purpose - the ML number is a structural signal, the
 * security severity comes from concrete rule matches, and the two must
 * never be visually merged into one score.
 */
export function RiskiestFunctions({ hotspots, onJump }) {
  const rows = hotspots.slice(0, 8)
  return (
    <Card>
      <CardHeader title="Riskiest functions" subtitle={`${hotspots.length} function(s) analysed`} />
      <div className="overflow-hidden">
        <Table>
          <THead>
            <TRow>
              <TH>Function</TH>
              <TH className="text-right">Lines</TH>
              <TH className="text-right">Complexity</TH>
              <TH className="text-right">ML probability</TH>
              <TH>Security</TH>
            </TRow>
          </THead>
          <tbody>
            {rows.map((h) => (
              <TRow key={h.name + h.line} className="cursor-pointer" onClick={() => onJump?.(h)}>
                <TD className="font-mono text-accent">{h.name}<span className="ml-1 text-dim">L{h.line}</span></TD>
                <TD className="text-right tabular-nums">{h.lines}</TD>
                <TD className="text-right tabular-nums">{h.complexity}</TD>
                <TD className="text-right tabular-nums">{Math.round(h.probability * 100)}%</TD>
                <TD className="whitespace-nowrap">
                  {h.security_findings > 0 ? (
                    <Badge tone={SEV_TONE[h.security_risk] || 'neutral'}>{h.security_risk} · {h.security_findings}</Badge>
                  ) : (
                    <span className="text-xs text-dim">none</span>
                  )}
                </TD>
              </TRow>
            ))}
          </tbody>
        </Table>
      </div>
      <p className="px-4 pb-3 pt-1 text-xs text-dim">ML probability is a structural signal, not proof of a bug.</p>
    </Card>
  )
}
