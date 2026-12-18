import React from 'react'
import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import ErrorBoundary from './ErrorBoundary.jsx'

function Boom() {
  throw new Error('kaboom')
}

describe('ErrorBoundary', () => {
  it('panel scope: isolates a crash to one panel, never a blank/raw screen', () => {
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {})
    render(
      <div>
        <div data-testid="sibling">I should still render</div>
        <ErrorBoundary scope="panel" label="Hotspots">
          <Boom />
        </ErrorBoundary>
      </div>
    )
    expect(screen.getByTestId('sibling')).toBeInTheDocument()
    expect(screen.getByText(/Hotspots failed to render/)).toBeInTheDocument()
    expect(screen.getByText('kaboom')).toBeInTheDocument()
    spy.mockRestore()
  })

  it('page scope: shows a retry affordance distinct from the panel fallback', () => {
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {})
    render(
      <ErrorBoundary scope="page">
        <Boom />
      </ErrorBoundary>
    )
    expect(screen.getByText(/This page failed to render/)).toBeInTheDocument()
    spy.mockRestore()
  })

  it('retry clears the error and re-renders children', () => {
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {})
    let shouldThrow = true
    function Flaky() {
      if (shouldThrow) throw new Error('once')
      return <div data-testid="recovered">back</div>
    }
    render(
      <ErrorBoundary scope="panel" label="Thing">
        <Flaky />
      </ErrorBoundary>
    )
    expect(screen.getByText(/Thing failed to render/)).toBeInTheDocument()
    shouldThrow = false
    fireEvent.click(screen.getByText('↻ Retry'))
    expect(screen.getByTestId('recovered')).toBeInTheDocument()
    spy.mockRestore()
  })

  it('resetKey change clears a stale error without a manual click', () => {
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {})
    function Child({ broken }) {
      if (broken) throw new Error('stale')
      return <div data-testid="ok">ok</div>
    }
    const { rerender } = render(
      <ErrorBoundary scope="panel" label="Thing" resetKey="a">
        <Child broken />
      </ErrorBoundary>
    )
    expect(screen.getByText(/Thing failed to render/)).toBeInTheDocument()
    rerender(
      <ErrorBoundary scope="panel" label="Thing" resetKey="b">
        <Child broken={false} />
      </ErrorBoundary>
    )
    expect(screen.getByTestId('ok')).toBeInTheDocument()
    spy.mockRestore()
  })

  it('never renders [object Object] for a non-Error thrown value', () => {
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {})
    function ThrowsObject() {
      throw { weird: 'thing' }
    }
    render(
      <ErrorBoundary scope="panel" label="Thing">
        <ThrowsObject />
      </ErrorBoundary>
    )
    expect(screen.queryByText('[object Object]')).not.toBeInTheDocument()
    spy.mockRestore()
  })
})
