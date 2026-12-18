import React, { useEffect, useMemo, useState } from 'react'
import { fetchRepoFile } from '../api.js'
import Editor from './Editor.jsx'
import { Drawer } from './ui/Drawer.jsx'
import { Tooltip } from './ui/Tooltip.jsx'
import { IssueDetailPane } from './issues/IssueDetailPane.jsx'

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

function collectDefaultExpanded(tree) {
  const expanded = new Set()
  const walk = (node, path, depth) => {
    for (const child of node.children || []) {
      if (!child.file) {
        const p = path + child.name + '/'
        const hasFindings = (child.children || []).some((x) => x.file)
        if (depth === 0 || hasRiskyDescendant(child)) expanded.add(p)
        walk(child, p, depth + 1)
      }
    }
  }
  const hasRiskyDescendant = (node) =>
    (node.children || []).some((c) => c.file) // simplified: expand dirs containing files
  walk(tree, '', 0)
  return expanded
}

/** Repository explorer: searchable collapsible tree + rich file viewer. */
export function RepoExplorer({ repo }) {
  const [selected, setSelected] = useState(null)
  const [content, setContent] = useState(null)
  const [copied, setCopied] = useState(false)
  const [query, setQuery] = useState('')
  const [expanded, setExpanded] = useState(() => collectDefaultExpanded(repo.tree || { children: [] }))
  const [detail, setDetail] = useState(null)

  const classify = repo.file_classification || {}

  const VIEWABLE = ['source', 'configuration', 'documentation', 'data']

  const open = async (meta, nodePath) => {
    setSelected(meta)
    setContent(null); setCopied(false)
    const path = meta?.file || nodePath
    if (!path) return
    const cls = classify[path]
    // analyzed files AND viewable-but-not-analyzed files: fetch stored content
    const shouldFetch = meta || VIEWABLE.includes(cls)
    if (shouldFetch && repo.stored_id) {
      try { setContent(await fetchRepoFile(repo.stored_id, path)) }
      catch { setContent(null) }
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

  const renderNode = (node, path, depth) => {
    if (node.file) {
      if (!matches(node.path)) return null
      const meta = repo.files.find((f) => f.file === node.path)
      const cls = classify[node.path]
      const bad = meta && meta.counts.total > 0
      const type = TYPE_OF(cls)
      return (
        <div key={node.path}
             className={`rt-file ${bad ? 'bad' : ''} ${cls !== 'source' ? 'dim' : ''} ${selected?.file === node.path ? 'sel' : ''}`}
             style={{ paddingLeft: 10 + depth * 15 }}
             onClick={() => open(meta || { file: node.path, findings: [], counts: { total: 0 },
                                           risk_level: 'NONE', security_score: '—', quality: '—',
                                           bug_probability: 0, language: cls || '—', classification: cls }, node.path)}>
          <span className="rt-type" style={{ color: TYPE_COLOR[type] }}>{type}</span>
          <span className="rt-name">{node.name}</span>
          {bad && <span className="rt-badge">{meta.counts.total}</span>}
          {cls !== 'source' && <span className="rt-why">{cls}</span>}
        </div>
      )
    }
    const p = path + node.name + '/'
    const kids = (node.children || []).filter((c) => (c.file ? matches(c.path) : true))
    if (query.trim() && !kids.length && !node.children?.some?.((c) => c.file && matches(c.path))) return null
    const isOpen = expanded.has(p) || !!query.trim()
    return (
      <div key={p}>
        <div className={`rt-dir ${isOpen ? 'open' : ''}`} style={{ paddingLeft: 10 + depth * 15 }}
             onClick={() => toggle(p)}>
          <span className="rt-chev">▸</span>
          <span className="rt-name">{node.name}</span>
        </div>
        <div className={`rt-children ${isOpen ? '' : 'closed'}`}>
          <div>{kids.map((c) => renderNode(c, p, depth + 1))}</div>
        </div>
      </div>
    )
  }

  const risky = useMemo(
    () => [...(repo.files || [])].filter((f) => f.counts.total > 0)
      .sort((a, b) => b.counts.total - a.counts.total || (a.security_score ?? 0) - (b.security_score ?? 0)).slice(0, 5),
    [repo])

  return (
    <div className="repo-explorer panel">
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
          <div className="rt-scroll">
            {(repo.tree?.children || []).map((c) => renderNode(c, '', 0))}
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
            const isSource = cls === 'source'
            const isAsset = type === 'ASSET'
            const isLarge = type === 'LARGE'
            const isUnsupported = type === 'OTHER' || type === 'IGNORED'
            return (
            <>
              <div className="rex-vhead">
                <span className="rt-type" style={{ color: TYPE_COLOR[type], fontSize: 10 }}>{type}</span>
                <span className="mono rex-vfile">{selected.file}</span>
                {isSource && selected.language && selected.language !== '—' && (
                  <span className="lang-badge" data-lang={selected.language}>{selected.language}</span>)}
                {selected.counts?.total > 0 ? (
                  <span className={`risk-pill risk-${selected.risk_level}`} style={{ fontSize: 9.5, padding: '2px 9px' }}>
                    {selected.risk_level}
                  </span>
                ) : <span className="rt-why">{cls || 'not analyzed'}</span>}
                <span className="rex-vmeta">
                  sec {selected.security_score ?? 'N/A'} · quality {selected.quality ?? 'N/A'} · P {selected.bug_probability == null ? 'N/A' : `${Math.round(selected.bug_probability * 100)}%`}
                </span>
                <span className="rex-vactions">
                  <button className="act-btn" onClick={copy} disabled={!content}>{copied ? '✓ Copied' : '⧉ Copy'}</button>
                  <button className="act-btn" onClick={download} disabled={!content}>⬇ Download</button>
                  <Tooltip content="Repository-wide Generate Fix / Apply / Reject needs the verified-patch pipeline wired to repo files - planned for the repository engine phase, not yet built.">
                    <button className="act-btn" disabled>⚡ Generate Fix</button>
                  </Tooltip>
                </span>
              </div>

              {content === null && !isAsset && !isLarge && !isUnsupported && (
                <div className="rex-code">
                  {Array.from({ length: 6 }).map((_, i) => <div key={i} className="skel" style={{ height: 14, marginBottom: 8 }} />)}
                </div>
              )}
              {content === null && (isAsset || isLarge || isUnsupported) && selected.security_score === '—' && (
                <div className="rex-note">No stored content for this file type.</div>
              )}
              {content && cls && cls !== 'source' && (
                <div className="rex-note ok">
                  SOURCE AVAILABLE · not analyzed ({cls}) — analysis runs only on supported source languages.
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
                  onExplain={(f) => setDetail({ issue: f, tab: 'why' })}
                />
              )}

              {(selected.findings || []).length > 0 && (
                <div className="rex-findings">
                  {(selected.findings || []).slice(0, 10).map((f) => (
                    <div key={f.rule_id + f.line} className="rex-finding">
                      <span className={`sev-tag sev-${f.severity}`}>{f.severity}</span>
                      <span className="rex-ftitle">{f.title}</span>
                      <span className="rex-fmeta">L{f.line} · {f.cwe || f.rule_id}</span>
                    </div>
                  ))}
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
              {selected.counts?.total === 0 && selected.security_score !== '—' && (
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
