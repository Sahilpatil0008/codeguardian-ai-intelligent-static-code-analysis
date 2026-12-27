import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
const __dirname = dirname(fileURLToPath(import.meta.url))
const require = createRequire(join(__dirname, '..', 'package.json'))
const { chromium } = require('playwright')

const OUT = join(__dirname, '..', '..', 'docs', 'screenshots', 'v2', 'phase8')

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

  // --- /api/health/ready: readiness probe, now reports run_code_enabled ---
  await page.goto('http://localhost:8000/api/health/ready', { waitUntil: 'networkidle' })
  await shot(page, '01-health-ready-run-code-field')

  // --- Run Code panel, backend running with CG_ENABLE_RUN_CODE=false ---
  await page.goto('http://localhost:5173/analyze', { waitUntil: 'networkidle' })
  await page.waitForTimeout(400)
  await page.locator('.sample-btn').nth(2).click()   // "Clean Python" - short, runnable
  await page.waitForTimeout(300)
  await page.getByRole('button', { name: '▶ Run Code', exact: true }).click()
  await page.waitForSelector('text=RUN CODE DISABLED', { timeout: 10_000 })
  await shot(page, '02-run-code-disabled-plain-notice')

  console.log('errors:', errors.length)
  errors.forEach((e) => console.log(' -', e.slice(0, 300)))
  await browser.close()
}
main()
