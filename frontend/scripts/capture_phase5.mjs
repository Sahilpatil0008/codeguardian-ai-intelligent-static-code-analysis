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
  await page.screenshot({ path: join(__dirname, '..', '..', 'docs', 'screenshots', 'v2', 'phase5', `${name}.png`) })
  await page.setViewportSize({ width: 1440, height: 1000 })
}

function makePythonFile(targetLines) {
  const template = [
    'def func_{i}(a, b, items):',
    '    secret_{i} = "sk_live_abcdef123456"',
    '    total = a + b',
    '    for x in items:',
    '        if x > 0:',
    '            total += x',
    '        elif x < 0:',
    '            total -= x',
    '        else:',
    '            continue',
    '    try:',
    '        result = total / len(items)',
    '    except ZeroDivisionError:',
    '        result = 0',
    '    return result',
    '',
  ].join('\n')
  const linesPerFunc = template.split('\n').length
  const nFuncs = Math.max(1, Math.floor(targetLines / linesPerFunc))
  let code = Array.from({ length: nFuncs }, (_, i) => template.replaceAll('{i}', i)).join('\n')
  const current = code.split('\n').length
  if (current < targetLines) code += '\n' + Array.from({ length: targetLines - current }, (_, i) => `_pad_${i} = ${i}`).join('\n')
  return code
}

async function main() {
  const browser = await chromium.launch()
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } })
  const errors = []
  page.on('console', (msg) => { if (msg.type() === 'error') errors.push(msg.text()) })
  page.on('pageerror', (err) => errors.push(String(err)))

  // --- 1: a 100,000-line file, coverage badge + lazy decorations ---
  await page.goto('http://localhost:5173/analyze', { waitUntil: 'networkidle' })
  await page.waitForSelector('.monaco-editor', { timeout: 20_000 })
  await page.waitForTimeout(500)
  const code = makePythonFile(100_000)
  await page.evaluate((src) => { window.monaco.editor.getModels()[0].setValue(src) }, code)
  await page.waitForTimeout(200)
  const [resp] = await Promise.all([
    page.waitForResponse((r) => r.url().includes('/api/analyze') && r.request().method() === 'POST', { timeout: 60_000 }),
    page.getByRole('button', { name: 'Analyze Code', exact: true }).click(),
  ])
  await resp.finished()
  await page.waitForTimeout(600)
  await shot(page, '01-100k-line-file-coverage')

  // --- 2: Issues page with a very large, virtualized finding count ---
  // in-app navigation (not page.goto, which is a full reload and would wipe
  // the in-memory report state the Issues page reads from)
  await page.getByRole('navigation', { name: 'Project' }).getByRole('link', { name: 'Issues' }).click()
  await page.waitForTimeout(500)
  await shot(page, '02-issues-virtualized-large-count')

  // --- 3: a larger repository scan - virtualized file tree ---
  await page.goto('http://localhost:5173/repository', { waitUntil: 'networkidle' })
  await page.waitForTimeout(400)
  await page.getByPlaceholder('https://github.com/owner/repo').fill('https://github.com/expressjs/express')
  await page.getByRole('button', { name: /scan repository/i }).click()
  await page.waitForSelector('text=Repository Explorer', { timeout: 60000 })
  await page.waitForTimeout(500)
  await shot(page, '03-repository-virtualized-tree')

  console.log('errors:', errors.length)
  errors.forEach((e) => console.log(' -', e.slice(0, 300)))
  await browser.close()
}
main()
