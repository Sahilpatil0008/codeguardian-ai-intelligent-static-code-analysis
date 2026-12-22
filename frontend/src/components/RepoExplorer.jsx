import React, { useEffect, useMemo, useState } from 'react'
import { fetchRepoFile, analyzeCode, normalizeError } from '../api.js'
import Editor from './Editor.jsx'
import FixPanel from './FixPanel.jsx'
import { Drawer } from './ui/Drawer.jsx'
import { SeverityDot } from './ui/SeverityDot.jsx'
import { IssueDetailPane } from './issues/IssueDetailPane.jsx'
import { windowedRange } from '../lib/virtualizeList.js'
import { mergeFileIntoRepo } from '../lib/repoAggregate.js'

/* ------------------------------------------------------------------ */
/* Repository area — rebuilt: collapsible tree, search, classification,*/
/* risky-file ranking, line-numbered viewer with inline findings.      */
/* ------------------------------------------------------------------ */

const STAGES = [
  ['validate', 'Repository URL validated'],
  ['metadata', 'Metadata & default branch'],
  ['download', 'Downloading archive'],
  ['analyze', 'AST + security + ML analysis'],
]

const ERROR_META = {
  INVALID_URL: ['❌', 'Invalid GitHub URL'],
  BLOCKED_HOST: ['🛑', 'Security policy blocked this URL'],
  NOT_FOUND: ['❓', 'Repository not found or inaccessible'],
  AUTH_REQUIRED: ['🔐', 'Authentication required'],
  AUTH_FAILED: ['🔑', 'GitHub rejected the token'],
  RATE_LIMIT: ['⚠️', 'GitHub API rate limit reached'],
  CLONE_TIMEOUT: ['⏱', 'Repository download timed out'],
  TOO_LARGE: ['📦', 'Repository too large'],
  NETWORK: ['🔌', 'Could not reach GitHub'],
  NO_SOURCE: ['📄', 'No supported source files found'],
}

/** Live progress checklist while the SSE scan streams in. */
export function ScanProgress({ stages, onCancel }) {
  const analyze = stages.analyze
  const hasFileProgress = analyze && typeof analyze.progress === 'number' && analyze.total
  return (
    <div className="scan-progress">
      <div className="scan-title">
        Scanning repository
        {onCancel && <button className="act-btn" style={{ marginLeft: 'auto' }} onClick={onCancel}>✕ Cancel</button>}
      </div>
      <div className="scan-steps">
        {STAGES.map(([key, label]) => {
          const st = stages[key]
          const state = st?.status === 'ok' ? 'done' : st?.status === 'running' ? 'active' : 'idle'
          return (
            <div key={key} className={`scan-step ${state}`}>
              <span className="scan-ico">{state === 'done' ? '✓' : state === 'active' ? '●' : '○'}</span>
              <span className="scan-label">{label}</span>
              {st?.message && state === 'done' && <span className="scan-msg">{st.message}</span>}
            </div>
          )
        })}
      </div>
      {hasFileProgress && (
        <div className="scan-msg" style={{ marginTop: 6 }}>
          {analyze.progress}/{analyze.total} files
          {analyze.current ? ` · ${analyze.current}` : ''}
          {analyze.cached ? ' (cached)' : ''}
          {typeof analyze.elapsed === 'number' ? ` · ${analyze.elapsed}s elapsed` : ''}
        </div>
      )}
      <div className="scan-bar"><i /></div>
    </div>
  )
}

