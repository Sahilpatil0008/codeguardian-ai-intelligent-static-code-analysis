import React, { useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import MonacoReact, { loader } from '@monaco-editor/react'
import { useThemeContext } from '../shell/ShellContext.jsx'
import { InlineReviewCard } from './codeviewer/InlineReviewCard.jsx'
import { FindingsRail } from './codeviewer/FindingsRail.jsx'
import { registerStaticCompletions } from '../lib/monacoCompletions.js'

/**
 * Monaco code editor (v15+) - virtualized: handles 100k+ lines by rendering
 * only the visible rows. Loaded from the Monaco CDN by @monaco-editor/react;
 * if the CDN is unreachable, falls back to a plain textarea (same props).
 *
 * CodeRabbit-style inline review: clicking a flagged line's glyph-margin icon
 * opens an inline comment card (a real Monaco view zone, not an absolutely
 * positioned overlay, so it reflows with the code like a real PR comment).
 * "Explain"/"Suggest fix" escalate to the caller (open the full detail pane
 * elsewhere); "Dismiss" only closes the card for this session - the
 * underlying finding is still real and still flagged in the gutter/rail.
 *
 * Props: code, onChange, findings[], activeFindingId, jumpToLine{line,ts},
 *        filename, language (display name), readOnly,
 *        onExplain(finding), onSuggestFix(finding)
 */

const MONACO_LANG = {
  python: 'python', javascript: 'javascript', typescript: 'typescript',
  tsx: 'typescript', cpp: 'cpp', c: 'c',
}
const SEV_CLASS = { critical: 'mc-critical', high: 'mc-high', medium: 'mc-medium', low: 'mc-low' }
const SEV_COLOR = { critical: '#f28b8b', high: '#efa868', medium: '#e9c96b', low: '#82b8e8' }

export default function Editor({
  code, onChange, findings = [], activeFindingId, jumpToLine, filename, language,
  readOnly = false, onExplain, onSuggestFix, height = 560, coverage,
}) {
  const editorRef = useRef(null)
  const monacoRef = useRef(null)
  const [failed, setFailed] = useState(false)
  const [mounted, setMounted] = useState(false)
  const [openKeys, setOpenKeys] = useState(() => new Set())
  const [, bumpZoneVersion] = useState(0)
  const findingsRef = useRef(findings)
  const activeRef = useRef(activeFindingId)
  const zoneIdsRef = useRef(new Map())   // key -> Monaco view zone id
  const zoneNodesRef = useRef(new Map()) // key -> DOM node portaled into
  const rulerDecorationsRef = useRef(null)    // all findings, ruler-only (cheap at any count)
  const visibleDecorationsRef = useRef(null)  // viewport + buffer only (the expensive per-line styling)
  const rafRef = useRef(null)
  const { theme } = useThemeContext()
  findingsRef.current = findings
  activeRef.current = activeFindingId

  const monacoLang = MONACO_LANG[language] || 'python'
  const lineCount = code ? code.split('\n').length : 0
  const bigFile = lineCount > 3000
  const keyOf = (f) => `${f.rule_id}:${f.line}`

  // CDN failure detection -> textarea fallback
  useEffect(() => {
    let done = false
    const t = setTimeout(() => { if (!done && !editorRef.current) setFailed(true) }, 9000)
    loader.init().then(() => { done = true; clearTimeout(t) }).catch(() => { setFailed(true); clearTimeout(t) })
    return () => clearTimeout(t)
  }, [])

  const handleMount = (editor, monaco) => {
    editorRef.current = editor
    monacoRef.current = monaco
    setMounted(true)
    editor.onDidChangeModelContent(() => onChange && onChange(editor.getValue()))
    editor.onMouseDown((e) => {
      const isGutter = e.target.type === monaco.editor.MouseTargetType.GUTTER_GLYPH_MARGIN ||
        e.target.type === monaco.editor.MouseTargetType.GUTTER_LINE_NUMBERS
      if (!isGutter || !e.target.position) return
      const line = e.target.position.lineNumber
      const f = findingsRef.current.find((x) => line >= x.line && line <= (x.end_line || x.line))
      if (!f) return
      setOpenKeys((s) => {
        const next = new Set(s)
        const key = keyOf(f)
        next.has(key) ? next.delete(key) : next.add(key)
        return next
      })
    })
    // Lazy decorations: re-apply (rAF-throttled) whenever the visible range
    // changes, so scrolling through a file with thousands of findings never
    // has to recompute/re-render decorations for findings nowhere near the
    // viewport. See applyVisibleDecorationsRef below.
    editor.onDidScrollChange(() => {
      if (rafRef.current) return
      rafRef.current = requestAnimationFrame(() => {
        rafRef.current = null
        applyVisibleDecorationsRef.current?.()
      })
    })
  }

  const beforeMount = (monaco) => {
    registerStaticCompletions(monaco)
    monaco.editor.defineTheme('cg-dark', {
      base: 'vs-dark', inherit: true,
      rules: [
        { token: 'comment', foreground: '5c6b85', fontStyle: 'italic' },
        { token: 'keyword', foreground: '25b5c8' },
        { token: 'string', foreground: '7cc5e8' },
        { token: 'number', foreground: 'e9c96b' },
      ],
      colors: {
        'editor.background': '#0a0d18',
        'editorLineNumber.foreground': '#3c4761',
        'editorLineNumber.activeForeground': '#25b5c8',
        'editor.lineHighlightBackground': '#12172788',
        'editorCursor.foreground': '#25b5c8',
        'editorIndentGuide.background1': '#1a2334',
      },
    })
    monaco.editor.defineTheme('cg-light', {
      base: 'vs', inherit: true,
      rules: [
        { token: 'comment', foreground: '8a94a6', fontStyle: 'italic' },
        { token: 'keyword', foreground: '0a7c8c' },
        { token: 'string', foreground: '0f766e' },
        { token: 'number', foreground: 'b45309' },
      ],
      colors: {
        'editor.background': '#ffffff',
        'editorLineNumber.foreground': '#b6bfd1',
        'editorLineNumber.activeForeground': '#0a7c8c',
        'editor.lineHighlightBackground': '#f4f6fb',
        'editorCursor.foreground': '#0a7c8c',
        'editorIndentGuide.background1': '#eef1f8',
      },
    })
  }

  // Lazy decorations (findings can number in the thousands on a repo-scale
  // analysis): two separate decoration collections instead of one.
  //   - ruler: EVERY finding, but only a cheap overview-ruler mark (no glyph,
  //     no hover text, no line class) - this is what keeps the "bird's eye"
  //     view of issue density down the whole file, at any finding count.
  //   - visible: the expensive per-line styling (tint, gutter glyph, hover
  //     markdown), computed only for findings within the current viewport
  //     (+ a buffer) - recomputed on scroll, never on the full set.
  // No finding is ever dropped/truncated (unlike the old `.slice(0, 300)`) -
  // every finding gets its ruler mark; only the expensive styling is lazy.
  const DECORATION_LINE_BUFFER = 150

  const applyVisibleDecorations = () => {
    const editor = editorRef.current, monaco = monacoRef.current
    if (!editor || !monaco) return
    const model = editor.getModel()
    if (!model) return

    const rulerDecos = findingsRef.current.map((f) => ({
      range: new monaco.Range(f.line, 1, f.end_line || f.line, 1),
      options: { overviewRuler: { color: SEV_COLOR[f.severity] || '#e9c96b', position: 4 } },
    }))
    if (!rulerDecorationsRef.current) rulerDecorationsRef.current = editor.createDecorationsCollection(rulerDecos)
    else rulerDecorationsRef.current.set(rulerDecos)

    const visibleRanges = editor.getVisibleRanges()
    const top = visibleRanges.length ? Math.max(1, visibleRanges[0].startLineNumber - DECORATION_LINE_BUFFER) : 1
    const bottom = visibleRanges.length
      ? Math.min(model.getLineCount(), visibleRanges[visibleRanges.length - 1].endLineNumber + DECORATION_LINE_BUFFER)
      : model.getLineCount()

    const decos = findingsRef.current
      .filter((f) => f.line >= top && f.line <= bottom)
      .map((f) => ({
        range: new monaco.Range(f.line, 1, f.end_line || f.line, 1),
        options: {
          isWholeLine: true,
          className: SEV_CLASS[f.severity] || 'mc-medium',
          glyphMarginHoverMessage: { value: `**${(f.severity || '').toUpperCase()}** ${f.title} (${f.cwe || f.rule_id}) — click to review` },
          glyphMarginClassName: `mc-glyph-dot mc-glyph-${f.severity}`,
          linesDecorationsClassName: `mc-line-${f.severity}`,
        },
      }))
    const active = findingsRef.current.find((f) => f.rule_id + f.line === activeRef.current)
    if (active) {
      decos.push({
        range: new monaco.Range(active.line, 1, active.end_line || active.line, 1),
        options: { isWholeLine: true, className: 'mc-active', linesDecorationsClassName: 'mc-line-active' },
      })
    }
    if (!visibleDecorationsRef.current) visibleDecorationsRef.current = editor.createDecorationsCollection(decos)
    else visibleDecorationsRef.current.set(decos)
  }
  const applyVisibleDecorationsRef = useRef(applyVisibleDecorations)
  applyVisibleDecorationsRef.current = applyVisibleDecorations

  useEffect(() => {
    applyVisibleDecorationsRef.current?.()
  }, [findings, activeFindingId, mounted])

  useEffect(() => () => { if (rafRef.current) cancelAnimationFrame(rafRef.current) }, [])

  // open review cards -> Monaco view zones (real reflowing space, not an overlay)
  useEffect(() => {
    const editor = editorRef.current, monaco = monacoRef.current
    if (!editor || !monaco) return
    const current = zoneIdsRef.current
    editor.changeViewZones((accessor) => {
      for (const [key, id] of [...current.entries()]) {
        if (!openKeys.has(key)) {
          accessor.removeZone(id)
          current.delete(key)
          zoneNodesRef.current.delete(key)
        }
      }
      for (const key of openKeys) {
        if (current.has(key)) continue
        const f = findingsRef.current.find((x) => keyOf(x) === key)
        if (!f) continue
        const domNode = document.createElement('div')
        // Monaco's .view-lines text layer otherwise sits above the zone and
        // swallows clicks meant for the portaled card, even though the zone
        // visually reflows the code correctly - this is a known Monaco view
        // zone gotcha, not a CSS layering mistake on our side.
        domNode.style.zIndex = '10'
        domNode.style.position = 'relative'
        const zoneId = accessor.addZone({ afterLineNumber: f.end_line || f.line, heightInPx: 110, domNode })
        current.set(key, zoneId)
        zoneNodesRef.current.set(key, domNode)
      }
    })
    bumpZoneVersion((n) => n + 1)
  }, [openKeys, findings, mounted])

  // jump to line
  useEffect(() => {
    const editor = editorRef.current
    if (!jumpToLine || !editor) return
    editor.revealLineInCenter(jumpToLine.line)
    editor.setPosition({ lineNumber: jumpToLine.line, column: 1 })
    editor.focus()
  }, [jumpToLine])

  const railFindings = useMemo(() => {
    const seen = new Set()
    return findings.filter((f) => {
      if (seen.has(f.line)) return false
      seen.add(f.line)
      return true
    })
  }, [findings])

  const portals = [...zoneNodesRef.current.entries()].map(([key, node]) => {
    const f = findings.find((x) => keyOf(x) === key)
    if (!f) return null
    return createPortal(
      <InlineReviewCard
        finding={f}
        editable={!readOnly}
        onExplain={() => onExplain?.(f)}
        onSuggestFix={() => onSuggestFix?.(f)}
        onDismiss={() => setOpenKeys((s) => { const n = new Set(s); n.delete(key); return n })}
      />,
      node,
      key
    )
  })

  // ---------------- fallback ----------------
  if (failed) {
    return (
      <div className="editor-wrap">
        <div className="gutter" style={{ maxHeight: 560, overflow: 'hidden' }}>
          {code.split('\n').slice(0, 400).map((_, i) => (
            <div key={i} className={`ln ${findings.some((f) => f.line === i + 1) ? 'flag' : ''}`}>{i + 1}</div>
          ))}
        </div>
        <textarea className="code" style={{ minHeight: 420 }} spellCheck={false} value={code}
                  onChange={(e) => onChange && onChange(e.target.value)} readOnly={readOnly} />
      </div>
    )
  }

  return (
    <div className="monaco-host-wrap" style={{ height }}>
      <MonacoReact
        height={`${height}px`}
        theme={theme === 'light' ? 'cg-light' : 'cg-dark'}
        language={monacoLang}
        value={code}
        beforeMount={beforeMount}
        onMount={handleMount}
        loading={<div className="monaco-loading">loading editor…</div>}
        options={{
          automaticLayout: true,
          minimap: { enabled: lineCount < 50_000 },
          scrollBeyondLastLine: false,
          fontSize: 12.5,
          lineHeight: 20,
          tabSize: 4,
          renderLineHighlight: 'all',
          quickSuggestions: { other: true, comments: false, strings: false },
          wordBasedSuggestions: 'currentDocument',
          occurrencesHighlight: 'off',
          scrollbar: { verticalScrollbarSize: 10, horizontalScrollbarSize: 10 },
          padding: { top: 8 },
          readOnly,
          glyphMargin: true,
        }}
      />
      {portals}
      <FindingsRail
        findings={railFindings}
        totalLines={lineCount}
        onJump={(f) => {
          const editor = editorRef.current
          if (!editor) return
          editor.revealLineInCenter(f.line)
          editor.setPosition({ lineNumber: f.line, column: 1 })
        }}
      />
      {bigFile && (
        <div className="bigfile-note">
          {lineCount.toLocaleString()} lines · virtualized rendering
          {coverage && ` · ✓ 100% analyzed (chunked, ${coverage.chunks} chunk${coverage.chunks === 1 ? '' : 's'})`}
        </div>
      )}
    </div>
  )
}
