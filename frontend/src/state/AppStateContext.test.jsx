import React from 'react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { renderHook, act, waitFor } from '@testing-library/react'
import { AppStateProvider, useAppState } from './AppStateContext.jsx'

vi.mock('../api.js', async () => {
  const actual = await vi.importActual('../api.js')
  return { ...actual, fetchSamples: vi.fn().mockResolvedValue([]) }
})

beforeEach(() => {
  global.fetch = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ model_loaded: true }) })
})

/**
 * Regression test: `setActiveSample` was dropped from the context's exposed
 * `value` object at some point - only the read value `activeSample` was
 * exported, never its setter - so every caller that destructured
 * `setActiveSample` from `useAppState()` (Analyze.jsx's Editor onChange,
 * Issues.jsx's onApply) got `undefined` and threw
 * "setActiveSample is not a function" the moment it was actually called.
 * No existing test rendered enough of the app to call it, so this checks
 * the context's own exposed API surface directly and cheaply instead of
 * depending on Monaco successfully mounting in jsdom (it won't).
 */
describe('AppStateContext - exposed setters', () => {
  const wrapper = ({ children }) => <AppStateProvider>{children}</AppStateProvider>

  it('exposes setActiveSample as a real function, not undefined', async () => {
    const { result } = renderHook(() => useAppState(), { wrapper })
    await waitFor(() => expect(typeof result.current.setActiveSample).toBe('function'))
    expect(() => act(() => result.current.setActiveSample('some-id'))).not.toThrow()
    expect(result.current.activeSample).toBe('some-id')
  })

  it('every setter the pages destructure from useAppState is actually a function', async () => {
    const { result } = renderHook(() => useAppState(), { wrapper })
    const setterKeys = ['setCode', 'setFilename', 'setActiveSample', 'setError', 'setJumpLine', 'setRuntimeFinding', 'setFixAllState', 'setRepoUrl', 'setRepoReport']
    await waitFor(() => {
      for (const key of setterKeys) expect(typeof result.current[key]).toBe('function')
    })
  })
})
