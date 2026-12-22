// Phase 10 screenshots: item 1 (large-file findings list - distinct, correct
// locations per row + a real Auto-Fix All run against the full count, not
// "0 fixed, 1 need review") and item 4 (repo-wide Auto-Fix All - per-file
// before/after + downloadable bundle).
//
// Requires the backend + frontend dev server already running, AND (for the
// item 4 screenshot) a repo scan already seeded into the shared DB - see
// the Phase 10 report for the exact seeding snippet used.
//
// Usage:  BASE_URL=http://localhost:5173 REPO_ID=69 node scripts/capture_phase10_screenshots.mjs
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
import { mkdirSync } from 'node:fs'
import { createRequire } from 'node:module'

const __dirname = dirname(fileURLToPath(import.meta.url))
const { chromium } = createRequire(join(__dirname, '..', 'frontend', 'package.json'))('playwright')
const OUT_DIR = join(__dirname, '..', 'docs', 'screenshots', 'v2', 'phase10')
const BASE_URL = process.env.BASE_URL || 'http://localhost:5173'
const REPO_ID = process.env.REPO_ID || '69'

mkdirSync(OUT_DIR, { recursive: true })

async function resizeToContentHeight(page) {
  const height = await page.evaluate(() => {
    const main = document.querySelector('main')
    const mainTop = main.getBoundingClientRect().top + window.scrollY
    return Math.ceil(mainTop + main.scrollHeight) + 40
  })
  await page.setViewportSize({ width: 1440, height: Math.max(height, 900) })
  await page.waitForTimeout(150)
}

function bigPythonSample(n, { sharedVarName = false } = {}) {
  // sharedVarName=true (the distinct-rows screenshot): every function
  // reuses the SAME local variable name ("query") - this is what the
  // user's original 7,555-finding report actually looked like, and the
  // scenario that exposed item 1's real bug (security_rules.py's taint
  // tracking collapsing every same-named assignment onto the last one
  // seen). sharedVarName=false (the fix-all screenshot): each function
  // gets its OWN variable name, avoiding a SEPARATE, pre-existing,
  // narrower limitation in the same rule's taint-lite matching (it
  // matches by variable NAME ONLY with no per-function scope, so fixing
  // one of many same-named occurrences still finds the name elsewhere in
  // the file and doesn't verify clean) - a real but different, out-of-
  // scope-for-Phase-10 issue, noted in the report rather than silently
  // patched here.
  const lines = []
  for (let i = 0; i < n; i++) {
    const varName = sharedVarName ? 'query' : `query_${i}`
    lines.push(`def unsafe_query_${i}(user_input):`)
    lines.push(`    ${varName} = "SELECT * FROM t WHERE id = " + user_input`)
    lines.push(`    cursor.execute(${varName})`)
    lines.push(`    return ${varName}`)
    lines.push('')
  }
  return lines.join('\n')
}

