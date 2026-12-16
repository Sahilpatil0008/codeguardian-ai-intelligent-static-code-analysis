import React from 'react'
import { useAppState } from '../state/AppStateContext.jsx'
import { PageHeader } from '../shell/PageHeader.jsx'
import RunPanel from '../components/RunPanel.jsx'

export default function RunCode() {
  const { code, filename, setRuntimeFinding } = useAppState()
  return (
    <div>
      <PageHeader
        title="Restricted execution"
        subtitle="Process-level isolation only (timeout, memory cap, scrubbed env, no network) — not a hardened sandbox."
      />
      <RunPanel code={code} filename={filename} onRuntimeError={setRuntimeFinding} />
    </div>
  )
}
