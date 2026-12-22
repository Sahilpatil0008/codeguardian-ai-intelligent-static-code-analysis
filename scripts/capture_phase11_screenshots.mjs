// Phase 11: captures the Analyze editor with Monaco's suggestion widget
// open after typing "pri" in a Python file, proving the offline static
// keyword/builtin autocomplete provider is wired up and showing "print".
//
// Requires the backend + frontend dev server already running.
// Usage:  BASE_URL=http://localhost:5173 node scripts/capture_phase11_screenshots.mjs
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
import { mkdirSync } from 'node:fs'
import { createRequire } from 'node:module'

const __dirname = dirname(fileURLToPath(import.meta.url))
const { chromium } = createRequire(join(__dirname, '..', 'frontend', 'package.json'))('playwright')
const OUT_DIR = join(__dirname, '..', 'docs', 'screenshots', 'v2', 'phase11')
const BASE_URL = process.env.BASE_URL || 'http://localhost:5173'

mkdirSync(OUT_DIR, { recursive: true })

async function main() {
  const browser = await chromium.launch()
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } })

  console.log(`Loading ${BASE_URL}/analyze ...`)
  await page.goto(`${BASE_URL}/analyze`, { waitUntil: 'networkidle' })
  await page.waitForSelector('.monaco-editor', { timeout: 15000 })
  await page.waitForTimeout(400)

  // Click into the editor body, go to a fresh line at the end, then type.
  await page.locator('.monaco-editor .view-lines').click()
  await page.keyboard.press('Control+End')
  await page.keyboard.press('Enter')
  await page.keyboard.type('pri', { delay: 80 })

  await page.waitForSelector('.monaco-editor .suggest-widget', { timeout: 5000 })
  await page.waitForTimeout(700)
  const widgetText = await page.locator('.monaco-editor .suggest-widget').innerText()
  if (!widgetText.includes('print')) {
    throw new Error(`Expected "print" in the suggestion widget, got: ${widgetText}`)
  }
  console.log('Suggestion widget contains "print" ✓')

  await page.screenshot({ path: join(OUT_DIR, 'analyze_autocomplete_dropdown.png') })
  console.log('captured analyze_autocomplete_dropdown.png')

  // Tab completes the suggestion - the new last line (where we typed "pri")
  // should now read exactly "print".
  await page.keyboard.press('Tab')
  await page.waitForTimeout(200)
  const text = await page.locator('.monaco-editor').innerText()
  if (!text.trimEnd().endsWith('print')) {
    throw new Error(`Expected the editor's last line to be "print" after Tab, got tail: ${text.slice(-40)}`)
  }
  console.log('Tab accepted the suggestion -> new line now reads "print" ✓')

  await browser.close()
  console.log(`Done. Screenshot in ${OUT_DIR}`)
}

main().catch((e) => {
  console.error(e)
  process.exit(1)
})
