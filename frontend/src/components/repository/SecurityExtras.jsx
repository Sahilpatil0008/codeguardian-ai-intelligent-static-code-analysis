import React from 'react'
import { KeyRound, PackageSearch } from 'lucide-react'
import { Card, CardHeader, CardBody } from '../ui/Card.jsx'
import { Badge } from '../ui/Badge.jsx'

/**
 * Two repo-wide passes that are deliberately separate from the per-file
 * static-analysis findings: a secrets scan across EVERY text file (not
 * just source), and an OSV.dev dependency vulnerability check. Both are
 * clearly labelled as their own kind of signal, not security rule findings.
 */
export function SecurityExtras({ secrets, dependencies }) {
  if (!secrets && !dependencies) return null

  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
      {secrets && (
        <Card>
          <CardHeader
            title={<span className="inline-flex items-center gap-1.5"><KeyRound className="size-4" /> Secrets scan</span>}
            subtitle="Every text file in the repo, not only source code"
          />
          <CardBody>
            {secrets.count === 0 ? (
              <p className="text-sm text-muted">No secret-shaped literals found.</p>
            ) : (
              <ul className="space-y-1.5 text-sm">
                {secrets.findings.slice(0, 8).map((f, i) => (
                  <li key={i} className="flex items-center justify-between gap-2 font-mono text-xs">
                    <span className="truncate text-text">{f.file}:{f.line}</span>
                    <span className="truncate text-muted">{f.snippet}</span>
                  </li>
                ))}
                {secrets.count > 8 && <li className="text-xs text-muted">+ {secrets.count - 8} more</li>}
              </ul>
            )}
          </CardBody>
        </Card>
      )}

      {dependencies && (
        <Card>
          <CardHeader
            title={<span className="inline-flex items-center gap-1.5"><PackageSearch className="size-4" /> Dependency check</span>}
            subtitle={
              dependencies.source === 'osv.dev'
                ? `OSV.dev · ${dependencies.checked} pinned dependenc${dependencies.checked === 1 ? 'y' : 'ies'} checked`
                : 'Offline fallback — OSV.dev was unreachable'
            }
          />
          <CardBody>
            {dependencies.source === 'offline' ? (
              <p className="text-sm text-muted">{dependencies.note}</p>
            ) : dependencies.checked === 0 ? (
              <p className="text-sm text-muted">{dependencies.note}</p>
            ) : dependencies.vulnerable.length === 0 ? (
              <p className="text-sm text-muted">No known vulnerabilities in the checked dependencies.</p>
            ) : (
              <ul className="space-y-2 text-sm">
                {dependencies.vulnerable.map((v, i) => (
                  <li key={i}>
                    <div className="flex items-center gap-2">
                      <Badge tone="danger">{v.name}@{v.version}</Badge>
                      <span className="text-xs text-muted">{v.file}</span>
                    </div>
                    <div className="mt-1 text-xs text-muted">
                      {v.vulns.map((vv) => vv.id).join(', ')}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </CardBody>
        </Card>
      )}
    </div>
  )
}