async function captureItem1(context) {
  const page = await context.newPage()
  await page.goto(`${BASE_URL}/analyze`, { waitUntil: 'networkidle' })
  await page.waitForSelector('.monaco-editor', { timeout: 20000 })
  await page.waitForTimeout(500)

  // Shared-name sample: every function reuses "query" - exactly the real
  // user-reported shape (many same-named vars across a huge file). Proves
  // item 1's actual fix: distinct, correct locations per row.
  const sharedCode = bigPythonSample(150, { sharedVarName: true })
  await page.evaluate(async (text) => { await navigator.clipboard.writeText(text) }, sharedCode)
  await page.click('.monaco-editor')
  await page.keyboard.press('Meta+a')
  await page.keyboard.press('Meta+v')
  await page.waitForTimeout(500)

  console.log('Running analysis on 150-function sample (shared variable name)...')
  await page.click('button:has-text("Analyze Code")')
  await page.waitForSelector('text=/Analyzed \\d+ lines/', { timeout: 30000 })

  // In-app nav link, not page.goto() - a hard navigation silently wipes
  // AppStateContext (the just-run report lives only in React state), a
  // lesson this project already learned the hard way in Phase 9's
  // acceptance script.
  await page.click('a[href="/issues"]')
  await page.waitForSelector('.issues-virtual-list', { timeout: 15000 })
  await page.waitForTimeout(400)

  // Scroll deep into the list - the reported bug was every row showing the
  // SAME location; this proves distinct, correct ones at a deep scroll
  // position, not just the first visible window.
  await page.evaluate(() => {
    document.querySelector('.issues-virtual-list').scrollTop = 100 * 56
  })
  await page.waitForTimeout(300)
  await resizeToContentHeight(page)
  await page.screenshot({ path: join(OUT_DIR, 'item1_distinct_rows.png') })
  console.log('captured item1_distinct_rows.png')

  // Switch to a per-function-variable-name sample for the Auto-Fix All
  // demo: _fix_sql_concat's taint-lite matching is by variable NAME only,
  // with no per-function scope - reusing "query" everywhere (realistic
  // for the distinct-rows screenshot above) would make even a
  // successfully-patched function still "look" tainted because 149
  // OTHER functions share that exact name. That's a real, separate,
  // pre-existing limitation of security_rules.py's taint tracking, not
  // introduced or fixed by Phase 10 - noted here and in the final report
  // rather than silently patched, since it's out of this phase's scope.
  await page.goto(`${BASE_URL}/analyze`, { waitUntil: 'networkidle' })
  await page.waitForSelector('.monaco-editor', { timeout: 20000 })
  await page.waitForTimeout(500)
  const perFnCode = bigPythonSample(150, { sharedVarName: false })
  await page.evaluate(async (text) => { await navigator.clipboard.writeText(text) }, perFnCode)
  await page.click('.monaco-editor')
  await page.keyboard.press('Meta+a')
  await page.keyboard.press('Meta+v')
  await page.waitForTimeout(500)

  console.log('Running analysis on 150-function sample (per-function variable names)...')
  await page.click('button:has-text("Analyze Code")')
  await page.waitForSelector('text=/Analyzed \\d+ lines/', { timeout: 30000 })
  await page.click('a[href="/issues"]')
  await page.waitForSelector('.issues-virtual-list', { timeout: 15000 })
  await page.waitForTimeout(400)
  console.log('Running Auto-Fix All against the full 150-finding set...')
  await page.click('button:has-text("Fix All")')
  await page.waitForSelector('text=/fixed|complete|need review/i', { timeout: 60000 })
  await page.waitForTimeout(800)
  await resizeToContentHeight(page)
  await page.screenshot({ path: join(OUT_DIR, 'item1_fix_all_result.png') })
  console.log('captured item1_fix_all_result.png')

  await page.close()
}

async function captureItem4(context) {
  const page = await context.newPage()
  await page.goto(`${BASE_URL}/repository/${REPO_ID}`, { waitUntil: 'networkidle' })
  await page.waitForSelector('text=/Fix All \\(repo-wide\\)/i', { timeout: 15000 })
  await page.waitForTimeout(400)
  await resizeToContentHeight(page)
  await page.screenshot({ path: join(OUT_DIR, 'item4_repo_before.png') })
  console.log('captured item4_repo_before.png')

  console.log('Running repo-wide Auto-Fix All...')
  await page.click('button:has-text("Fix All (repo-wide)")')
  await page.waitForSelector('text=/file\\(s\\) changed/i', { timeout: 30000 })
  await page.waitForTimeout(500)
  await resizeToContentHeight(page)
  await page.screenshot({ path: join(OUT_DIR, 'item4_repo_fix_all_result.png') })
  console.log('captured item4_repo_fix_all_result.png')

  await page.close()
}

async function main() {
  const browser = await chromium.launch()
  const context = await browser.newContext({
    viewport: { width: 1440, height: 1200 },
    permissions: ['clipboard-read', 'clipboard-write'],
  })

  if (process.env.SKIP_ITEM1 !== '1') await captureItem1(context)
  if (process.env.SKIP_ITEM4 !== '1') await captureItem4(context)

  await browser.close()
  console.log(`Done. Screenshots in ${OUT_DIR}`)
}

main().catch((e) => { console.error(e); process.exit(1) })
