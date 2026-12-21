// Phase 7b: captures dark + light screenshots of the Models page, showing
// the new python/v1_cvefixes and javascript/v1_cvefixes candidate model
// cards (registered, not yet active - see routes.py's candidate_versions).
// Requires the backend + frontend dev server already running.
//
// Usage:  BASE_URL=http://localhost:5174 node scripts/capture_phase7b_screenshots.mjs
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
import { mkdirSync } from 'node:fs'
import { createRequire } from 'node:module'

const __dirname = dirname(fileURLToPath(import.meta.url))
const { chromium } = createRequire(join(__dirname, '..', 'frontend', 'package.json'))('playwright')
const OUT_DIR = join(__dirname, '..', 'docs', 'screenshots', 'v2', 'phase7b')
const BASE_URL = process.env.BASE_URL || 'http://localhost:5174'

mkdirSync(OUT_DIR, { recursive: true })

async function setTheme(page, theme) {
  const current = await page.evaluate(() => document.documentElement.getAttribute('data-theme'))
  if (current === theme) return
  await page.locator('button[aria-label*="theme"]').click()
  await page.waitForTimeout(100)
}

async function resizeToContentHeight(page) {
  // The app's content area scrolls inside <main class="overflow-y-auto">,
  // not document.body - so page.screenshot({fullPage:true}) only ever
  // captures one viewport-height of it. Grow the viewport to the real
  // content height (main's scrollHeight + whatever sits above main, e.g.
  // the sticky top bar) so everything renders without scrolling, then a
  // normal screenshot captures it all.
  const height = await page.evaluate(() => {
    const main = document.querySelector('main')
    const mainTop = main.getBoundingClientRect().top + window.scrollY
    return Math.ceil(mainTop + main.scrollHeight) + 40
  })
  await page.setViewportSize({ width: 1440, height: Math.max(height, 900) })
  await page.waitForTimeout(150)
}

async function main() {
  const browser = await chromium.launch()
  const page = await browser.newPage({ viewport: { width: 1440, height: 1400 } })

  console.log(`Loading ${BASE_URL}/models ...`)
  await page.goto(`${BASE_URL}/models`, { waitUntil: 'networkidle' })
  await page.waitForSelector('text=Language coverage', { timeout: 15000 })
  await page.waitForTimeout(400)

  await setTheme(page, 'dark')
  await resizeToContentHeight(page)
  await page.screenshot({ path: join(OUT_DIR, 'models_dark.png') })
  console.log('captured models_dark.png')

  await setTheme(page, 'light')
  await page.waitForTimeout(150)
  await page.screenshot({ path: join(OUT_DIR, 'models_light.png') })
  console.log('captured models_light.png')

  await browser.close()
  console.log(`Done. Screenshots in ${OUT_DIR}`)
}

main().catch((e) => {
  console.error(e)
  process.exit(1)
})
