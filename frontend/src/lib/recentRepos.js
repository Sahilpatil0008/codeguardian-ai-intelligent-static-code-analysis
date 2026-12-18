/**
 * "Recently scanned" repositories, local to this browser only (no backend
 * endpoint lists scans across all repos - /api/repository/history needs a
 * specific url). Populated client-side the moment a scan completes, so the
 * Repository empty state has something real to show instead of dead space.
 */
const STORAGE_KEY = 'cg-recent-repos'
const MAX_ENTRIES = 8

export function getRecentRepos() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    return raw ? JSON.parse(raw) : []
  } catch {
    return []
  }
}

export function addRecentRepo(entry) {
  try {
    const existing = getRecentRepos().filter((r) => r.url !== entry.url)
    const next = [{ ...entry, ts: Date.now() }, ...existing].slice(0, MAX_ENTRIES)
    localStorage.setItem(STORAGE_KEY, JSON.stringify(next))
    return next
  } catch {
    return getRecentRepos()
  }
}
