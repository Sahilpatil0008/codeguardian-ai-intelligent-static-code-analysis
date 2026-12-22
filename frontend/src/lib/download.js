/** Triggers a browser file download for already-in-memory data - no server round trip needed for JSON. */
export function downloadBlob(filename, content, type = 'application/json') {
  const blob = new Blob([content], { type })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = filename
  a.click()
  URL.revokeObjectURL(a.href)
}

/** Decodes a base64-encoded binary payload (e.g. a zip bundle returned
 * inline in a JSON response) and triggers a download - same no-server-
 * round-trip approach as downloadBlob, for binary data instead of text. */
export function downloadBase64(filename, base64, type = 'application/zip') {
  const binary = atob(base64)
  const bytes = new Uint8Array(binary.length)
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i)
  downloadBlob(filename, bytes, type)
}
