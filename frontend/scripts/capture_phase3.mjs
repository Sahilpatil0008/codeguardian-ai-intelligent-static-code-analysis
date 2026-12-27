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
  await page.screenshot({ path: join(__dirname, '..', '..', 'docs', 'screenshots', 'v2', 'phase3', `${name}.png`) })
  await page.setViewportSize({ width: 1440, height: 1000 })
}

async function main() {
  const browser = await chromium.launch()
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } })
  const errors = []
  page.on('console', (msg) => { if (msg.type() === 'error') errors.push(msg.text()) })
  page.on('pageerror', (err) => errors.push(String(err)))

  await page.goto('http://localhost:5173/repository', { waitUntil: 'networkidle' })
  await page.waitForTimeout(400)

  await page.getByPlaceholder('https://github.com/owner/repo').fill('https://github.com/expressjs/express')
  await page.getByRole('button', { name: /scan repository/i }).click()

  await page.waitForSelector('text=Repository Explorer', { timeout: 60000 })
  await shot(page, '01-repository-scanned')

  // open a risky file (one with findings) from the "Top risky files" list
  const riskyRow = page.locator('.rt-risky-row').first()
  await riskyRow.click()
  await page.waitForTimeout(600)
  await shot(page, '02-repository-pre-finding')

  // expand the first finding to show the highlighted line + detail
  const findingRow = page.locator('.rex-finding').first()
  if (await findingRow.count()) {
    await findingRow.click()
    await page.waitForTimeout(400)
    await shot(page, '03-file-with-highlighted-finding')
  }

  // A second, real scan (kennethreitz/records) - os.system(...) there
  // (CG-S103, shell command injection risk) has a deterministic fixer, so
  // this shows a REAL non-empty patch diff rather than the "no deterministic
  // repair" honest message express's findings happen to hit.
  await page.getByRole('button', { name: /new scan/i }).click()
  await page.waitForTimeout(300)
  await page.getByPlaceholder('https://github.com/owner/repo').fill('https://github.com/kennethreitz/records')
  await page.getByRole('button', { name: /scan repository/i }).click()
  await page.waitForSelector('text=Repository Explorer', { timeout: 60000 })

  await page.locator('.rex-search input').fill('setup.py')
  await page.waitForTimeout(300)
  await page.locator('.rt-file').first().click()
  await page.waitForTimeout(500)

  const shellFinding = page.locator('.rex-finding', { hasText: 'Shell command injection risk' }).first()
  await shellFinding.click()
  await page.waitForTimeout(400)

  const genBtn = page.getByRole('button', { name: /generate fix/i }).first()
  await genBtn.click()
  await page.waitForTimeout(3000)
  await shot(page, '04-fix-diff')

  const applyBtn = page.getByRole('button', { name: /apply fix/i }).first()
  if (await applyBtn.count()) {
    await applyBtn.click()
    await page.waitForTimeout(1500)
    await shot(page, '05-after-apply-reanalyzed')
  }

  console.log('errors:', errors.length)
  errors.forEach((e) => console.log(' -', e.slice(0, 300)))
  await browser.close()
}
main()
