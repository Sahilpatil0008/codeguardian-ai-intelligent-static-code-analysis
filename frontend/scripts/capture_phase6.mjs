import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
const __dirname = dirname(fileURLToPath(import.meta.url))
const require = createRequire(join(__dirname, '..', 'package.json'))
const { chromium } = require('playwright')

const OUT = join(__dirname, '..', '..', 'docs', 'screenshots', 'v2', 'phase6')

async function shot(page, name) {
  await page.waitForTimeout(300)
  await page.screenshot({ path: `${OUT}/${name}.png` })
}

async function ask(page, message) {
  const input = page.getByPlaceholder(/ask about|analyze code first/i)
  await input.fill(message)
  await page.getByRole('button', { name: 'Send', exact: true }).click()
  // wait until the busy "analyzing context…" indicator is gone again
  await page.waitForFunction(() => !document.body.innerText.includes('analyzing context'), { timeout: 20_000 })
  await page.waitForTimeout(300)
}

async function main() {
  const browser = await chromium.launch()
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } })
  const errors = []
  page.on('console', (msg) => { if (msg.type() === 'error') errors.push(msg.text()) })
  page.on('pageerror', (err) => errors.push(String(err)))

  // --- load the "Vulnerable Python" sample and analyze it ---
  await page.goto('http://localhost:5173/analyze', { waitUntil: 'networkidle' })
  await page.waitForTimeout(400)
  await page.locator('.sample-btn').nth(0).click()
  await page.waitForTimeout(300)
  await page.getByRole('button', { name: 'Analyze Code', exact: true }).click()
  await page.waitForTimeout(1200)

  // --- open the Assistant drawer ---
  await page.getByRole('button', { name: /assistant/i }).click()
  await page.waitForTimeout(400)

  // 1. "Why is my security score low?" - real score + real driver finding, deterministic engine badge
  await ask(page, 'Why is my security score low?')
  await shot(page, '01-why-is-my-score-low')

  // 2. "Find all critical vulnerabilities" - real findings list from list_findings tool
  await ask(page, 'Find all critical vulnerabilities')
  await shot(page, '02-find-critical-vulnerabilities')

  // 3. "Show risky functions" - real hotspots from get_function_risk tool
  await ask(page, 'Show risky functions')
  await shot(page, '03-show-risky-functions')

  // 4. "Explain this vulnerability" - explain_finding tool, cites a real rule/line
  await ask(page, 'Explain this vulnerability')
  await shot(page, '04-explain-this-vulnerability')

  // 5. "Fix the highest priority issue" - generate_fix tool, real verified before/after
  await ask(page, 'Fix the highest priority issue')
  await shot(page, '05-fix-highest-priority-issue')

  // 6. "Run the code" on the vulnerable sample - real restricted runner, correctly BLOCKS
  await ask(page, 'Run the code')
  await shot(page, '06-run-code-blocked-dangerous')

  // --- switch to safe code in the editor so "run the code" has real stdout to show ---
  await page.waitForSelector('.monaco-editor', { timeout: 20_000 })
  const safeCode = "print('hello from CodeGuardian')\nfor i in range(3):\n    print('count:', i)\n"
  await page.evaluate((src) => { window.monaco.editor.getModels()[0].setValue(src) }, safeCode)
  await page.waitForTimeout(200)
  await page.getByRole('button', { name: 'Analyze Code', exact: true }).click()
  await page.waitForTimeout(1200)

  // 7. "Run the code" on safe code - real stdout from the restricted runner
  await ask(page, 'Run the code')
  await shot(page, '07-run-code-real-output')

  console.log('errors:', errors.length)
  errors.forEach((e) => console.log(' -', e.slice(0, 300)))
  await browser.close()
}
main()
