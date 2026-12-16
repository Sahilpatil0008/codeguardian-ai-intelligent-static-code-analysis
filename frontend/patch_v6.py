import io

# ---- FixPanel: 4-state outcome UI ----
p = 'src/components/FixPanel.jsx'
src = open(p).read()

src = src.replace(
    "  const verified = result?.decision === 'VERIFIED'",
    """  const status = result?.status || result?.decision
  const applyable = status === 'VERIFIED' || status === 'VERIFIED_WITH_WARNINGS'
  const STATUS_META = {
    VERIFIED: ['\\u2713 VERIFIED FIX', 'ok'],
    VERIFIED_WITH_WARNINGS: ['\\u26a0 VERIFIED WITH WARNINGS \\u2014 apply, then review', 'warn'],
    NEEDS_REVIEW: ['\\uD83D\\uDD0D NEEDS MANUAL REVIEW', 'review'],
    REJECTED: ['\\u2715 FIX REJECTED', 'bad'],
  }""")

src = src.replace(
    """            <div className={`fw-check ${verified ? 'ok' : 'bad'}`}>
              {verified ? '\\u2713 VERIFIED FIX \\u2014 safe to apply' : '\\u2717 FIX REJECTED \\u2014 manual review needed'}
            </div>""",
    """            <div className={`fw-verdict ${STATUS_META[status]?.[1] || 'bad'}`}>
              {STATUS_META[status]?.[0] || status}
            </div>""")

src = src.replace(
    """          {verified && !applied && (
            <button className="btn btn-primary" onClick={() => { setApplied(true); onApply(result.fixed_code) }}>
              \\u2714 Apply Fix &amp; Re-analyze
            </button>
          )}
          {applied && <span className="fw-applied">\\u2713 Applied \\u2014 re-analysis running\\u2026</span>}""",
    """          {applyable && !applied && (
            <button className="btn btn-primary" onClick={() => { setApplied(true); onApply(result.fixed_code) }}>
              \\u2714 Apply Fix &amp; Re-analyze
            </button>
          )}
          {status === 'NEEDS_REVIEW' && !applied && <div className="fw-hint" style={{ marginTop: 6 }}>No automated fix meets the confidence bar \\u2014 write the fix manually using the recommendation above.</div>}
          {applied && <span className="fw-applied">\\u2713 Applied \\u2014 re-analysis running\\u2026</span>}
          {result?.confidence && <div className="fw-hint" style={{ marginTop: 8 }}>confidence: {result.confidence} \\u00b7 {result.verification?.recommendation}</div>}""")

open(p, 'w').write(src)
print('FixPanel 4-state OK')

# ---- RepoExplorer: classification for non-analyzed files ----
p = 'src/components/RepoExplorer.jsx'
src = open(p).read()
old = """  const renderNode = (node, depth = 0) => {
    if (node.file) {
      const meta = repo.files.find((f) => f.file === node.path)
      const bad = meta && meta.counts.total > 0
      return (
        <div key={node.path} className={`tree-file ${bad ? 'bad' : ''} ${selected?.file === node.path ? 'sel' : ''}`}
             style={{ paddingLeft: 12 + depth * 14 }} onClick={() => meta && open(meta)}>
          <span className="tree-ico">\\U0001F4C4</span> {node.name}
          {meta && meta.counts.total > 0 && <span className="tree-badge">{meta.counts.total}</span>}
        </div>
      )
    }"""
new = """  const classify = repo.file_classification || {}
  const openMeta = (node, meta) => {
    setSelected(meta || { file: node.path, findings: [], counts: { total: 0 }, risk_level: 'NONE',
      security_score: '\\u2014', quality: '\\u2014', bug_probability: 0, language: classify[node.path] || '\\u2014' })
    setContent(meta ? null : `(not analyzed \\u2014 ${classify[node.path] || 'unsupported'})`)
  }
  const renderNode = (node, depth = 0) => {
    if (node.file) {
      const meta = repo.files.find((f) => f.file === node.path)
      const cls = classify[node.path]
      const bad = meta && meta.counts.total > 0
      return (
        <div key={node.path} className={`tree-file ${bad ? 'bad' : ''} ${!meta ? 'dim' : ''} ${selected?.file === node.path ? 'sel' : ''}`}
             style={{ paddingLeft: 12 + depth * 14 }} onClick={() => openMeta(node, meta)}>
          <span className="tree-ico">\\U0001F4C4</span> {node.name}
          {meta && meta.counts.total > 0 && <span className="tree-badge">{meta.counts.total}</span>}
          {!meta && cls && cls !== 'analyzable' && <span className="tree-why">{cls}</span>}
        </div>
      )
    }"""
assert old in src, 'RepoExplorer anchor not found'
src = src.replace(old, new)
open(p, 'w').write(src)
print('RepoExplorer classification OK')

# ---- Editor: overlay height sync (scroll-drift fix) ----
p = 'src/components/Editor.jsx'
src = open(p).read()
old = """  const syncScroll = () => {
    const ta = taRef.current
    if (!ta) return
    if (gutterRef.current) gutterRef.current.scrollTop = ta.scrollTop
    if (hlRef.current) hlRef.current.scrollTop = ta.scrollTop
  }"""
new = """  const syncScroll = () => {
    const ta = taRef.current
    if (!ta) return
    if (gutterRef.current) gutterRef.current.scrollTop = ta.scrollTop
    if (hlRef.current) {
      hlRef.current.scrollTop = ta.scrollTop
      hlRef.current.scrollLeft = ta.scrollLeft
    }
  }

  // keep the highlight overlay exactly as tall as the textarea (fixes highlight
  // drift on resize): stripe positions are LINE-based, never index-based
  useEffect(() => {
    const ta = taRef.current
    if (!ta || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(() => {
      if (hlRef.current) hlRef.current.style.height = ta.clientHeight + 'px'
    })
    ro.observe(ta)
    return () => ro.disconnect()
  }, [])"""
assert old in src, 'Editor anchor not found'
src = src.replace(old, new)
open(p, 'w').write(src)
print('Editor resize sync OK')

# ---- Assistant quick prompts ----
p = 'src/components/Assistant.jsx'
src = open(p).read()
src = src.replace("  'Fix this',", "  'Fix the highest priority issue',\n  'What is wrong with this code?',")
open(p, 'w').write(src)
print('Assistant prompts OK')
