import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
const __dirname = dirname(fileURLToPath(import.meta.url))
const require = createRequire(join(__dirname, '..', 'package.json'))
const { chromium } = require('playwright')

async function shot(page, name) {
  await page.waitForTimeout(350)
  const scrollH = await page.locator('main.overflow-y-auto').first().evaluate((el) => el.scrollHeight).catch(() => 1000)
  await page.setViewportSize({ width: 1440, height: Math.max(1000, scrollH + 40) })
  await page.waitForTimeout(150)
  await page.screenshot({ path: join(__dirname, '..', '..', 'docs', 'screenshots', 'v2', 'phase4', `${name}.png`) })
  await page.setViewportSize({ width: 1440, height: 1000 })
}

async function analyzeSample(page, sampleIndex) {
  await page.goto('http://localhost:5173/analyze', { waitUntil: 'networkidle' })
  await page.waitForTimeout(400)
  await page.locator('.sample-btn').nth(sampleIndex).click()
  await page.waitForTimeout(300)
  await page.getByRole('button', { name: 'Analyze Code', exact: true }).click()
  await page.waitForTimeout(1200)
}

async function captureFixFor(page, findingTitleSubstring, shotName) {
  const row = page.locator('.finding', { hasText: findingTitleSubstring }).first()
  await row.locator('.finding-row').click()
  await page.waitForTimeout(300)
  const genBtn = row.locator('.fix-workflow .fw-actions').getByRole('button', { name: /generate fix/i })
  await genBtn.click()
  await page.waitForTimeout(1500)
  await shot(page, shotName)
}

async function main() {
  const browser = await chromium.launch()
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } })
  const errors = []
  page.on('console', (msg) => { if (msg.type() === 'error') errors.push(msg.text()) })
  page.on('pageerror', (err) => errors.push(String(err)))

  // --- Python fix ---
  await analyzeSample(page, 0)   // "Vulnerable Python" sample chip
  await captureFixFor(page, 'dangerous function eval', '01-python-fix')

  // --- JavaScript fix ---
  await analyzeSample(page, 3)   // "Vulnerable JS" sample chip (index per sample order)
  await captureFixFor(page, 'Hardcoded secret', '02-js-fix')

  // --- C fix ---
  await analyzeSample(page, 4)   // "Vulnerable C" sample chip
  await captureFixFor(page, 'gets() has no bounds', '03-c-fix')

  // --- Auto-Fix All ---
  await analyzeSample(page, 0)   // back to Python sample - most fixable findings
  const autoFixBtn = page.getByRole('button', { name: /auto-fix all/i })
  await autoFixBtn.click()
  await page.waitForTimeout(3000)
  await shot(page, '04-auto-fix-all')

  console.log('errors:', errors.length)
  errors.forEach((e) => console.log(' -', e.slice(0, 300)))
  await browser.close()
}
main()
