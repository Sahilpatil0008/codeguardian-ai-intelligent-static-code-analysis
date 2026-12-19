/**
 * Minimal fixed-row-height list virtualization shared by the Issues list
 * and the repository file tree - given a total row count, a uniform row
 * height, the scrollable viewport's height and its current scrollTop,
 * returns the [start, end) index window that actually needs to be in the
 * DOM (+ a small buffer on each side so scrolling doesn't visibly pop in).
 */
export function windowedRange(totalCount, rowHeight, viewportHeight, scrollTop, buffer = 8) {
  const start = Math.max(0, Math.floor(scrollTop / rowHeight) - buffer)
  const visibleCount = Math.ceil(viewportHeight / rowHeight) + buffer * 2
  const end = Math.min(totalCount, start + visibleCount)
  return [start, end]
}
