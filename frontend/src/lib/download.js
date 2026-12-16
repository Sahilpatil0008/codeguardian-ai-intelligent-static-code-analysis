/** Triggers a browser file download for already-in-memory data - no server round trip needed for JSON. */
export function downloadBlob(filename, content, type = 'application/json') {
  const blob = new Blob([content], { type })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = filename
  a.click()
  URL.revokeObjectURL(a.href)
}
