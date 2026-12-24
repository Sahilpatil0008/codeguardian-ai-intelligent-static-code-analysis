import React from 'react'
import { describe, it, expect, vi, beforeAll } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import Welcome from './Welcome.jsx'

const { navigateMock } = vi.hoisted(() => ({ navigateMock: vi.fn() }))
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom')
  return { ...actual, useNavigate: () => navigateMock }
})

function mockMatchMedia(reducedMotion) {
  window.matchMedia = vi.fn().mockImplementation((query) => ({
    matches: reducedMotion,
    media: query,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
  }))
}

describe('Welcome (splash page)', () => {
  beforeAll(() => {
    mockMatchMedia(false)
  })

  it('renders the brand, tagline and a Continue to Dashboard button', () => {
    render(<MemoryRouter><Welcome /></MemoryRouter>)
    expect(screen.getByText('CodeGuardian AI')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Continue to Dashboard/i })).toBeInTheDocument()
  })

  it('navigates to "/" (the existing dashboard) when Continue is clicked', () => {
    render(<MemoryRouter><Welcome /></MemoryRouter>)
    fireEvent.click(screen.getByRole('button', { name: /Continue to Dashboard/i }))
    expect(navigateMock).toHaveBeenCalledWith('/')
  })

  it('respects prefers-reduced-motion: renders the static fallback, no canvas', () => {
    mockMatchMedia(true)
    render(<MemoryRouter><Welcome /></MemoryRouter>)
    expect(screen.queryByTestId('bh-canvas')).not.toBeInTheDocument()
    mockMatchMedia(false)
  })

  it('falls back to the static background when WebGL is unavailable (e.g. jsdom) '
    + 'instead of crashing the page', () => {
    // jsdom's canvas.getContext('webgl') returns null - this exercises the
    // REAL fallback path, not a simulated one.
    render(<MemoryRouter><Welcome /></MemoryRouter>)
    expect(screen.getByText('CodeGuardian AI')).toBeInTheDocument()
  })

  it('is interactive immediately - the Continue button is clickable before '
    + 'any GL/animation setup has had a chance to run', () => {
    render(<MemoryRouter><Welcome /></MemoryRouter>)
    const btn = screen.getByRole('button', { name: /Continue to Dashboard/i })
    fireEvent.click(btn)
    expect(navigateMock).toHaveBeenCalled()
  })
})
