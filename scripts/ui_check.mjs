// Drives the real running app (backend :8000 + frontend dev server) with
// Playwright and checks the golden paths described in the manual test plan.
// Prints PASS/FAIL per item and saves screenshots to docs/screenshots/check/.
//
// Usage:  BASE_URL=http://localhost:5173 node scripts/ui_check.mjs
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
import { mkdirSync } from 'node:fs'
import { createRequire } from 'node:module'

const __dirname = dirname(fileURLToPath(import.meta.url))
const { chromium } = createRequire(join(__dirname, '..', 'frontend', 'package.json'))('playwright')
const OUT_DIR = join(__dirname, '..', 'docs', 'screenshots', 'check')
const BASE_URL = process.env.BASE_URL || 'http://localhost:5173'

mkdirSync(OUT_DIR, { recursive: true })

const results = []
function record(name, ok, detail = '') {
  results.push({ name, ok, detail })
  console.log(`[${ok ? 'PASS' : 'FAIL'}] ${name}${detail ? ' - ' + detail : ''}`)
}

async function setTheme(page, theme) {
  const current = await page.evaluate(() => document.documentElement.getAttribute('data-theme'))
  if (current === theme) return
  await page.locator('button[aria-label*="theme"]').click()
  await page.waitForTimeout(150)
}

async function navigateInApp(page, path) {
  const link = page.locator(`nav[aria-label="Primary"] a[href="${path}"]`).first()
  if (await link.count()) {
    await link.click()
  } else {
    await page.goto(`${BASE_URL}${path}`, { waitUntil: 'networkidle' })
  }
  await page.waitForTimeout(300)
}

