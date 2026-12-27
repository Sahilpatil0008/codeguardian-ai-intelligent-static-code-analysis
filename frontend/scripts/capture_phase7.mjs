import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
const __dirname = dirname(fileURLToPath(import.meta.url))
const require = createRequire(join(__dirname, '..', 'package.json'))
const { chromium } = require('playwright')

const OUT = join(__dirname, '..', '..', 'docs', 'screenshots', 'v2', 'phase7')

async function shot(page, name) {
  await page.waitForTimeout(300)
  const scrollH = await page.locator('main.overflow-y-auto').first().evaluate((el) => el.scrollHeight).catch(() => 1000)
  await page.setViewportSize({ width: 1440, height: Math.max(1000, scrollH + 40) })
  await page.waitForTimeout(150)
  await page.screenshot({ path: `${OUT}/${name}.png` })
  await page.setViewportSize({ width: 1440, height: 1000 })
}

async function main() {
  const browser = await chromium.launch()
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } })
  const errors = []
  page.on('console', (msg) => { if (msg.type() === 'error') errors.push(msg.text()) })
  page.on('pageerror', (err) => errors.push(String(err)))

  // --- Models page: registry version badges, per-language honest cards ---
  await page.goto('http://localhost:5173/models', { waitUntil: 'networkidle' })
  await page.waitForSelector('text=Language coverage', { timeout: 20_000 })
  await page.waitForTimeout(500)
  await shot(page, '01-models-page-overview')

  // scroll to the C model card (real DiverseVul data, version badge, calibration note)
  const cHeading = page.getByRole('heading', { name: 'C', exact: true })
  if (await cHeading.count()) {
    await cHeading.scrollIntoViewIfNeeded()
    await page.waitForTimeout(300)
    await shot(page, '02-models-c-real-data-version-badge')
  }

  // JavaScript card: still heuristic-only, honestly labelled
  const jsHeading = page.getByRole('heading', { name: 'JavaScript', exact: true })
  if (await jsHeading.count()) {
    await jsHeading.scrollIntoViewIfNeeded()
    await page.waitForTimeout(300)
    await shot(page, '03-models-javascript-still-heuristic')
  }

  // --- /api/health/ready, raw JSON (served by the backend itself, not the SPA) ---
  await page.goto('http://localhost:8000/api/health/ready', { waitUntil: 'networkidle' })
  await page.waitForTimeout(300)
  await page.screenshot({ path: `${OUT}/04-health-ready-endpoint.png` })

  console.log('errors:', errors.length)
  errors.forEach((e) => console.log(' -', e.slice(0, 300)))
  await browser.close()
}
main()
