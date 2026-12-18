import React from 'react'
import { normalizeError } from './api.js'

/**
 * One error boundary class, three scopes:
 *  - "app"   full-viewport fallback (main.jsx, wraps everything once)
 *  - "page"  fills the content area under the shell (AppShell, per route -
 *            a crash on one page never takes down the top bar/nav/assistant)
 *  - "panel" small inline fallback (one panel on Analyze/Repository/etc. -
 *            a crash in Hotspots never hides Findings next to it)
 *
 * `resetKey` (optional): when it changes while the boundary is showing an
 * error, the boundary resets automatically (e.g. pass the report id so a
 * fresh analysis clears a stale panel error without a manual Retry click).
 */
export default class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props)
    this.state = { error: null }
  }

  static getDerivedStateFromError(error) {
    return { error }
  }

  componentDidCatch(error, info) {
    // full detail for developers only - never rendered to users
    console.error('[CodeGuardian] unexpected UI error:', error, info?.componentStack)
  }

  componentDidUpdate(prevProps) {
    if (this.state.error && prevProps.resetKey !== this.props.resetKey) {
      this.setState({ error: null })
    }
  }

  render() {
    if (!this.state.error) return this.props.children
    const message = normalizeError(this.state.error, 'An unexpected error occurred.')
    const retry = () => this.setState({ error: null })
    const scope = this.props.scope || 'app'

    if (scope === 'panel') {
      return (
        <div className="panel panel-error" role="alert">
          <div className="panel-error-title">⚠ {this.props.label || 'This panel'} failed to render</div>
          <p className="panel-error-text">The rest of the page is unaffected — this is a display issue only.</p>
          <pre className="panel-error-msg">{message}</pre>
          <button className="act-btn" onClick={retry}>↻ Retry</button>
        </div>
      )
    }

    if (scope === 'page') {
      return (
        <div className="panel panel-error" role="alert" style={{ margin: '24px 0' }}>
          <div className="panel-error-title">⚠ This page failed to render</div>
          <p className="panel-error-text">Your analysis data is safe — navigate to another page or retry.</p>
          <pre className="panel-error-msg">{message}</pre>
          <button className="act-btn primary" onClick={retry}>↻ Retry</button>
        </div>
      )
    }

    return (
      <div style={{ minHeight: '100vh', display: 'grid', placeItems: 'center', background: '#070b16', fontFamily: 'system-ui, sans-serif' }}>
        <div style={{ maxWidth: 460, padding: 32, border: '1px solid #2a3a5c', borderRadius: 14, background: '#0d1526', color: '#e6edf7' }}>
          <div style={{ fontSize: 28, marginBottom: 10 }}>⚠️</div>
          <h2 style={{ margin: '0 0 6px', fontSize: 17 }}>CodeGuardian encountered an unexpected error</h2>
          <p style={{ color: '#8b9bb8', fontSize: 13, margin: '0 0 12px' }}>The analysis data is safe — this is a display issue only.</p>
          <pre style={{ whiteSpace: 'pre-wrap', fontSize: 11.5, color: '#fda4af', background: '#190b10', border: '1px solid rgba(244,63,94,.3)', borderRadius: 8, padding: 10 }}>
            {message}
          </pre>
          <div style={{ display: 'flex', gap: 10, marginTop: 14 }}>
            <button onClick={retry}
                    style={{ flex: 1, padding: '9px 0', border: 0, borderRadius: 8, background: 'linear-gradient(135deg,#6366f1,#22d3ee)', color: '#fff', fontWeight: 700, cursor: 'pointer' }}>
              Retry
            </button>
            <button onClick={() => { try { localStorage.clear() } catch { /* storage may be unavailable (e.g. private browsing) */ } ; location.href = '/' }}
                    style={{ flex: 1, padding: '9px 0', borderRadius: 8, background: '#101a30', border: '1px solid #223052', color: '#c7d3e8', fontWeight: 600, cursor: 'pointer' }}>
              Return to Analysis
            </button>
          </div>
        </div>
      </div>
    )
  }
}
