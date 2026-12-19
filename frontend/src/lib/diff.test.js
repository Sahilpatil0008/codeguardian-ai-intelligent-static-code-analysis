import { describe, it, expect } from 'vitest'
import { computeLineDiff, collapseUnchanged, unifiedDiffText } from './diff.js'

describe('computeLineDiff', () => {
  it('produces same/del/add ops that reconstruct both sides exactly', () => {
    const before = 'a\nb\nc\nd\n'
    const after = 'a\nB\nc\nd\ne\n'
    const ops = computeLineDiff(before, after)
    const reconstructedBefore = ops.filter((o) => o.type !== 'add').map((o) => o.text).join('\n')
    const reconstructedAfter = ops.filter((o) => o.type !== 'del').map((o) => o.text).join('\n')
    expect(reconstructedBefore).toBe(before)
    expect(reconstructedAfter).toBe(after)
  })

  it('does not misalign on repeated-looking lines (the old greedy bug)', () => {
    // a block that repeats verbatim after one inserted line - a naive
    // "advance until mismatch, then resync forward" diff can treat the
    // entire repeated block as changed; a real LCS must not.
    const block = Array.from({ length: 20 }, (_, i) => `line${i}`).join('\n')
    const before = block
    const after = `inserted\n${block}`
    const ops = computeLineDiff(before, after)
    const sameCount = ops.filter((o) => o.type === 'same').length
    const addCount = ops.filter((o) => o.type === 'add').length
    const delCount = ops.filter((o) => o.type === 'del').length
    expect(addCount).toBe(1)
    expect(delCount).toBe(0)
    expect(sameCount).toBe(20)
  })

  it('handles identical text as all-same', () => {
    const ops = computeLineDiff('x\ny\n', 'x\ny\n')
    expect(ops.every((o) => o.type === 'same')).toBe(true)
  })
})

describe('collapseUnchanged', () => {
  it('leaves short unchanged runs untouched', () => {
    const ops = computeLineDiff('a\nb\nc\n', 'a\nB\nc\n')
    const collapsed = collapseUnchanged(ops, 3)
    expect(collapsed.some((o) => o.type === 'context')).toBe(false)
  })

  it('collapses a long interior unchanged run into one context marker', () => {
    const before = Array.from({ length: 50 }, (_, i) => `line${i}`).join('\n')
    const after = before.replace('line25', 'CHANGED')
    const ops = computeLineDiff(before, after)
    const collapsed = collapseUnchanged(ops, 3)
    const contexts = collapsed.filter((o) => o.type === 'context')
    expect(contexts.length).toBeGreaterThan(0)
    // total represented lines (context count + real rows) must still cover everything
    const total = collapsed.reduce((n, o) => n + (o.type === 'context' ? o.count : 1), 0)
    expect(total).toBe(ops.length)
  })
})

describe('unifiedDiffText', () => {
  it('produces a standard unified-diff header and body', () => {
    const text = unifiedDiffText('a.py', 'x = 1', 'x = 2', 5)
    expect(text).toContain('--- a/a.py')
    expect(text).toContain('+++ b/a.py')
    expect(text).toContain('@@ -5,1 +5,1 @@')
    expect(text).toContain('-x = 1')
    expect(text).toContain('+x = 2')
  })
})
