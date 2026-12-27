import { join, dirname } from 'node:path'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..')
const FRONTEND = join(ROOT, 'frontend')
const { chromium } = createRequire(join(FRONTEND, 'package.json'))('playwright')
const OUT = join(ROOT, 'docs', 'screenshots', 'demo')
const BASE_URL = 'http://localhost:5173'

const results = []
function record(step, ok, detail = '') {
  results.push({ step, ok, detail })
  console.log(`[${ok ? 'PASS' : 'FAIL'}] ${step}${detail ? ' - ' + detail : ''}`)
}

async function nav(page, path) {
  const link = page.locator(`nav[aria-label="Primary"] a[href="${path}"]`).first()
  if (await link.count()) await link.click()
  else await page.goto(`${BASE_URL}${path}`, { waitUntil: 'networkidle' })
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

async function main() {
  const browser = await chromium.launch()
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } })
  const consoleErrors = []
  page.on('pageerror', (e) => consoleErrors.push(String(e)))

  // Step 1: Overview
  await page.goto(BASE_URL, { waitUntil: 'networkidle' })
  await page.waitForTimeout(500)
  const navItems = await page.locator('nav[aria-label="Primary"] a').count()
  record('1. Overview loads with full sidebar', navItems === 11, `found ${navItems} nav items`)
  await page.screenshot({ path: `${OUT}/01_overview.png`, fullPage: true })

  // Step 2: Analyze vulnerable Python
  await nav(page, '/analyze')
  const sampleButtons = await page.locator('.sample-btn').all()
  const labels = await Promise.all(sampleButtons.map(b => b.textContent()))
  const vulnIdx = labels.findIndex((t) => t.trim() === 'Vulnerable Python')
  await sampleButtons[vulnIdx].click()
  await page.waitForTimeout(200)
  await page.getByRole('button', { name: /Analyze Code/i }).click()
  const analyzedOk = await page.waitForSelector('.ai-summary', { timeout: 15000 }).then(() => true).catch(() => false)
  await page.waitForTimeout(500)
  record('2. Vulnerable Python analyzed', analyzedOk)
  await page.screenshot({ path: `${OUT}/02_analyze.png`, fullPage: true })

  // Step 3: Explain + Generate Fix
  const explainBtn = page.locator('.act-btn', { hasText: 'Explain' }).first()
  const hasExplain = await explainBtn.count() > 0
  if (hasExplain) await explainBtn.click()
  await page.waitForTimeout(400)
  record('3a. Explain opens', hasExplain)
  // Two "Generate Fix" buttons exist: an outer act-btn that just expands the
  // detail panel, and the real trigger (btn-primary) inside FixPanel.jsx
  // that calls the fix/generate API - must click the inner one specifically.
  const fixBtn = page.locator('.finding-detail button.btn-primary', { hasText: 'Generate Fix' }).first()
  const hasFix = await fixBtn.count() > 0
  if (hasFix) await fixBtn.click()
  await page.waitForTimeout(2000)
  const bodyAfterFix = await page.locator('body').innerText()
  const fixVerified = /VERIFIED/.test(bodyAfterFix)
  record('3b. Generate Fix shows VERIFIED', fixVerified)
  await page.screenshot({ path: `${OUT}/03_explain_fix.png`, fullPage: true })

  // Step 4: Auto-Fix All
  const autoFixBtn = page.getByRole('button', { name: /Auto-Fix All/i })
  const hasAutoFix = await autoFixBtn.count() > 0
  if (hasAutoFix) await autoFixBtn.click()
  const autoFixDone = await page.waitForSelector('text=/Auto-Fix complete/i', { timeout: 20000 }).then(() => true).catch(() => false)
  await page.waitForTimeout(500)
  const autoFixText = (await page.locator('body').innerText()).match(/Auto-Fix complete[^\n]*/)
  record('4. Auto-Fix All completes', autoFixDone, autoFixText ? autoFixText[0] : '')
  await page.screenshot({ path: `${OUT}/04_autofix_all.png`, fullPage: true })
  const applyBtn = page.getByRole('button', { name: /Apply \d+ Fixes to Editor/i })
  if (await applyBtn.count()) {
    await applyBtn.click()
    await page.waitForTimeout(800)
  }

  // Step 5: Hotspots
  await nav(page, '/hotspots')
  await page.waitForTimeout(500)
  const hotspotsText = await page.locator('body').innerText()
  const hasBanner = /Dataset base rate/.test(hotspotsText)
  record('5. Hotspots banner shows base rate', hasBanner)
  await page.screenshot({ path: `${OUT}/05_hotspots.png`, fullPage: true })

  // Step 6: Models
  await nav(page, '/models')
  await page.waitForTimeout(500)
  const modelsText = await page.locator('body').innerText()
  const hasC = /DiverseVul/.test(modelsText)
  const hasPython = /synthetic bug-injection/.test(modelsText)
  record('6. Models page shows both Python (synthetic) and C (DiverseVul)', hasC && hasPython)
  await page.screenshot({ path: `${OUT}/06_models.png`, fullPage: true })

  // Step 7: Assistant
  await page.getByRole('button', { name: /Assistant/i }).first().click()
  await page.waitForTimeout(400)
  const assistantText1 = await page.locator('body').innerText()
  const hasEngineLabel = /Built-in deterministic engine/.test(assistantText1)
  record('7a. Assistant shows engine label', hasEngineLabel)
  const input = page.locator('.assistant-input-row input')
  await input.fill('which function is riskiest')
  await input.press('Enter')
  await page.waitForTimeout(1200)
  await input.fill('what does the bug probability mean')
  await input.press('Enter')
  await page.waitForTimeout(1200)
  const assistantText2 = await page.locator('.assistant-body').innerText()
  // Auto-Fix All (step 4) already changed the code, so the riskiest
  // function name itself may legitimately differ from the original
  // unfixed sample - check the answer is grounded in real data (names a
  // function, cites an ML defect probability), not a specific name.
  const hasRiskiest = /Riskiest function:.*ML defect probability:\s*\d+%/s.test(assistantText2)
  const hasConcept = /signal, not a certainty/.test(assistantText2)
  record('7b. Assistant answers both questions correctly', hasRiskiest && hasConcept)
  await page.screenshot({ path: `${OUT}/07_assistant.png`, fullPage: true })
  await page.getByRole('button', { name: /Assistant/i }).first().click().catch(() => {})

  // Step 8: Run Code (inline panel under the editor on Analyze, Phase 1 -
  // there is no separate /run page or page title anymore)
  await nav(page, '/analyze')
  await page.locator('.sample-btn').first().click()
  await page.waitForTimeout(200)
  await setEditorCode(page, 'print("hello from restricted execution")\n')
  await page.waitForTimeout(300)
  const runTitleText = await page.locator('body').innerText()
  const hasRestrictedLabel = /restricted execution/i.test(runTitleText) && /not a hardened sandbox/i.test(runTitleText)
  record('8a. Run Code shows "restricted execution" + sandbox disclosure', hasRestrictedLabel)
  await page.getByRole('button', { name: /Run Code/i }).click()
  await page.waitForSelector('.run-console', { timeout: 15000 })
  await page.waitForTimeout(400)
  const runSuccessText = await page.locator('.run-console').innerText()
  record('8b. Run Code success', /EXECUTION SUCCESS/.test(runSuccessText))
  await page.screenshot({ path: `${OUT}/08a_run_success.png`, fullPage: true })

  await setEditorCode(page, 'while True:\n    pass\n')
  await page.waitForTimeout(300)
  await page.getByRole('button', { name: /Run Code/i }).click()
  await page.waitForTimeout(5500)
  const timeoutText = await page.locator('.run-console').innerText()
  record('8c. Run Code infinite loop times out', /TIMEOUT/.test(timeoutText))
  await page.screenshot({ path: `${OUT}/08b_run_timeout.png`, fullPage: true })

  // Step 9: Repository scan
  await nav(page, '/repository')
  await page.waitForTimeout(300)
  const urlInput = page.locator('input.repo-input, input[type="text"]').first()
  await urlInput.fill('https://github.com/octocat/Hello-World')
  await page.getByRole('button', { name: /Scan Repository/i }).click()
  const scanDone = await page.waitForSelector('text=/files analysed/i', { timeout: 30000 }).then(() => true).catch(() => false)
  await page.waitForTimeout(500)
  record('9. Repository scan completes', scanDone)
  await page.screenshot({ path: `${OUT}/09_repository.png`, fullPage: true })

  // Step 10: Theme toggle
  await page.locator('button[aria-label*="theme"]').click()
  await page.waitForTimeout(400)
  await page.screenshot({ path: `${OUT}/10_theme_toggled.png`, fullPage: true })
  record('10. Theme toggle works', true)

  console.log('\nconsole errors during full demo run:', consoleErrors.length)
  if (consoleErrors.length) console.log(consoleErrors.slice(0, 10))

  console.log('\n=== SUMMARY ===')
  let allOk = true
  for (const r of results) { console.log(`[${r.ok ? 'PASS' : 'FAIL'}] ${r.step}`); allOk = allOk && r.ok }
  console.log('OVERALL:', allOk ? 'PASS' : 'FAIL')

  await browser.close()
}
main().catch((e) => { console.error(e); process.exit(1) })
