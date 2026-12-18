import { useCallback, useEffect, useState } from 'react'

const STORAGE_KEY = 'cg-settings'
const CHANGE_EVENT = 'cg-settings-changed'

export const DEFAULT_SETTINGS = {
  maxCritical: 0,
  minSecurityRating: 'C',
  repoMaxFiles: 100000, // effectively "no cap" - matches the current hardcoded behaviour
  repoIncludeTests: true,
  repoMaxFileSizeKb: null, // null = backend default (1 MB)
  disabledRuleIds: [], // local-only: hides matching findings in Issues/Overview lists, never changes what the engine detects
}

function load() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    return raw ? { ...DEFAULT_SETTINGS, ...JSON.parse(raw) } : { ...DEFAULT_SETTINGS }
  } catch {
    return { ...DEFAULT_SETTINGS }
  }
}

/**
 * Quality-gate thresholds and GitHub scan limits, persisted to localStorage.
 * Most consumers (Overview, Repository) remount on navigation and so always
 * read a fresh value - but AppStateContext's provider mounts once for the
 * app's entire lifetime and reads `repoMaxFiles` long after Settings might
 * have changed it, so every instance also listens for a same-tab custom
 * event (the browser's own `storage` event only fires for OTHER tabs) and
 * re-reads when any instance calls `update()`.
 */
export function useSettings() {
  const [settings, setSettings] = useState(load)

  useEffect(() => {
    const onChange = () => setSettings(load())
    window.addEventListener(CHANGE_EVENT, onChange)
    return () => window.removeEventListener(CHANGE_EVENT, onChange)
  }, [])

  const update = useCallback((patch) => {
    const next = { ...load(), ...patch }
    localStorage.setItem(STORAGE_KEY, JSON.stringify(next))
    setSettings(next)
    window.dispatchEvent(new Event(CHANGE_EVENT))
  }, [])

  const reset = useCallback(() => {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(DEFAULT_SETTINGS))
    setSettings({ ...DEFAULT_SETTINGS })
    window.dispatchEvent(new Event(CHANGE_EVENT))
  }, [])

  return { settings, update, reset }
}
