import React from 'react'
import { useNavigate } from 'react-router-dom'
import { ShieldCheck } from 'lucide-react'
import { Logo } from '../components/ui/Logo.jsx'
import BlackHoleBackground from '../components/effects/BlackHoleBackground.jsx'
import './Welcome.css'

/**
 * Standalone splash/welcome screen - deliberately rendered OUTSIDE
 * <AppShell/> (see App.jsx's route list) so it carries none of the
 * dashboard's nav/top bar, and none of ITS OWN styling (this file's
 * Welcome.css + the background's own scoped CSS) is imported by any
 * dashboard page, so the shader/dimmed-splash look cannot leak into
 * Analyze/Repository/Overview/etc.
 *
 * Not wired as the app's forced entry point (App.jsx's "/" still goes
 * straight to the dashboard, unchanged) - this exists at /welcome as an
 * explicit, separate route per the brief ("add a new splash/welcome
 * route"), not a rename/replacement of the existing default.
 */
export default function Welcome() {
  const navigate = useNavigate()
  return (
    <div className="cg-welcome">
      <BlackHoleBackground className="cg-welcome-bg" />
      <div className="cg-welcome-scrim" />
      <div className="cg-welcome-panel">
        <div className="cg-welcome-brand">
          <Logo size={40} />
          <span className="cg-welcome-title">CodeGuardian AI</span>
        </div>
        <p className="cg-welcome-tagline">
          Intelligent static analysis and bug prediction for your code.
        </p>
        <button
          type="button"
          className="cg-welcome-continue"
          onClick={() => navigate('/')}
          autoFocus
        >
          <ShieldCheck className="size-4" aria-hidden="true" />
          Continue to Dashboard
        </button>
        <p className="cg-welcome-footnote">Runs entirely on your machine - no account, no cloud upload.</p>
      </div>
    </div>
  )
}
