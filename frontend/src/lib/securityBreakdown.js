/** Pure counting helpers for the Security Command Center - real findings in, real counts out, nothing inferred. */

export function countBy(items, keyOf) {
  const out = {}
  for (const item of items) {
    const k = keyOf(item)
    if (k == null || k === '') continue
    out[k] = (out[k] || 0) + 1
  }
  return out
}

export function securityFindings(findings) {
  return (findings || []).filter((f) => f.type === 'security')
}
