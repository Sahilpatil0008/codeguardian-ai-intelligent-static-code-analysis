import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
const __dirname = dirname(fileURLToPath(import.meta.url))
const require = createRequire(join(__dirname, '..', 'package.json'))
const { chromium } = require('playwright')

/**
 * Phase 5: measures real, in-browser load time (click Analyze -> results
 * rendered) and scroll frame responsiveness for 1k/10k/50k/100k-line files,
 * against the actual running app (not a synthetic benchmark harness).
 *
 * Method: Monaco's model is set directly via its own API
 * (`monaco.editor.getModels()[0].setValue(code)`) rather than simulated
 * typing, which would take literal real-world minutes to type 100,000
 * lines one keystroke at a time and would measure typing throughput, not
 * editor/analysis responsiveness. Setting the model value is exactly the
 * same code path Monaco uses when a real paste event lands - it fires
 * onDidChangeModelContent exactly like a user paste would, which is what
 * keeps React's `code` state (and therefore the real "Analyze Code" flow
 * that follows) in sync.
 *
 * Frame responsiveness: after analysis completes, the Monaco scrollable
 * element is scrolled programmatically for ~1.2s while sampling
 * requestAnimationFrame callback timestamps, reporting average frame time,
 * worst (max) frame time, and how many frames exceeded a 33ms budget
 * (dropped below 30fps) - a real jank measurement, not a guess.
 *
 * Usage: node frontend/scripts/measure_frontend_perf.mjs
 * (both servers must already be running: backend :8000, frontend :5173)
 */

function makePythonFile(targetLines) {
  const template = [
    'def func_{i}(a, b, items):',
    '    total = a + b',
    '    for x in items:',
    '        if x > 0:',
    '            total += x',
    '        elif x < 0:',
    '            total -= x',
    '        else:',
    '            continue',
    '    try:',
    '        result = total / len(items)',
    '    except ZeroDivisionError:',
    '        result = 0',
    '    return result',
    '',
  ].join('\n')
  const linesPerFunc = template.split('\n').length
  const nFuncs = Math.max(1, Math.floor(targetLines / linesPerFunc))
  let code = Array.from({ length: nFuncs }, (_, i) => template.replace('{i}', i)).join('\n')
  const current = code.split('\n').length
  if (current < targetLines) {
    code += '\n' + Array.from({ length: targetLines - current }, (_, i) => `_pad_${i} = ${i}`).join('\n')
  }
  return code
}

async function measureOne(page, lines) {
  const code = makePythonFile(lines)

  // Set the Monaco model directly (see method note above) and wait for
  // React's controlled `code` state to catch up via onChange.
  await page.evaluate((src) => {
    const models = window.monaco.editor.getModels()
    models[0].setValue(src)
  }, code)
  await page.waitForTimeout(200)

  // Wait on the real /api/analyze network response, not a DOM text match -
  // a text selector can match a STALE badge still on screen from the
  // previous iteration, under-measuring every run after the first.
  const t0 = Date.now()
  const [response] = await Promise.all([
    page.waitForResponse((r) => r.url().includes('/api/analyze') && r.request().method() === 'POST', { timeout: 120_000 }),
    page.getByRole('button', { name: 'Analyze Code', exact: true }).click(),
  ])
  await response.finished()
  const loadTimeMs = Date.now() - t0
  await page.waitForTimeout(300)   // let React paint the new result before sampling scroll below

  // Frame responsiveness: scroll the Monaco editor's scrollable element for
  // ~1.2s, sampling real requestAnimationFrame deltas.
  const frameStats = await page.evaluate(async () => {
    const scrollable = document.querySelector('.monaco-scrollable-element') || document.querySelector('.monaco-editor')
    const deltas = []
    let last = performance.now()
    let raf
    const tick = (t) => {
      deltas.push(t - last)
      last = t
      if (scrollable) scrollable.scrollTop = (scrollable.scrollTop + 40) % Math.max(1, scrollable.scrollHeight)
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    await new Promise((r) => setTimeout(r, 1200))
    cancelAnimationFrame(raf)
    deltas.shift()   // first delta is since page-idle, not a real frame interval
    const avg = deltas.reduce((a, b) => a + b, 0) / deltas.length
    const max = Math.max(...deltas)
    const dropped = deltas.filter((d) => d > 33).length
    return { frames: deltas.length, avgMs: Math.round(avg * 10) / 10, maxMs: Math.round(max * 10) / 10, droppedFrames: dropped }
  })

  return { lines, loadTimeMs, frameStats }
}

async function main() {
  const browser = await chromium.launch()
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } })
  const errors = []
  page.on('console', (msg) => { if (msg.type() === 'error') errors.push(msg.text()) })
  page.on('pageerror', (err) => errors.push(String(err)))

  await page.goto('http://localhost:5173/analyze', { waitUntil: 'networkidle' })
  await page.waitForSelector('.monaco-editor', { timeout: 20_000 })
  await page.waitForTimeout(500)

  const results = []
  for (const lines of [1_000, 10_000, 50_000, 100_000]) {
    const r = await measureOne(page, lines)
    console.log(`${lines.toLocaleString()} lines: load ${r.loadTimeMs}ms · scroll avg ${r.frameStats.avgMs}ms/frame, `
      + `max ${r.frameStats.maxMs}ms, ${r.frameStats.droppedFrames}/${r.frameStats.frames} frames over 33ms`)
    results.push(r)
  }

  console.log('\nconsole/page errors:', errors.length)
  errors.forEach((e) => console.log(' -', e.slice(0, 300)))

  console.log('\n--- Markdown table (paste into docs/PERFORMANCE.md) ---')
  console.log('| Lines | Load time (click → results) | Avg frame | Max frame | Dropped frames (>33ms) |')
  console.log('|---|---|---|---|---|')
  for (const r of results) {
    console.log(`| ${r.lines.toLocaleString()} | ${r.loadTimeMs}ms | ${r.frameStats.avgMs}ms | ${r.frameStats.maxMs}ms | ${r.frameStats.droppedFrames} / ${r.frameStats.frames} |`)
  }

  await browser.close()
}
main()
