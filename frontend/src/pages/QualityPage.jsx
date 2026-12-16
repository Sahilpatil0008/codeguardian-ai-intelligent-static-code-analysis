import React from 'react'
import { useNavigate } from 'react-router-dom'
import { Gauge } from 'lucide-react'
import { useAppState } from '../state/AppStateContext.jsx'
import { PageHeader } from '../shell/PageHeader.jsx'
import { EmptyState } from '../components/ui/EmptyState.jsx'
import QualityPanel from '../components/QualityPanel.jsx'

export default function QualityPage() {
  const { report } = useAppState()
  const navigate = useNavigate()

  if (!report?.quality) {
    return (
      <EmptyState
        icon={Gauge}
        title="No quality score yet"
        description="Run an analysis on the Analyze page to see the five quality dimensions here."
        action={<button className="btn btn-primary" onClick={() => navigate('/analyze')}>Go to Analyze</button>}
      />
    )
  }

  return (
    <div>
      <PageHeader title="Code Quality" subtitle="Five weighted quality dimensions computed from AST metrics — formula shown per dimension." />
      <QualityPanel quality={report.quality} />
    </div>
  )
}
