import { describe, it, expect, beforeEach } from 'vitest'
import { renderHook, act } from '@testing-library/react'
import { useSettings, DEFAULT_SETTINGS } from './useSettings.js'

beforeEach(() => {
  localStorage.clear()
})

describe('useSettings', () => {
  it('starts with the defaults when localStorage is empty', () => {
    const { result } = renderHook(() => useSettings())
    expect(result.current.settings).toEqual(DEFAULT_SETTINGS)
  })

  it('persists an update to localStorage and reflects it immediately', () => {
    const { result } = renderHook(() => useSettings())
    act(() => result.current.update({ maxCritical: 3 }))
    expect(result.current.settings.maxCritical).toBe(3)
    expect(JSON.parse(localStorage.getItem('cg-settings')).maxCritical).toBe(3)
  })

  it('a long-lived instance (like AppStateProvider) sees a change made by a different instance', () => {
    // Simulates the real risk: AppStateProvider mounts once for the app's
    // lifetime and must still see a change written later from the Settings
    // page's own, separate useSettings() instance.
    const longLived = renderHook(() => useSettings())
    const settingsPage = renderHook(() => useSettings())

    act(() => settingsPage.result.current.update({ repoMaxFiles: 50 }))

    expect(longLived.result.current.settings.repoMaxFiles).toBe(50)
  })

  it('reset restores defaults and is also seen by other instances', () => {
    const a = renderHook(() => useSettings())
    const b = renderHook(() => useSettings())
    act(() => a.result.current.update({ minSecurityRating: 'E' }))
    expect(b.result.current.settings.minSecurityRating).toBe('E')
    act(() => a.result.current.reset())
    expect(b.result.current.settings).toEqual(DEFAULT_SETTINGS)
  })
})
