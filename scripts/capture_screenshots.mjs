// Captures dark + light screenshots of every CodeGuardian AI page into
// docs/screenshots/. Requires the backend + frontend dev server already
// running (see README) - this does not start them itself.
//
// Usage:  BASE_URL=http://localhost:5174 node scripts/capture_screenshots.mjs
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
import { mkdirSync } from 'node:fs'
import { createRequire } from 'node:module'

const __dirname = dirname(fileURLToPath(import.meta.url))
// playwright is a frontend devDependency (frontend/node_modules), not a
// root one - resolve it from there explicitly rather than depending on cwd.
const { chromium } = createRequire(join(__dirname, '..', 'frontend', 'package.json'))('playwright')
const OUT_DIR = join(__dirname, '..', 'docs', 'screenshots')
const BASE_URL = process.env.BASE_URL || 'http://localhost:5174'

mkdirSync(OUT_DIR, { recursive: true })

const PAGES = [
  { path: '/', name: 'overview' },
  { path: '/analyze', name: 'analyze' },
  { path: '/issues', name: 'issues' },
  { path: '/hotspots', name: 'hotspots' },
  { path: '/quality', name: 'quality' },
  { path: '/repository', name: 'repository' },
  { path: '/history', name: 'history' },
  { path: '/rules', name: 'rules' },
  { path: '/models', name: 'models' },
  { path: '/run', name: 'run' },
  { path: '/settings', name: 'settings' },
  { path: '/design-system', name: 'design_system' },
]

async function setTheme(page, theme) {
  // Clicks the real top-bar toggle rather than poking localStorage/the DOM
  // attribute directly - theming isn't CSS-only anymore (Monaco's own theme
  // follows React state via useThemeContext()), so a synthetic DOM-only
  // switch would silently leave the editor on the wrong theme while every
  // Tailwind-styled element around it looked correct.
  const current = await page.evaluate(() => document.documentElement.getAttribute('data-theme'))
  if (current === theme) return
  await page.locator('button[aria-label*="theme"]').click()
  await page.waitForTimeout(100)
}

async function navigateInApp(page, path) {
  // Click the matching left-nav link so React Router does a client-side
  // transition - a full page.goto() would remount AppStateProvider and lose
  // the analysis we loaded, which is exactly the real data we want visible.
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
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })

  console.log(`Loading ${BASE_URL} ...`)
  await page.goto(BASE_URL, { waitUntil: 'networkidle' })
  await setTheme(page, 'dark')
  await page.reload({ waitUntil: 'networkidle' })

  // Load a real sample and run a real analysis once, up front, so every
  // data-dependent page (Overview, Issues, Hotspots, Quality) has real
  // findings to show instead of an empty state.
  await navigateInApp(page, '/analyze')
  const sampleBtn = page.locator('.sample-btn').first()
  if (await sampleBtn.count()) await sampleBtn.click()
  await page.getByRole('button', { name: /Analyze Code/i }).click()
  await page.waitForSelector('.ai-summary', { timeout: 15000 }).catch(() => {})
  await page.waitForTimeout(500)

  for (const { path, name } of PAGES) {
    await navigateInApp(page, path)

    await setTheme(page, 'dark')
    await page.waitForTimeout(150)
    await page.screenshot({ path: join(OUT_DIR, `${name}_dark.png`), fullPage: true })
    console.log(`captured ${name}_dark.png`)

    await setTheme(page, 'light')
    await page.waitForTimeout(150)
    await page.screenshot({ path: join(OUT_DIR, `${name}_light.png`), fullPage: true })
    console.log(`captured ${name}_light.png`)
  }

  await browser.close()
  console.log(`Done. Screenshots in ${OUT_DIR}`)
}

main().catch((e) => {
  console.error(e)
  process.exit(1)
})
