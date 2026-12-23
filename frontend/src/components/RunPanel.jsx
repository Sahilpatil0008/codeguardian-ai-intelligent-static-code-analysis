import React, { useMemo, useState } from 'react'
import { ChevronDown, ChevronRight } from 'lucide-react'
import { runCode, normalizeError, detectLang } from '../api.js'

const STATUS_META = {
  success:          ['✓ EXECUTION SUCCESS', 'ok'],
  input_required:   ['⌨ INPUT REQUIRED', 'info'],
  input_error:      ['✕ INPUT ERROR', 'warn'],
  runtime_error:    ['✕ RUNTIME ERROR', 'err'],
  syntax_error:     ['✕ SYNTAX ERROR', 'err'],
  compile_error:    ['✕ COMPILE ERROR', 'err'],
  timeout:          ['⏱ EXECUTION TIMEOUT', 'warn'],
  memory_limit:     ['▦ MEMORY LIMIT', 'warn'],
  output_limit:     ['▤ OUTPUT TRUNCATED', 'warn'],
  sandbox_error:    ['⛔ BLOCKED', 'err'],
  disabled:         ['ⓘ RUN CODE DISABLED', 'info'],
}

const RUNNABLE_LANGUAGES = new Set(['python', 'c', 'cpp'])
const STDIN_HINT_RE = { python: /\binput\s*\(|sys\.stdin/, c: /\bscanf\s*\(|\bgets\s*\(/, cpp: /\bcin\s*>>|\bscanf\s*\(/ }

/** Program Input + structured execution console (v13: Python; Phase 15:
 * compile-then-execute C/C++ too). `collapsible` is used when this panel is
 * embedded directly under the Analyze editor so it does not permanently eat
 * vertical space; `defaultOpen` controls its initial state in that mode. */
export default function RunPanel({ code, filename, onRuntimeError, collapsible = false, defaultOpen = false }) {
  const [output, setOutput] = useState(null)
  const [loading, setLoading] = useState(false)
  const [elapsed, setElapsed] = useState(0)
  const [stdin, setStdin] = useState('')
  const [showInput, setShowInput] = useState(false)
  const [error, setError] = useState(null)
  const [open, setOpen] = useState(!collapsible || defaultOpen)

  const language = detectLang(filename || 'x.py')
  const isRunnable = RUNNABLE_LANGUAGES.has(language)
  // cheap content check (no full regex scan on huge files)
  const needsInput = useMemo(
    () => isRunnable && code.length < 400_000 && STDIN_HINT_RE[language].test(code),
    [code, isRunnable, language])
  const bigFile = useMemo(() => code.split('\n').length > 3000, [code])

  const run = async () => {
    if (!code.trim() || loading) return
    setLoading(true); setOutput(null); setError(null); setElapsed(0)
    const t0 = performance.now()
    const timer = setInterval(() => setElapsed(((performance.now() - t0) / 1000).toFixed(1)), 100)
    try {
      setOutput(await runCode(code, 5, stdin.trim() ? stdin : (needsInput ? '' : null), language))
    } catch (e) {
      setError(normalizeError(e, 'Execution failed.'))
    } finally {
      clearInterval(timer)
      setLoading(false)
    }
  }

  const downloadOutput = () => {
    if (!output?.stdout) return
    const blob = new Blob([output.stdout], { type: 'text/plain' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob); a.download = 'output.txt'; a.click()
    URL.revokeObjectURL(a.href)
  }

  const [label, cls] = STATUS_META[output?.status] || ['', '']
  const err = output?.error || (output?.error_type ? { type: output.error_type, line: output.error_line } : null)

  return (
    <div className="panel" id="sec-run" style={{ marginTop: 16 }}>
      <div className="panel-head">
        {collapsible && (
          <button className="icon-btn" aria-label={open ? 'Collapse Run Code' : 'Expand Run Code'}
                  onClick={() => setOpen(!open)} style={{ marginRight: 2 }}>
            {open ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}
          </button>
        )}
        <span className="ico">▶</span> Run Code
        <span className="spacer" style={{ color: 'var(--dim)', fontSize: 11 }}>
          {isRunnable
            ? (language === 'python'
                ? 'restricted execution · 5 s · 256 MB · no network'
                : 'compiled (gcc/g++) then run · restricted · 5 s · 256 MB · no network')
            : 'Python, C and C++ only'}
        </span>
        {open && (needsInput || showInput) && (
          <button className="act-btn" onClick={() => setShowInput(!showInput)}>
            {showInput ? '− Hide Input' : '⌨ Program Input'}
          </button>
        )}
        <button className="btn btn-primary" style={{ padding: '6px 14px', fontSize: 12 }}
                onClick={() => { setOpen(true); run() }} disabled={loading || !isRunnable || !code.trim()}>
          {loading ? `Running… ${elapsed}s` : '▶ Run Code'}
        </button>
      </div>

      {!open && (
        <div className="run-collapsed-hint" style={{ color: 'var(--dim)', fontSize: 11, padding: '0 2px 10px' }}>
          {output ? `Last run: ${STATUS_META[output.status]?.[0] || output.status}` : 'Collapsed — click ▶ Run Code or expand to configure Program Input.'}
        </div>
      )}

      {open && isRunnable && needsInput && !showInput && (
        <div className="run-input-hint">
          This program reads input. Use <b>⌨ Program Input</b> to provide values before running.
        </div>
      )}
      {open && showInput && (
        <div className="run-input">
          <div className="detail-label" style={{ marginBottom: 5 }}>Program Input (one value per line, sent to stdin)</div>
          <textarea className="stdin-box" value={stdin} onChange={(e) => setStdin(e.target.value)}
                    placeholder={'10\n20'} spellCheck={false} rows={3} />
          <div className="stdin-hint">
            Provide one input value per line, or use the same format expected by your program.
            Example: <code className="inline-code">10</code> and <code className="inline-code">20</code> for two <code className="inline-code">int(input())</code> calls.
            Program Input is kept between runs until you change it.
          </div>
        </div>
      )}
      {open && bigFile && (
        <div className="run-input-hint">
          Large file ({code.split('\n').length.toLocaleString()} lines) — analysis runs incrementally in chunks; every line is analyzed (chunked-complete).
        </div>
      )}

      {open && loading && (
        <div className="run-console">
          <div className="run-meta" style={{ marginBottom: 6 }}>Executing under restricted execution… <b>{elapsed}s</b></div>
          <div className="q-track"><i style={{ width: `${Math.min(100, elapsed * 20)}%`, background: 'var(--cyan)' }} /></div>
        </div>
      )}

      {open && error && !loading && (
        <div className="run-console">
          <div className={`run-status err`}>✕ Execution failed</div>
          <div className="detail-text" style={{ marginTop: 6 }}>{error}</div>
        </div>
      )}

      {open && output && !loading && (
        <div className="run-console run-console-resizable">
          <div className={`run-status ${cls}`}>{label}</div>

          {output.status === 'input_required' && (
            <div className="run-inputreq">
              <div className="detail-text">
                This program requires input before it can run.<br />
                Please enter the required values in <b>Program Input</b> and click <b>Run Code</b> again.
              </div>
              <button className="act-btn primary" style={{ marginTop: 10 }} onClick={() => setShowInput(true)}>
                ⌨ Open Program Input
              </button>
            </div>
          )}
          {output.status === 'disabled' && (
            <div className="run-inputreq">
              <div className="detail-text">{output.detail}</div>
            </div>
          )}
          {output.status === 'input_error' && (
            <div className="run-inputreq warn">
              <div className="detail-text">
                The value provided in Program Input doesn't fit what the program expects.<br />
                <b>{output.error_type}</b>{output.error_line ? ` (line ${output.error_line})` : ''}: {(output.error_message || '').split(':')[1]?.trim() || output.error_message}
              </div>
              <div className="detail-text" style={{ marginTop: 6, color: 'var(--dim)' }}>
                Check Program Input matches the expected format (e.g. numbers for <code className="inline-code">int(input())</code>).
              </div>
            </div>
          )}
          {output.reasons?.map((r, i) => <div key={i} className="detail-text" style={{ marginTop: 6 }}>{r}</div>)}

          {output.status === 'compile_error' && (
            <div className="detail-label" style={{ marginTop: 4, color: 'var(--critical)' }}>
              🛠 {output.stage === 'compile' ? 'gcc/g++' : 'compiler'} rejected this code before it ever ran:
            </div>
          )}
          {output.stdout && <pre className="run-out">{output.stdout}</pre>}
          {(output.status === 'input_required' || output.status === 'input_error') && output.stderr && (
            <details className="tech-details">
              <summary>Technical details (traceback)</summary>
              <pre className="run-err" style={{ marginTop: 8 }}>{output.stderr}</pre>
            </details>
          )}
          {output.stderr && !['input_required', 'input_error', 'success'].includes(output.status) && (
            <pre className="run-err">{output.stderr}</pre>
          )}

          {err && output.status === 'runtime_error' && (
            <div className="run-error-card">
              <div className="detail-label" style={{ marginTop: 4, color: 'var(--critical)' }}>
                💥 {err.type}{err.message ? `: ${err.message}` : ''}{err.line ? ` (line ${err.line})` : ''}
              </div>
              <div className="detail-text">
                {err.type === 'NameError' && err.undefined_name
                  ? `The name '${err.undefined_name}' is used but never defined — check the spelling or define it first.`
                  : err.type === 'ZeroDivisionError'
                    ? 'The program divided by zero — guard the divisor before dividing.'
                    : 'The program reached an invalid operation at this point. Fix the reported line and re-run.'}
              </div>
              {onRuntimeError && err.line && (
                <button className="sample-btn" style={{ marginTop: 8 }} onClick={() => onRuntimeError({
                  rule_id: 'RUNTIME', type: 'runtime', title: `Runtime error: ${err.type}`,
                  severity: 'high', line: err.line, end_line: err.line,
                  snippet: (code.split('\n')[err.line - 1] || '').trim(), cwe: '', confidence: 1,
                  priority: 100, references: [],
                  explanation: `${err.type}${err.message ? ': ' + err.message : ''} — surfaced by restricted execution at line ${err.line}.`,
                  fix_summary: 'Fix the reported line; use ⚡ Generate Fix on related static findings where available.',
                  fix_code: '', where: `${filename}:${err.line}`,
                })}>⚠ Add to Findings</button>
              )}
            </div>
          )}

          {output.output_truncated && (
            <div className="detail-text" style={{ color: 'var(--medium)' }}>
              ▤ Output truncated — showing the first 128 KB.
              <button className="act-btn" style={{ marginLeft: 10 }} onClick={downloadOutput}>⬇ Download output</button>
            </div>
          )}

          {output.status !== 'disabled' && (
            <div className="run-meta">
              Exit code <b>{output.exit_code ?? '—'}</b> · Time <b>{output.execution_time ?? output.duration_s}s</b>
              {output.memory_mb ? <> · Memory <b>{output.memory_mb} MB</b></> : null}
              {output.status === 'success' && ' · completed successfully'}
            </div>
          )}
        </div>
      )}

      {open && !output && !loading && !error && (
        <div className="run-console fn-line">
          {language === 'python'
            ? <>Run Python under restricted execution (process-level limits — timeout, memory cap, no network —
                not a hardened sandbox): stdin via <b>Program Input</b>, stdout/stderr/exit code/timing/memory captured,
                timeouts and memory limits reported exactly. Try <code className="inline-code">print("Hello CodeGuardian")</code> or a division by zero.</>
            : <>Compiled with {language === 'c' ? 'gcc' : 'g++'} into an isolated temp binary, then run under the
                same restricted execution (timeout, memory cap, no network) as Python — compiler errors are shown
                separately from runtime errors. stdin via <b>Program Input</b> if the program reads it.</>}
        </div>
      )}
    </div>
  )
}