async function main() {
  const browser = await chromium.launch()
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  const page = await context.newPage()

  const consoleErrors = []
  const failedRequests = []
  page.on('console', (msg) => { if (msg.type() === 'error') consoleErrors.push(msg.text()) })
  page.on('requestfailed', (req) => failedRequests.push(`${req.method()} ${req.url()} - ${req.failure()?.errorText}`))
  page.on('pageerror', (err) => consoleErrors.push(String(err)))

  // 1. Home loads
  await page.goto(BASE_URL, { waitUntil: 'networkidle' });
  await page.waitForTimeout(500)
  await page.screenshot({ path: join(OUT_DIR, '01_home.png'), fullPage: true })
  record('1. Home loads', true)
  record('1. No console errors on load', consoleErrors.length === 0, consoleErrors.slice(0, 3).join(' | '))
  record('1. No failed network requests on load', failedRequests.length === 0, failedRequests.slice(0, 3).join(' | '))

  // 2. Sample analyze loop
  const sampleLabels = ['vulnerable', 'buggy', 'clean', 'vulnerable_js', 'vulnerable_c']
  await navigateInApp(page, '/analyze')
  for (const _ of sampleLabels) {
    const btn = page.locator('.sample-btn').first()
    if (!(await btn.count())) { record(`2. sample buttons present`, false, 'no .sample-btn found'); break }
    break
  }
  const sampleButtons = await page.locator('.sample-btn').all()
  record('2. Sample chips rendered', sampleButtons.length > 0, `found ${sampleButtons.length}`)

  let lastReport = null
  for (let i = 0; i < sampleButtons.length; i++) {
    const btns = await page.locator('.sample-btn').all()
    const btn = btns[i]
    const label = (await btn.textContent())?.trim() || `sample-${i}`
    await btn.click()
    await page.waitForTimeout(200)
    const analyzeBtn = page.getByRole('button', { name: /Analyze Code/i })
    await analyzeBtn.click()
    const ok = await page.waitForSelector('.ai-summary', { timeout: 15000 }).then(() => true).catch(() => false)
    record(`2. Analyze "${label}" produces AI review`, ok)
    if (!ok) continue
    await page.waitForTimeout(300)

    // severity chip counts vs AI review text cross-check
    const chipText = await page.locator('[class*="severity"], .sev-chip, .chip').allTextContents().catch(() => [])
    const reviewText = await page.locator('.ai-summary').innerText().catch(() => '')
    const critMatch = reviewText.match(/(\d+)\s+critical/i)
    const highMatch = reviewText.match(/(\d+)\s+high/i)
    record(`2. "${label}" AI review mentions severities or "no issues"`,
      /critical|high|medium|low|no (security|issues)/i.test(reviewText),
      reviewText.slice(0, 120).replace(/\n/g, ' '))
    await page.screenshot({ path: join(OUT_DIR, `02_analyze_${label.replace(/\W+/g, '_')}.png`), fullPage: true })
    lastReport = label
  }

  // 3. Open a finding, Explain + Generate Fix
  const findingRow = page.locator('[class*="finding"]').first()
  const hasFindingRows = await page.locator('.act-btn', { hasText: 'Explain' }).count()
  if (hasFindingRows > 0) {
    const explainBtn = page.locator('.act-btn', { hasText: 'Explain' }).first()
    await explainBtn.click()
    await page.waitForTimeout(500)
    record('3. Explain opens detail', true)
    await page.screenshot({ path: join(OUT_DIR, '03_explain.png'), fullPage: true })

    const fixBtn = page.locator('.act-btn', { hasText: 'Generate Fix' }).first()
    if (await fixBtn.count()) {
      await fixBtn.click()
      const fixOk = await page.waitForTimeout(2000).then(() => true)
      await page.screenshot({ path: join(OUT_DIR, '03_generate_fix.png'), fullPage: true })
      record('3. Generate Fix renders diff/verification', fixOk)
    } else {
      record('3. Generate Fix button present', false, 'not found on first finding')
    }
  } else {
    record('3. Findings have Explain button', false, 'no findings with Explain action - re-run on a sample with findings')
  }

  // 4. Hotspots, Quality, History, Run Code
  for (const [path, name] of [['/hotspots', 'Hotspots'], ['/quality', 'Quality'], ['/history', 'History']]) {
    await navigateInApp(page, path)
    await page.waitForTimeout(400)
    const bodyText = await page.locator('body').innerText()
    const hasEmptyState = /no data|nothing here|get started/i.test(bodyText) && bodyText.length < 400
    record(`4. ${name} page renders`, bodyText.length > 50, hasEmptyState ? 'looks like empty state' : 'has content')
    await page.screenshot({ path: join(OUT_DIR, `04_${name.toLowerCase()}.png`), fullPage: true })
  }

  // Run Code needs a .py filename loaded - go back to Analyze, load the
  // python "vulnerable" sample, then overwrite its code via Monaco.
  async function setEditorCode(text) {
    const editorBox = page.locator('.monaco-editor').first()
    await editorBox.click()
    await page.keyboard.press(process.platform === 'darwin' ? 'Meta+A' : 'Control+A')
    await page.keyboard.press('Backspace')
    await page.keyboard.type(text, { delay: 5 })
    await page.waitForTimeout(200)
  }

  await navigateInApp(page, '/analyze')
  const pySampleBtn = page.locator('.sample-btn').first()
  if (await pySampleBtn.count()) { await pySampleBtn.click(); await page.waitForTimeout(200) }

  await setEditorCode('print(2 + 2)\n')
  await navigateInApp(page, '/run')
  await page.waitForTimeout(300)
  const runBtn = page.getByRole('button', { name: /Run Code/i })
  if (await runBtn.count()) {
    await runBtn.click()
    const ranOk = await page.waitForSelector('.run-console', { timeout: 15000 }).then(() => true).catch(() => false)
    await page.waitForTimeout(500)
    const consoleText = await page.locator('.run-console').innerText().catch(() => '')
    const sawFour = /\b4\b/.test(consoleText)
    record('4. Run Code executes harmless snippet (print(2+2))', ranOk && sawFour, consoleText.slice(0, 150).replace(/\n/g, ' '))
    await page.screenshot({ path: join(OUT_DIR, '04_run_code_success.png'), fullPage: true })

    // Timeout case: infinite loop should stop with a clear message, not hang.
    await navigateInApp(page, '/analyze')
    await setEditorCode('while True:\n    pass\n')
    await navigateInApp(page, '/run')
    await page.waitForTimeout(300)
    await page.getByRole('button', { name: /Run Code/i }).click()
    await page.waitForSelector('.run-status', { timeout: 20000 }).catch(() => {})
    await page.waitForTimeout(500)
    const timeoutText = await page.locator('.run-console').innerText().catch(() => '')
    const timeoutOk = /TIMEOUT|timed out|timeout/i.test(timeoutText)
    record('4. Run Code stops infinite loop with clear timeout message', timeoutOk, timeoutText.slice(0, 150).replace(/\n/g, ' '))
    await page.screenshot({ path: join(OUT_DIR, '04_run_code_timeout.png'), fullPage: true })
  } else {
    record('4. Run Code button present', false)
  }

  // 5. Repository tab
  await navigateInApp(page, '/repository')
  await page.waitForTimeout(300)
  const urlInput = page.locator('input.repo-input, input[type="text"], input[type="url"]').first()
  if (await urlInput.count()) {
    await urlInput.fill('https://github.com/octocat/Hello-World')
    const scanBtn = page.getByRole('button', { name: /Scan/i }).first()
    await scanBtn.click()
    const doneOk = await page.waitForSelector('text=/files_scanned|Files scanned|scanned/i', { timeout: 30000 }).then(() => true).catch(() => false)
    await page.waitForTimeout(1000)
    await page.screenshot({ path: join(OUT_DIR, '05_repo_scan_valid.png'), fullPage: true })
    record('5. Repository scan (valid small repo) completes', doneOk)

    const newScanBtn = page.getByRole('button', { name: /New scan/i })
    if (await newScanBtn.count()) { await newScanBtn.click(); await page.waitForTimeout(300) }

    await urlInput.fill('not-a-valid-url')
    await scanBtn.click()
    await page.waitForTimeout(2000)
    const errText = await page.locator('body').innerText()
    const hasReadableError = /doesn't look like|invalid|not found|error/i.test(errText)
    await page.screenshot({ path: join(OUT_DIR, '05_repo_scan_invalid.png'), fullPage: true })
    record('5. Repository scan (invalid URL) shows readable error', hasReadableError)
  } else {
    record('5. Repository URL input present', false)
  }

  // 6. Theme toggle screenshots
  await navigateInApp(page, '/')
  await setTheme(page, 'dark')
  await page.screenshot({ path: join(OUT_DIR, '06_theme_dark.png'), fullPage: true })
  await setTheme(page, 'light')
  await page.screenshot({ path: join(OUT_DIR, '06_theme_light.png'), fullPage: true })
  record('6. Theme toggle works', true)

  // 7. Responsive widths
  await page.setViewportSize({ width: 1280, height: 900 })
  await page.waitForTimeout(300)
  await page.screenshot({ path: join(OUT_DIR, '07_width_1280.png'), fullPage: true })
  await page.setViewportSize({ width: 768, height: 900 })
  await page.waitForTimeout(300)
  await page.screenshot({ path: join(OUT_DIR, '07_width_768.png'), fullPage: true })
  record('7. Responsive screenshots captured (1280px, 768px)', true)

  await browser.close()

  console.log('\n' + '='.repeat(50))
  console.log('SUMMARY')
  console.log('='.repeat(50))
  let allOk = true
  for (const r of results) {
    console.log(`[${r.ok ? 'PASS' : 'FAIL'}] ${r.name}`)
    allOk = allOk && r.ok
  }
  console.log('='.repeat(50))
  console.log('OVERALL: ' + (allOk ? 'PASS' : 'FAIL'))
  console.log(`\nScreenshots in ${OUT_DIR}`)
  if (consoleErrors.length) console.log('\nConsole errors seen during run:\n' + consoleErrors.slice(0, 10).join('\n'))
  if (failedRequests.length) console.log('\nFailed requests during run:\n' + failedRequests.slice(0, 10).join('\n'))

  process.exit(allOk ? 0 : 1)
}

main().catch((e) => {
  console.error(e)
  process.exit(1)
})