/** Structured, friendly error card with retry. */
export function ScanError({ error, onRetry }) {
  const [icon, title] = ERROR_META[error.errorType] || ['⚠️', 'Scan failed']
  return (
    <div className="panel">
      <div className="scan-error">
        <div className="scan-error-icon">{icon}</div>
        <div className="scan-error-title">{title}</div>
        <div className="scan-error-msg">{error.message}</div>
        {error.hint && <div className="scan-error-hint">💡 {error.hint}</div>}
        {error.retryable !== false && onRetry && (
          <button className="btn btn-primary" onClick={onRetry}>↻ Try Again</button>
        )}
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------ */

const TYPE_OF = (label = '') =>
  label === 'source' ? 'CODE'
  : label === 'configuration' ? 'CONFIG'
  : label === 'documentation' ? 'DOC'
  : label === 'data' ? 'DATA'
  : label === 'asset' ? 'ASSET'
  : label.startsWith('large') ? 'LARGE'
  : label.startsWith('ignored') ? 'IGNORED'
  : label.startsWith('unsupported') ? 'OTHER' : 'OTHER'

const TYPE_COLOR = {
  CODE: '#8b93f8', CONFIG: '#e9c96b', DOC: '#7cc5e8', DATA: '#5fd0a5',
  ASSET: '#efa868', LARGE: '#f28b8b', IGNORED: '#66718a', OTHER: '#66718a',
}

/* ------------------------------------------------------------------ */
/* Explicit per-file status (spec Part 13): analysis state and content  */
/* state are tracked separately - "not analyzed" must never read as     */
/* "content unavailable". Mirrors github_scan.py's _status_for() for    */
/* scans stored before this field existed (file_status missing).       */

const STATUS_META = {
  ANALYZED:    ['var(--app-accent)', 'Analyzed'],
  AVAILABLE:   ['var(--app-muted)', 'Available — not yet analyzed'],
  UNSUPPORTED: ['var(--app-muted)', 'Unsupported format'],
  BINARY:      ['var(--app-dim)', 'Binary — no preview'],
  TOO_LARGE:   ['var(--app-high)', 'Too large to analyze'],
  IGNORED:     ['var(--app-dim)', 'Ignored'],
  ERROR:       ['var(--app-critical)', 'Analysis failed'],
}

function fallbackStatus(label = '') {
  if (label === 'source') return 'AVAILABLE'
  if (label === 'configuration' || label === 'documentation' || label === 'data') return 'AVAILABLE'
  if (label === 'asset') return 'BINARY'
  if (label.startsWith('large')) return 'TOO_LARGE'
  if (label.startsWith('ignored')) return 'IGNORED'
  return 'UNSUPPORTED'
}

/** True only for files an analyzer actually targets (Python/JS/C sources) -
 * gates the "Analyze this file" action so it's never offered for a doc,
 * config or truly unsupported file. */
function isAnalyzableSource(path = '') {
  return /\.(py|js|jsx|mjs|cjs|c|h)$/i.test(path)
}

/* ------------------------------------------------------------------ */

// Above this many tree nodes, auto-expanding every directory would flatten
// a huge repo's ENTIRE tree open on first render - hundreds or thousands of
// DOM rows before the user has asked for any of them. Bounded below this,
// the old "expand everything with files" behaviour still applies (nice for
// a typical small repo - the structure is visible immediately).
const AUTO_EXPAND_NODE_LIMIT = 400

function countNodes(node) {
  let n = 0
  for (const child of node.children || []) {
    n += 1
    if (!child.file) n += countNodes(child)
  }
  return n
}

function collectDefaultExpanded(tree) {
  const expanded = new Set()
  const small = countNodes(tree) <= AUTO_EXPAND_NODE_LIMIT
  const walk = (node, path, depth) => {
    for (const child of node.children || []) {
      if (!child.file) {
        const p = path + child.name + '/'
        if (depth === 0 || (small && hasRiskyDescendant(child))) expanded.add(p)
        walk(child, p, depth + 1)
      }
    }
  }
  const hasRiskyDescendant = (node) =>
    (node.children || []).some((c) => c.file) // simplified: expand dirs containing files
  walk(tree, '', 0)
  return expanded
}

/** Flattens the tree into one row per VISIBLE node (respecting `expanded`
 * and the search filter) - the input a virtualized list renders, instead
 * of a fully-materialized recursive JSX tree. A directory with no matching
 * descendant is dropped entirely while filtering, same as before. */
function nodeHasMatch(node, matches) {
  for (const c of node.children || []) {
    if (c.file) { if (matches(c.path)) return true }
    else if (nodeHasMatch(c, matches)) return true
  }
  return false
}

function flattenVisibleRows(tree, expanded, query, matches) {
  const rows = []
  const filtering = !!query.trim()
  const walk = (node, path, depth) => {
    for (const child of node.children || []) {
      if (child.file) {
        if (!matches(child.path)) continue
        rows.push({ type: 'file', node: child, path: child.path, depth })
      } else {
        const p = path + child.name + '/'
        if (filtering && !nodeHasMatch(child, matches)) continue
        rows.push({ type: 'dir', node: child, path: p, depth })
        if (expanded.has(p) || filtering) walk(child, p, depth + 1)
      }
    }
  }
  walk(tree, '', 0)
  return rows
}

/** Repository explorer: searchable collapsible tree + rich file viewer.
 * `jumpToPath` (optional): when it changes to a non-null path, that file is
 * opened programmatically - lets the repo-level Code City (click a file
 * block) drive this component without lifting its whole selection state. */
export function RepoExplorer({ repo, jumpToPath, onRepoUpdate, pendingFiles = {}, onPendingChange }) {
  const [selected, setSelected] = useState(null)
  const [content, setContent] = useState(null)
  const [copied, setCopied] = useState(false)
  const [query, setQuery] = useState('')
  const [expanded, setExpanded] = useState(() => collectDefaultExpanded(repo.tree || { children: [] }))
  const [detail, setDetail] = useState(null)
  const [openFindingId, setOpenFindingId] = useState(null)
  const [jumpLine, setJumpLine] = useState(null)
  const [analyzing, setAnalyzing] = useState(false)
  const [analyzeError, setAnalyzeError] = useState(null)
  const [fileStale, setFileStale] = useState(false)
  // Files analyzed/fixed on-demand this session (never persisted to the
  // stored scan) - path -> { status, counts, security_score, ... } so BOTH
  // the tree badge/dot and the open viewer reflect real, freshly-run
  // analysis without needing a full repository rescan.
  const [liveMeta, setLiveMeta] = useState({})
  const liveStatus = useMemo(
    () => Object.fromEntries(Object.entries(liveMeta).map(([p, m]) => [p, m.status])), [liveMeta])

  const classify = repo.file_classification || {}
  const fileStatus = repo.file_status || {}
  const analyzedPaths = useMemo(() => new Set((repo.files || []).map((f) => f.file)), [repo])

  // Scans stored before `file_status` existed fall back to: ANALYZED if the
  // file is in the real analyzed-files list, else derive from the label -
  // never mistakes a genuinely-analyzed old scan for merely AVAILABLE.
  const statusOf = (path) =>
    liveStatus[path] || fileStatus[path]?.status || (analyzedPaths.has(path) ? 'ANALYZED' : fallbackStatus(classify[path] || ''))
  const contentAvailableFor = (path) =>
    fileStatus[path] ? fileStatus[path].content_available : statusOf(path) !== 'BINARY' && statusOf(path) !== 'TOO_LARGE' && statusOf(path) !== 'IGNORED'

  const open = async (meta, nodePath) => {
    setSelected(meta)
    setContent(null); setCopied(false); setOpenFindingId(null); setAnalyzeError(null); setFileStale(false)
    const path = meta?.file || nodePath
    if (!path) return
    const shouldFetch = contentAvailableFor(path)
    if (shouldFetch && repo.stored_id) {
      try { setContent(await fetchRepoFile(repo.stored_id, path)) }
      catch { setContent(null) }
    }
  }

  const metaForPath = (path) => {
    const found = (repo.files || []).find((f) => f.file === path)
    const base = found || (() => {
      const cls = classify[path]
      return { file: path, findings: [], counts: { total: 0 }, risk_level: 'NONE',
               security_score: '—', quality: '—', bug_probability: 0, language: cls || '—', classification: cls }
    })()
    return liveMeta[path] ? { ...base, ...liveMeta[path] } : base
  }

  useEffect(() => {
    if (!jumpToPath) return
    open(metaForPath(jumpToPath), jumpToPath)
    document.getElementById('repo-explorer-anchor')?.scrollIntoView?.({ behavior: 'smooth', block: 'start' })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jumpToPath])

  /** Real on-demand (re-)analysis: used both for a file the scan skipped
   * (cap, test-exclusion, resume boundary) or that errored, AND as the
   * explicit "Re-analyze this file" control for a file that's already been
   * analyzed - uses the same /api/analyze pipeline as the Analyze page,
   * just never persisted back into the stored scan row. Always clears this
   * file's pending-reanalysis flag on success, regardless of which path
   * (automatic post-fix, or this explicit button) set it. */
  const analyzeThisFile = async () => {
    if (!content || !selected) return
    setAnalyzing(true); setAnalyzeError(null)
    try {
      const report = await analyzeCode(content, selected.file)
      const patch = {
        status: 'ANALYZED',
        language: report.language,
        risk_level: report.summary.risk_level,
        security_score: report.summary.security_score,
        bug_probability: report.summary.bug_probability,
        grade: report.summary.grade,
        quality: report.quality.score,
        counts: report.summary.counts,
        findings: report.findings,
        hotspots: report.hotspots,
        classification: 'source',
      }
      setSelected((prev) => ({ ...prev, ...patch }))
      setLiveMeta((m) => ({ ...m, [selected.file]: patch }))
      onRepoUpdate?.(mergeFileIntoRepo(repo, selected.file, patch))
      onPendingChange?.(selected.file, null)
      setFileStale(false)
    } catch (e) {
      setAnalyzeError(normalizeError(e, 'Could not analyze this file.'))
    } finally {
      setAnalyzing(false)
    }
  }

  /** Apply a verified repo-file patch: updates the viewed source and
   * re-analyzes it for real (never trusts the pre-patch findings list) -
   * applies to this viewer session only, never written back to GitHub.
   * Marks the file STALE (and pending repo-wide) the moment content
   * changes - cleared only once the fresh re-analysis actually succeeds, so
   * findings are never shown next to source they no longer describe.
   * Phase 12 fix: a failed re-analyze here used to be swallowed silently
   * (the patched source was kept, but findings/scores and the "STALE"
   * banner both just... stopped being mentioned, with no error, no retry,
   * and no visible way to force one) - now it surfaces a real error, keeps
   * the file flagged pending, and the explicit Re-analyze button (always
   * visible, highlighted while pending) is the user's way to force it. */
  const applyRepoFix = async (fixedCode) => {
    setContent(fixedCode)
    setOpenFindingId(null)
    setFileStale(true)
    setAnalyzeError(null)
    onPendingChange?.(selected.file, fixedCode)
    try {
      const report = await analyzeCode(fixedCode, selected.file)
      const patch = {
        status: 'ANALYZED',
        risk_level: report.summary.risk_level,
        security_score: report.summary.security_score,
        bug_probability: report.summary.bug_probability,
        grade: report.summary.grade,
        quality: report.quality.score,
        counts: report.summary.counts,
        findings: report.findings,
        hotspots: report.hotspots,
      }
      setSelected((prev) => ({ ...prev, ...patch }))
      setLiveMeta((m) => ({ ...m, [selected.file]: patch }))
      onRepoUpdate?.(mergeFileIntoRepo(repo, selected.file, patch))
      onPendingChange?.(selected.file, null)
      setFileStale(false)
    } catch (e) {
      // Patched content is still shown, but findings/scores below are now
      // stale relative to it - say so plainly and leave this file pending
      // so both the per-file and repo-wide Re-analyze controls light up.
      setAnalyzeError(normalizeError(e, 'Automatic re-analysis failed after applying this fix.'))
    }
  }

  const toggle = (path) =>
    setExpanded((s) => { const n = new Set(s); n.has(path) ? n.delete(path) : n.add(path); return n })

  const copy = () => {
    if (content) { navigator.clipboard?.writeText(content); setCopied(true); setTimeout(() => setCopied(false), 1200) }
  }
  const download = () => {
    if (!content) return
    const blob = new Blob([content], { type: 'text/plain' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = (selected?.file || 'file').split('/').pop()
    a.click()
    URL.revokeObjectURL(a.href)
  }

  const matches = (path) => !query.trim() || path.toLowerCase().includes(query.trim().toLowerCase())

  // Virtualized tree: flatten to one row per VISIBLE node, then render only
  // the rows intersecting the scrolled viewport (+ a small buffer) - a repo
  // with thousands of files never materializes more than a few dozen DOM
  // rows at once, regardless of how many files or how deep the tree is.
  const TREE_ROW_H = 24
  const TREE_VIEWPORT_H = 430   // matches .rt-scroll's max-height in styles.css
  const TREE_BUFFER = 10
  const [treeScrollTop, setTreeScrollTop] = useState(0)

  const flatRows = useMemo(
    () => flattenVisibleRows(repo.tree || { children: [] }, expanded, query, matches),
    [repo.tree, expanded, query]
  )
  const [treeStartIdx, treeEndIdx] = windowedRange(flatRows.length, TREE_ROW_H, TREE_VIEWPORT_H, treeScrollTop, TREE_BUFFER)
  const treeVisibleRows = flatRows.slice(treeStartIdx, treeEndIdx)

  const renderRow = (row) => {
    const { type, node, path, depth } = row
    if (type === 'file') {
      const meta = metaForPath(node.path)
      const cls = classify[node.path]
      const bad = (meta.counts?.total || 0) > 0
      const kind = TYPE_OF(cls)
      const status = statusOf(node.path)
      const [dotColor] = STATUS_META[status] || STATUS_META.UNSUPPORTED
      return (
        <div key={node.path}
             className={`rt-file ${bad ? 'bad' : ''} ${cls !== 'source' ? 'dim' : ''} ${selected?.file === node.path ? 'sel' : ''}`}
             style={{ paddingLeft: 10 + depth * 15, height: TREE_ROW_H }}
             onClick={() => open(meta, node.path)}>
          <span className="rt-status-dot" title={STATUS_META[status]?.[1] || status} style={{ background: dotColor }} />
          <span className="rt-type" style={{ color: TYPE_COLOR[kind] }}>{kind}</span>
          <span className="rt-name">{node.name}</span>
          {bad && <span className="rt-badge">{meta.counts.total}</span>}
          {cls !== 'source' && <span className="rt-why">{cls}</span>}
        </div>
      )
    }
    const isOpen = expanded.has(path) || !!query.trim()
    return (
      <div key={path} className={`rt-dir ${isOpen ? 'open' : ''}`}
           style={{ paddingLeft: 10 + depth * 15, height: TREE_ROW_H }}
           onClick={() => toggle(path)}>
        <span className="rt-chev">▸</span>
        <span className="rt-name">{node.name}</span>
      </div>
    )
  }

  const risky = useMemo(
    () => [...(repo.files || [])].filter((f) => f.counts.total > 0)
      .sort((a, b) => b.counts.total - a.counts.total || (a.security_score ?? 0) - (b.security_score ?? 0)).slice(0, 5),
    [repo])

  return (
    <div className="repo-explorer panel" id="repo-explorer-anchor">
      <div className="rex-head">
        <span className="rex-title">🗂 Repository Explorer</span>
        <span className="rex-sub">{repo.files_discovered} files · every file visible</span>
      </div>
      <div className="rex-body">
        <div className="rex-tree">
          <div className="rex-search">
            <input value={query} onChange={(e) => setQuery(e.target.value)}
                   placeholder="Filter files…" spellCheck={false} />
          </div>
          <div className="rt-scroll" onScroll={(e) => setTreeScrollTop(e.currentTarget.scrollTop)}>
            {flatRows.length === 0 ? (
              <div className="rex-note">No files match.</div>
            ) : (
              <div style={{ height: flatRows.length * TREE_ROW_H, position: 'relative' }}>
                <div style={{ position: 'absolute', top: treeStartIdx * TREE_ROW_H, left: 0, right: 0 }}>
                  {treeVisibleRows.map(renderRow)}
                </div>
              </div>
            )}
          </div>
          {risky.length > 0 && (
            <div className="rt-risky">
              <div className="rt-risky-h">Top risky files</div>
              {risky.map((f) => (
                <button key={f.file} className="rt-risky-row" onClick={() => open(f)}>
                  <span className="mono">{f.file.split('/').pop()}</span>
                  <span className="rt-risky-meta">{f.counts.total} findings · sec {f.security_score ?? 'N/A'}</span>
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="rex-viewer">
          {!selected && (
            <div className="rex-empty">
              <div className="rex-empty-ico">📄</div>
              Select a file to view its complete source,
              findings and scores. Files marked <b>dim</b> are not
              analyzable — the reason is shown next to them.
            </div>
          )}
          {selected && (() => {
            const cls = selected.classification ?? classify[selected.file]
            const type = TYPE_OF(cls)
            const isAsset = type === 'ASSET'
            const isLarge = type === 'LARGE'
            const isUnsupported = type === 'OTHER' || type === 'IGNORED'
            const status = statusOf(selected.file)
            const [statusColor, statusLabel] = STATUS_META[status] || STATUS_META.UNSUPPORTED
            // Phase 12: shown for ANY analyzable file with loaded content -
            // including one that's already ANALYZED - so there is always an
            // explicit, visible way to force a fresh pass, not just the
            // first-time "scan skipped this file" case.
            const canAnalyzeNow = content && (status === 'AVAILABLE' || status === 'ERROR' || status === 'ANALYZED') && isAnalyzableSource(selected.file)
            const isPending = pendingFiles[selected.file] != null
            const analyzeLabel = analyzing ? '⏳ Analyzing…'
              : status === 'ERROR' ? '↻ Retry analysis'
              : status === 'ANALYZED' ? '↻ Re-analyze this file'
              : '▶ Analyze this file'
            return (
            <>
              <div className="rex-vhead">
                <span className="status-badge" style={{ color: statusColor, borderColor: statusColor }}>{status}</span>
                <span className="rt-type" style={{ color: TYPE_COLOR[type], fontSize: 10 }}>{type}</span>
                <span className="mono rex-vfile">{selected.file}</span>
                {status === 'ANALYZED' && selected.language && selected.language !== '—' && (
                  <span className="lang-badge" data-lang={selected.language}>{selected.language}</span>)}
                {status === 'ANALYZED' && selected.counts?.total > 0 ? (
                  <span className={`risk-pill risk-${selected.risk_level}`} style={{ fontSize: 9.5, padding: '2px 9px' }}>
                    {selected.risk_level}
                  </span>
                ) : status === 'ANALYZED' ? (
                  <span className="rex-clean-inline">✓ clean</span>
                ) : null}
                <span className="rex-vmeta">
                  {status === 'ANALYZED'
                    ? <>sec {selected.security_score ?? 'N/A'} · quality {selected.quality ?? 'N/A'} · P {selected.bug_probability == null ? 'N/A' : `${Math.round(selected.bug_probability * 100)}%`}</>
                    : statusLabel}
                </span>
                <span className="rex-vactions">
                  {canAnalyzeNow && (
                    <button
                      className={`act-btn ${isPending || status !== 'ANALYZED' ? 'primary' : ''}`}
                      onClick={analyzeThisFile}
                      disabled={analyzing}
                      title={isPending ? 'This file has an applied fix that still needs re-analysis' : undefined}
                    >
                      {analyzeLabel}{isPending && !analyzing ? ' ●' : ''}
                    </button>
                  )}
                  <button className="act-btn" onClick={copy} disabled={!content}>{copied ? '✓ Copied' : '⧉ Copy'}</button>
                  <button className="act-btn" onClick={download} disabled={!content}>⬇ Download</button>
                </span>
              </div>

              {analyzeError && (
                <div className="err-banner" style={{ margin: '0 0 8px' }}>
                  {analyzeError} {isPending && 'Click “Re-analyze this file” above to try again.'}
                </div>
              )}
              {fileStale && !analyzeError && (
                <div className="stale-note">⚠ STALE — re-analyzing the patched source, findings below are from before the fix…</div>
              )}
              {fileStale && analyzeError && (
                <div className="stale-note">⚠ STALE — re-analysis failed, findings/scores below are still from BEFORE the fix just applied.</div>
              )}

              {content === null && !isAsset && !isLarge && !isUnsupported && (
                <div className="rex-code">
                  {Array.from({ length: 6 }).map((_, i) => <div key={i} className="skel" style={{ height: 14, marginBottom: 8 }} />)}
                </div>
              )}
              {content === null && (isAsset || isLarge || isUnsupported) && (
                <div className="rex-note">No stored content for this file type.</div>
              )}
              {content && status === 'AVAILABLE' && cls !== 'source' && (
                <div className="rex-note ok">
                  SOURCE AVAILABLE · not analyzed ({cls}) — analysis runs only on supported source languages.
                </div>
              )}
              {content && status === 'AVAILABLE' && cls === 'source' && (
                <div className="rex-note ok">
                  SOURCE AVAILABLE · not yet analyzed (skipped by the file cap, resume boundary or test-exclusion filter) — use "Analyze this file" above to run it now.
                </div>
              )}
              {content && status === 'ERROR' && (
                <div className="rex-note" style={{ borderColor: 'var(--app-critical)' }}>
                  <b>Analysis failed for this file</b> — the source is still fully available below. Retry above.
                </div>
              )}
              {content && (
                <Editor
                  code={content}
                  findings={selected.findings || []}
                  filename={selected.file}
                  language={selected.language}
                  readOnly
                  height={420}
                  activeFindingId={openFindingId}
                  jumpToLine={jumpLine}
                  onExplain={(f) => setDetail({ issue: f, tab: 'why' })}
                />
              )}

              {!fileStale && (selected.findings || []).length > 0 && (
                <div className="rex-findings">
                  <div className="rex-findings-note">Fixes generated here apply to this viewer session only — never written back to GitHub.</div>
                  {(selected.findings || []).slice(0, 20).map((f) => {
                    const fid = f.rule_id + f.line
                    const isOpen = openFindingId === fid
                    return (
                      <div key={fid} className={`rex-finding-block ${isOpen ? 'open' : ''}`}>
                        <div className="rex-finding" onClick={() => {
                          setOpenFindingId(isOpen ? null : fid)
                          setJumpLine({ line: f.line, ts: Date.now() })
                        }}>
                          <SeverityDot severity={f.severity} className="mr-1" />
                          <span className={`sev-tag sev-${f.severity}`}>{f.severity}</span>
                          <span className="rex-ftitle">{f.title}</span>
                          <span className="rex-fmeta">L{f.line} · {f.cwe || f.rule_id}</span>
                        </div>
                        {isOpen && (
                          <div className="rex-finding-detail">
                            {/* Phase 13: Explain only needs the finding's OWN explanation/
                                why/fix_summary fields (already present on `f` from the
                                stored scan or a live analyze - never a separate fetch),
                                not the file's source - it must not be hidden just because
                                this file's content wasn't fetched/stored (a file beyond the
                                content-storage cap, or still loading). Generating a fix
                                genuinely needs the source, so FixPanel alone stays
                                content-gated. */}
                            <button className="act-btn" onClick={(e) => { e.stopPropagation(); setDetail({ issue: f, tab: 'why' }) }}>ⓘ Explain</button>
                            {content ? (
                              <FixPanel finding={f} code={content} filename={selected.file} onApply={applyRepoFix} onAttempt={() => {}} onRevert={applyRepoFix} />
                            ) : (
                              <div className="rex-note" style={{ padding: '8px 0 0' }}>
                                Source not loaded for this file - fix generation needs it. Explain still works from the finding's own data.
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    )
                  })}
                </div>
              )}
              {isAsset && (
                <div className="rex-note">
                  <b>Binary asset — source preview unavailable.</b><br />
                  Not applicable for source-code analysis.
                </div>
              )}
              {isLarge && (
                <div className="rex-note"><b>Large file.</b><br />{cls}<br />Analysis skipped due to the configured limit. The file remains visible.</div>
              )}
              {isUnsupported && (
                <div className="rex-note"><b>{type === 'IGNORED' ? 'Ignored (dependency/build) directory.' : 'Unsupported file format.'}</b><br />Visible for completeness; no analyzer exists for this format.</div>
              )}
              {status === 'ANALYZED' && selected.counts?.total === 0 && (
                <div className="rex-clean">✓ No findings in this file</div>
              )}
            </>
            )
          })()}
        </div>
      </div>

      <Drawer open={!!detail} onClose={() => setDetail(null)} title="Finding detail">
        {detail && (
          <IssueDetailPane
            key={`${detail.issue.rule_id}:${detail.issue.line}:${detail.tab}`}
            issue={detail.issue}
            initialTab={detail.tab}
            code={content}
            filename={selected?.file}
            attempts={[]}
            editable={false}
          />
        )}
      </Drawer>
    </div>
  )
}
