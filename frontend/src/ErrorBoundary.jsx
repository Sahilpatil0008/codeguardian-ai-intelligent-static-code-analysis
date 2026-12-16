import React from 'react'

/** Application-level error boundary: no black screens, ever. */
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

  render() {
    if (this.state.error) {
      return (
        <div style={{ minHeight: '100vh', display: 'grid', placeItems: 'center', background: '#070b16', fontFamily: 'system-ui, sans-serif' }}>
          <div style={{ maxWidth: 460, padding: 32, border: '1px solid #2a3a5c', borderRadius: 14, background: '#0d1526', color: '#e6edf7' }}>
            <div style={{ fontSize: 28, marginBottom: 10 }}>⚠️</div>
            <h2 style={{ margin: '0 0 6px', fontSize: 17 }}>CodeGuardian encountered an unexpected error</h2>
            <p style={{ color: '#8b9bb8', fontSize: 13, margin: '0 0 12px' }}>The analysis data is safe — this is a display issue only.</p>
            <pre style={{ whiteSpace: 'pre-wrap', fontSize: 11.5, color: '#fda4af', background: '#190b10', border: '1px solid rgba(244,63,94,.3)', borderRadius: 8, padding: 10 }}>
              {String(this.state.error?.message || this.state.error)}
            </pre>
            <div style={{ display: 'flex', gap: 10, marginTop: 14 }}>
              <button onClick={() => this.setState({ error: null })}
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
    return this.props.children
  }
}
