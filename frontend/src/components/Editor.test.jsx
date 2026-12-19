import React from 'react'
import { describe, it, expect, vi, beforeEach, beforeAll } from 'vitest'
import { render, act } from '@testing-library/react'

// jsdom's requestAnimationFrame resolves asynchronously via its own timer
// loop, which vitest's default (real-timer) environment doesn't reliably
// pump during a synchronous test - make it synchronous here so the Editor's
// scroll-triggered (rAF-throttled) decoration recompute is deterministic to
// test, without touching the real implementation (still real rAF in prod).
beforeAll(() => {
  window.requestAnimationFrame = (cb) => { cb(); return 0 }
  window.cancelAnimationFrame = () => {}
})
import { ShellProvider } from '../shell/ShellContext.jsx'
import Editor from './Editor.jsx'

// Monaco does not run under jsdom (web workers, real layout) - the project's
// established approach is to verify Monaco behaviour with Playwright in a
// real browser. This mock exposes exactly the editor/monaco surface
// Editor.jsx actually calls, so the DECORATION LOGIC (lazy viewport-based
// application, no truncation, line navigation) can be unit-tested directly
// without a full Monaco runtime.
let lastFakeEditor = null

vi.mock('@monaco-editor/react', () => {
  function FakeMonacoReact({ onMount, beforeMount }) {
    React.useEffect(() => {
      const monaco = {
        Range: function Range(startLine, startCol, endLine, endCol) {
          return { startLineNumber: startLine, startColumn: startCol, endLineNumber: endLine, endColumn: endCol }
        },
        editor: {
          MouseTargetType: { GUTTER_GLYPH_MARGIN: 'glyph', GUTTER_LINE_NUMBERS: 'linenum' },
          defineTheme: vi.fn(),
        },
      }
      let visibleRanges = [{ startLineNumber: 1, endLineNumber: 50 }]
      const rulerCollection = { decorations: [], set(d) { this.decorations = d } }
      const visibleCollection = { decorations: [], set(d) { this.decorations = d } }
      let collectionCallCount = 0
      const editor = {
        onDidChangeModelContent: vi.fn(),
        onMouseDown: vi.fn(),
        onDidScrollChange: (cb) => { editor._scrollCb = cb },
        getModel: () => ({ getLineCount: () => editor._lineCount }),
        getVisibleRanges: () => visibleRanges,
        createDecorationsCollection: (decos) => {
          collectionCallCount += 1
          // first call = ruler collection, second = visible collection (matches call order in Editor.jsx)
          const target = collectionCallCount === 1 ? rulerCollection : visibleCollection
          target.set(decos)
          return target
        },
        revealLineInCenter: vi.fn(),
        setPosition: vi.fn(),
        focus: vi.fn(),
        changeViewZones: (cb) => cb({ addZone: () => 'zone-1', removeZone: () => {} }),
        _lineCount: 1_000_000,
        _setVisibleRanges: (r) => { visibleRanges = r },
        _fireScroll: () => editor._scrollCb?.(),
        _rulerCollection: rulerCollection,
        _visibleCollection: visibleCollection,
      }
      lastFakeEditor = editor
      beforeMount?.(monaco)
      onMount?.(editor, monaco)
    }, [])
    return <div data-testid="fake-monaco" />
  }
  return { default: FakeMonacoReact, loader: { init: () => Promise.resolve() } }
})

function renderEditor(props) {
  return render(<ShellProvider><Editor {...props} /></ShellProvider>)
}

function makeFindings(n, lineFn = (i) => i + 1) {
  return Array.from({ length: n }, (_, i) => ({
    rule_id: `R${i}`, line: lineFn(i), severity: 'high', title: `Issue ${i}`, cwe: 'CWE-1',
  }))
}

beforeEach(() => { lastFakeEditor = null })

describe('Editor - lazy decorations (no truncation, viewport-bounded expensive styling)', () => {
  it('gives EVERY finding a ruler decoration, even with thousands of findings (never truncated)', async () => {
    const findings = makeFindings(1888, (i) => i + 1)
    await act(async () => {
      renderEditor({ code: Array.from({ length: 2000 }, (_, i) => `line ${i}`).join('\n'), findings })
    })
    expect(lastFakeEditor._rulerCollection.decorations.length).toBe(1888)
  })

  it('only decorates findings near the current viewport with the expensive per-line styling', async () => {
    const findings = makeFindings(1888, (i) => i + 1)
    await act(async () => {
      renderEditor({ code: Array.from({ length: 2000 }, (_, i) => `line ${i}`).join('\n'), findings })
    })
    // default fake viewport: lines 1-50 (+150 buffer each side) - nowhere near all 1888
    expect(lastFakeEditor._visibleCollection.decorations.length).toBeLessThan(400)
    expect(lastFakeEditor._visibleCollection.decorations.length).toBeGreaterThan(0)
  })

  it('re-applies decorations for a different viewport after scrolling', async () => {
    const findings = makeFindings(1888, (i) => i + 1)
    await act(async () => {
      renderEditor({ code: Array.from({ length: 2000 }, (_, i) => `line ${i}`).join('\n'), findings })
    })
    const firstBatch = lastFakeEditor._visibleCollection.decorations.map((d) => d.range.startLineNumber)
    act(() => {
      lastFakeEditor._setVisibleRanges([{ startLineNumber: 1500, endLineNumber: 1550 }])
      lastFakeEditor._fireScroll()
    })
    const secondBatch = lastFakeEditor._visibleCollection.decorations.map((d) => d.range.startLineNumber)
    expect(secondBatch).not.toEqual(firstBatch)
    expect(secondBatch.some((l) => l >= 1350 && l <= 1700)).toBe(true)
  })
})

describe('Editor - line navigation past line 90,000', () => {
  it('jumpToLine reveals and positions the cursor correctly for a huge line number', async () => {
    const code = Array.from({ length: 100_000 }, (_, i) => `x${i} = ${i}`).join('\n')
    const { rerender } = await act(async () => renderEditor({ code, findings: [] }))
    await act(async () => {
      rerender(<ShellProvider><Editor code={code} findings={[]} jumpToLine={{ line: 93_412, ts: Date.now() }} /></ShellProvider>)
    })
    expect(lastFakeEditor.revealLineInCenter).toHaveBeenCalledWith(93_412)
    expect(lastFakeEditor.setPosition).toHaveBeenCalledWith({ lineNumber: 93_412, column: 1 })
  })

  it('a finding at a line past 90,000 still gets a ruler decoration', async () => {
    const code = Array.from({ length: 100_000 }, (_, i) => `x${i} = ${i}`).join('\n')
    const findings = [{ rule_id: 'R1', line: 95_000, severity: 'critical', title: 'Deep finding', cwe: 'CWE-1' }]
    await act(async () => { renderEditor({ code, findings }) })
    expect(lastFakeEditor._rulerCollection.decorations[0].range.startLineNumber).toBe(95_000)
  })

  it('shows a coverage note for a chunked-analysis large file, without truncating the note to a guess', async () => {
    const code = Array.from({ length: 100_000 }, (_, i) => `x${i}`).join('\n')
    const { container } = await act(async () => renderEditor({
      code, findings: [], coverage: { total: 100_000, chunks: 5 },
    }))
    expect(container.textContent).toContain('100,000 lines')
    expect(container.textContent).toContain('100% analyzed (chunked, 5 chunks)')
  })
})
