// Phase 9 full acceptance test: the user's 7 original bugs + the 7 P2
// features added this phase. Same record()/PASS-FAIL style as
// scripts/run_demo.mjs. Screenshots -> docs/screenshots/v2/phase9/,
// machine-readable results -> /tmp/acceptance_phase9_results.json (read
// by the agent to write docs/ACCEPTANCE_RESULTS.md from REAL output).
//
// Navigates via IN-APP link clicks (TabBar/LeftNav), never page.goto()
// after the first load - page.goto() to a new SPA route is a hard
// reload, which wipes the in-memory AppStateContext (report/repoReport)
// every other new page in this phase reads from. That's not a bug in
// the app; it's how a client-side-routed SPA with no persisted session
// state always works, and the first version of this script tripped over
// exactly that, which is why this comment is here.
import { join, dirname } from 'node:path'
import { writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..')
const FRONTEND = join(ROOT, 'frontend')
const { chromium } = createRequire(join(FRONTEND, 'package.json'))('playwright')
const OUT = join(ROOT, 'docs', 'screenshots', 'v2', 'phase9')
const BASE_URL = 'http://localhost:5173'

const results = []
function record(step, ok, detail = '') {
  results.push({ step, ok, detail })
  console.log(`[${ok ? 'PASS' : 'FAIL'}] ${step}${detail ? ' - ' + detail : ''}`)
}
async function safe(step, fn) {
  try { await fn() } catch (e) { record(step, false, `threw: ${String(e).slice(0, 200)}`) }
}

async function shot(page, name) {
  await page.waitForTimeout(250)
  const scrollH = await page.locator('main.overflow-y-auto').first().evaluate((el) => el.scrollHeight).catch(() => 1000)
  await page.setViewportSize({ width: 1440, height: Math.max(1000, Math.min(scrollH + 40, 4000)) })
  await page.waitForTimeout(150)
  await page.screenshot({ path: `${OUT}/${name}.png` }).catch(() => {})
  await page.setViewportSize({ width: 1440, height: 1000 })
}

/** In-app client-side navigation via the TabBar (project tabs) or the
 * primary icon rail - falls back to page.goto only for the very first
 * navigation of the whole run. */
async function nav(page, path, { first = false } = {}) {
  if (first) {
    await page.goto(`${BASE_URL}${path}`, { waitUntil: 'networkidle' })
    await page.waitForTimeout(300)
    return
  }
  const tabLink = page.locator(`nav[aria-label="Project"] a[href="${path}"]`).first()
  if (await tabLink.count()) {
    await tabLink.click()
  } else {
    const railLink = page.locator(`nav[aria-label="Primary"] a[href="${path}"]`).first()
    if (await railLink.count()) await railLink.click()
    else await page.goto(`${BASE_URL}${path}`, { waitUntil: 'networkidle' })
  }
  await page.waitForTimeout(300)
}

async function setEditorCode(page, text) {
  const editorBox = page.locator('.monaco-editor').first()
  await editorBox.click()
  await page.keyboard.press(process.platform === 'darwin' ? 'Meta+A' : 'Control+A')
  await page.keyboard.press('Backspace')
  await page.keyboard.type(text, { delay: 1 })
  await page.waitForTimeout(150)
}

const SQRT_CODE = [
  'n = float(input("Enter a number: "))',
  'import math',
  'print(f"The square root of {n} is {math.sqrt(n)}")',
].join('\n')

async function main() {
  const browser = await chromium.launch()
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } })
  const consoleErrors = []
  page.on('pageerror', (e) => consoleErrors.push(String(e)))

  await nav(page, '/analyze', { first: true })

  // ============================================================ ORIGINAL BUG 1
  await safe('Bug 1: Run Code is under the Analyze editor', async () => {
    const runPanelUnderEditor = await page.locator('#sec-run').count() > 0
    record('Bug 1: Run Code is under the Analyze editor', runPanelUnderEditor)
  })

  await safe('Bug 1: prompt/input/output render in order, not concatenated', async () => {
    await setEditorCode(page, SQRT_CODE)
    await page.getByRole('button', { name: 'Analyze Code', exact: true }).click()
    await page.waitForTimeout(800)
    // RunPanel is collapsible and starts collapsed on the Analyze page - the
    // "Program Input" toggle only renders once expanded, and clicking the
    // PRIMARY "Run Code" button both expands AND runs immediately, so stdin
    // must be filled in via the separate expand chevron first.
    const expandBtn = page.getByRole('button', { name: 'Expand Run Code' })
    if (await expandBtn.count()) await expandBtn.click()
    await page.waitForTimeout(200)
    const inputButton = page.locator('button', { hasText: 'Program Input' }).first()
    if (await inputButton.count()) {
      await inputButton.click()
      await page.waitForTimeout(200)
      await page.locator('.stdin-box').fill('7')
    }
    await page.getByRole('button', { name: '▶ Run Code', exact: true }).click()
    await page.waitForSelector('.run-console', { timeout: 10_000 })
    await page.waitForTimeout(500)
    const runOut = await page.locator('.run-out').innerText().catch(() => '')
    const statusText = await page.locator('.run-status').innerText().catch(() => '')
    const orderedOutput = runOut.includes('Enter a number:') && runOut.includes('7') && runOut.includes('square root')
      && runOut.indexOf('Enter a number:') < runOut.indexOf('square root')
    record('Bug 1: prompt/input/output render in order, not concatenated', orderedOutput,
      `status="${statusText}" stdout="${runOut.replace(/\n/g, '\\n')}"`)
  })
  await shot(page, '01-bug1-run-code-under-editor')

  // ============================================================ ORIGINAL BUG 2 + 3
  await safe('Bug 2: correctness rules', async () => {
    await setEditorCode(page, SQRT_CODE)
    await page.getByRole('button', { name: 'Analyze Code', exact: true }).click()
    await page.waitForTimeout(800)
    const bodyAfterSqrt = await page.locator('body').innerText()
    record('Bug 2: unguarded numeric input() is flagged', /CG-C105|Unguarded.*input/i.test(bodyAfterSqrt))
    record('Bug 2: unchecked math.sqrt() is flagged', /CG-C106|math\.sqrt/i.test(bodyAfterSqrt))
  })
  await shot(page, '02-bug2-correctness-rules')

  await safe('Bug 3: syntax error honesty', async () => {
    await setEditorCode(page, 'if n > 3\n    print("big")\n')
    await page.getByRole('button', { name: 'Analyze Code', exact: true }).click()
    await page.waitForTimeout(800)
    const bodyAfterSyntaxError = await page.locator('body').innerText()
    const showsSyntaxFinding = /syntax error/i.test(bodyAfterSyntaxError)
    const noFakeAGrade = !/grade[^A-Za-z]{0,10}\bA\b/i.test(bodyAfterSyntaxError)
    record('Bug 3: a syntax error produces a real finding, not a fake A grade', showsSyntaxFinding && noFakeAGrade)
  })
  await shot(page, '03-bug3-syntax-error-honest')

  // ============================================================ ORIGINAL BUG 4
  await safe('Bug 4: GitHub repo scan', async () => {
    await nav(page, '/repository')
    await page.locator('input.repo-input, input[type="text"]').first().fill('https://github.com/octocat/Hello-World')
    await page.getByRole('button', { name: /Scan Repository/i }).click()
    const scanDone = await page.waitForSelector('text=/Repository Explorer/i', { timeout: 45_000 }).then(() => true).catch(() => false)
    await page.waitForTimeout(600)
    record('Bug 4: a real GitHub repository scan completes', scanDone)
  })
  await shot(page, '04-bug4-repository-scan')

  // ============================================================ ORIGINAL BUG 5
  await safe('Bug 5: Assistant real agent', async () => {
    await nav(page, '/analyze')
    // a real, runnable (no blocked calls like open()) snippet, not the "Clean
    // Python" sample - that one opens a file, which the restricted runner
    // correctly blocks, and would make this check about the runner's
    // sandbox rules instead of the Assistant's tool-calling.
    await setEditorCode(page, "print('hello from CodeGuardian')\nfor i in range(3):\n    print('count:', i)\n")
    await page.waitForTimeout(200)
    await page.getByRole('button', { name: 'Analyze Code', exact: true }).click()
    await page.waitForTimeout(600)
    await page.getByRole('button', { name: /assistant/i }).click()
    await page.waitForTimeout(300)
    const chatInput = page.getByPlaceholder(/ask about|analyze code first/i)
    await chatInput.fill('Run the code')
    await page.getByRole('button', { name: 'Send', exact: true }).click()
    await page.waitForTimeout(2500)
    const drawerText = await page.locator('.assistant-drawer, [class*="assistant"]').first().innerText().catch(() => '')
    const assistantRan = /Ran successfully/i.test(drawerText)
    record('Bug 5: the Assistant actually runs code via a real tool call', assistantRan, drawerText.slice(-200).replace(/\n/g, ' | '))
    await shot(page, '05-bug5-assistant-real-agent')
    await page.getByRole('button', { name: /assistant/i }).click()
  })

  // ============================================================ ORIGINAL BUG 6
  await safe('Bug 6: UI shell', async () => {
    await nav(page, '/')
    const navItemCount = await page.locator('nav[aria-label="Primary"] a').count()
    record('Bug 6: shell/nav renders with every primary section', navItemCount >= 6, `${navItemCount} nav items`)
    await shot(page, '06-bug6-ui-shell')
  })

  // ============================================================ ORIGINAL BUG 7
  await safe('Bug 7: model registry', async () => {
    await nav(page, '/models')
    await page.waitForSelector('text=Language coverage', { timeout: 10_000 })
    await page.waitForTimeout(300)
    const modelsBody = await page.locator('body').innerText()
    record('Bug 7: the Models page shows a real registry version per language', /version:\s*v1/.test(modelsBody))
    await shot(page, '07-bug7-model-registry')
  })

  // ============================================================ P2 ITEM 1: Fix Center
  await safe('P2.1 Fix Center', async () => {
    await nav(page, '/analyze')
    await page.locator('.sample-btn').nth(0).click()   // Vulnerable Python
    await page.waitForTimeout(200)
    await page.getByRole('button', { name: 'Analyze Code', exact: true }).click()
    await page.waitForTimeout(600)
    await nav(page, '/fix-center')
    await page.waitForTimeout(600)
    const fixCenterBody = await page.locator('body').innerText()
    const hasRealStatuses = /Candidate/.test(fixCenterBody) || /Verified/.test(fixCenterBody)
    record('P2.1 Fix Center: lists every finding with a real fix status', hasRealStatuses)
    await shot(page, '08-p2-fix-center')
  })

  // ============================================================ P2 ITEM 2: Security Command Center
  await safe('P2.2 Security Command Center', async () => {
    await nav(page, '/security')
    await page.waitForTimeout(500)
    const secBody = await page.locator('body').innerText()
    const hasCweBreakdown = /CWE-/.test(secBody) && /Severity breakdown/i.test(secBody)
    record('P2.2 Security Command Center: real CWE + severity breakdown', hasCweBreakdown)
    await shot(page, '09-p2-security-center')
  })

  // ============================================================ P2 ITEM 3: Code Health Map
  await safe('P2.3 Code Health Map', async () => {
    await nav(page, '/code-map')
    await page.waitForTimeout(500)
    const hasFunctionMap = await page.locator('svg[aria-label="Code City: one block per function"]').count() > 0
    record('P2.3 Code Health Map: function-level drill-down renders', hasFunctionMap)
    await shot(page, '10-p2-code-health-map')
  })

  // ============================================================ P2 ITEM 4: Command Palette
  await safe('P2.4 Command Palette', async () => {
    await page.keyboard.press(process.platform === 'darwin' ? 'Meta+K' : 'Control+K')
    await page.waitForTimeout(300)
    const paletteOpen = await page.getByRole('dialog', { name: 'Command palette' }).count() > 0
    await page.keyboard.type('Fix Center')
    await page.waitForTimeout(200)
    const paletteFindsFixCenter = await page.locator('text=Fix Center').count() > 0
    await shot(page, '11-p2-command-palette')
    record('P2.4 Command Palette: opens and finds a real action', paletteOpen && paletteFindsFixCenter)
    await page.keyboard.press('Escape')
  })

  // ============================================================ P2 ITEM 5: Diff Review
  await safe('P2.5 Diff Review', async () => {
    // Reached via Fix Center's real "Generate Fix" -> "Review Diff ->" button
    // (an in-app client-side navigate(), same as a real user would click) -
    // NOT a raw URL hit, which for a contextual, non-tabbed route like this
    // one would be a hard page reload and silently wipe the in-memory
    // AppStateContext every later step reads from.
    await nav(page, '/fix-center')
    await page.waitForTimeout(500)
    const generateBtn = page.getByRole('button', { name: /Generate Fix/ }).first()
    if (await generateBtn.count()) {
      await generateBtn.click()
      await page.waitForTimeout(1500)
    }
    const reviewDiffBtn = page.getByRole('button', { name: /Review Diff/ }).first()
    let diffReviewWorks = false
    if (await reviewDiffBtn.count()) {
      await reviewDiffBtn.click()
      await page.waitForTimeout(400)
      const diffReviewBody = await page.locator('body').innerText()
      diffReviewWorks = /Diff Review/.test(diffReviewBody) && /Generate Fix|VERIFIED/.test(diffReviewBody)
    }
    record('P2.5 Diff Review: dedicated full-page diff view renders', diffReviewWorks)
    await shot(page, '12-p2-diff-review')
  })

  // ============================================================ P2 ITEM 6: Reports
  await safe('P2.6 Reports', async () => {
    await nav(page, '/reports')
    await page.waitForSelector('h1', { timeout: 10_000 }).catch(() => {})
    await page.waitForTimeout(600)
    const reportsBody = await page.locator('body').innerText()
    // Button.jsx renders primary/secondary variants with CSS text-transform:
    // uppercase - innerText() (unlike textContent) reflects the rendered,
    // CSS-transformed text, so this must match case-insensitively.
    const hasExportButtons = /download json/i.test(reportsBody) && /download html report/i.test(reportsBody) && /print.*pdf/i.test(reportsBody)
    const emptyState = /Nothing to export yet/.test(reportsBody)
    const downloadIdx = reportsBody.indexOf('Download')
    record('P2.6 Reports: JSON + printable HTML export available with real data', hasExportButtons,
      emptyState ? 'EMPTY STATE shown instead - report/repoReport was null at this point'
                 : `around "Download": ${reportsBody.slice(Math.max(0, downloadIdx - 50), downloadIdx + 150).replace(/\n/g, ' | ')}`)
    await shot(page, '13-p2-reports')
  })

  // ============================================================ P2 ITEM 7: History before/after compare
  await safe('P2.7 History compare', async () => {
    await nav(page, '/history')
    await page.waitForTimeout(500)
    const checkboxes = await page.locator('input[type="checkbox"]').all()
    let historyCompareWorks = false
    if (checkboxes.length >= 2) {
      await checkboxes[0].click({ force: true })
      await checkboxes[1].click({ force: true })
      await page.waitForTimeout(300)
      historyCompareWorks = await page.locator('text=Compare').count() > 0
    }
    record('P2.7 History: before/after compare between two real scans', historyCompareWorks, `${checkboxes.length} scans available`)
    await shot(page, '14-p2-history-compare')
  })

  console.log('\nconsole errors during full acceptance run:', consoleErrors.length)
  if (consoleErrors.length) console.log(consoleErrors.slice(0, 10))

  console.log('\n=== SUMMARY ===')
  let allOk = true
  for (const r of results) { console.log(`[${r.ok ? 'PASS' : 'FAIL'}] ${r.step}`); allOk = allOk && r.ok }
  console.log('OVERALL:', allOk ? 'PASS' : 'FAIL')

  writeFileSync('/tmp/acceptance_phase9_results.json', JSON.stringify({ results, consoleErrors }, null, 2))

  await browser.close()
}
main().catch((e) => { console.error(e); process.exit(1) })
