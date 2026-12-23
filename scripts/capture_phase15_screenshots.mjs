// Phase 15: captures real C++ language support (Part A) and C/C++ Run Code
// (Part B) actually working in the running app - not mockups.
//
// Requires the backend + frontend dev server already running.
// Usage:  BASE_URL=http://localhost:5173 node scripts/capture_phase15_screenshots.mjs
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
import { mkdirSync } from 'node:fs'
import { createRequire } from 'node:module'

const __dirname = dirname(fileURLToPath(import.meta.url))
const { chromium } = createRequire(join(__dirname, '..', 'frontend', 'package.json'))('playwright')
const OUT_DIR = join(__dirname, '..', 'docs', 'screenshots', 'v2', 'phase15')
const BASE_URL = process.env.BASE_URL || 'http://localhost:5173'

mkdirSync(OUT_DIR, { recursive: true })

async function main() {
  const browser = await chromium.launch()
  const page = await browser.newPage({ viewport: { width: 1440, height: 1100 } })

  console.log(`Loading ${BASE_URL}/analyze ...`)
  await page.goto(`${BASE_URL}/analyze`, { waitUntil: 'networkidle' })
  await page.waitForSelector('.monaco-editor', { timeout: 15000 })
  await page.waitForTimeout(400)

  // ---- Part A: load the "Vulnerable C++" sample, confirm language badge
  // says "cpp" (not "c"), analyze, and capture the real CPP-B30x findings.
  await page.getByRole('button', { name: 'Vulnerable C++' }).click()
  await page.waitForTimeout(300)
  const badgeText = await page.locator('.lang-badge').innerText()
  if (badgeText.trim().toLowerCase() !== 'cpp') {
    throw new Error(`Expected language badge "cpp", got "${badgeText}"`)
  }
  console.log('Language badge reads "cpp" (not "c") ✓')

  await page.getByRole('button', { name: 'Analyze Code', exact: true }).first().click()
  await page.waitForSelector('.ai-summary', { timeout: 15000 })
  await page.waitForTimeout(500)
  const findingsText = await page.locator('body').innerText()
  const expectedPhrases = [
    'likely memory leak',               // CPP-B301 new without delete
    'no destructor',                    // CPP-B303 raw owning pointer
    'caught by value',                  // CPP-B304 catch by value
    'invalidates iterators',            // CPP-B305 range-for mutation
  ]
  for (const phrase of expectedPhrases) {
    if (!findingsText.includes(phrase)) {
      throw new Error(`Expected to see a finding mentioning "${phrase}" in the findings panel`)
    }
  }
  console.log('Real C++-only findings (new/delete, RAII, catch-by-value, iterator invalidation) present ✓')
  await page.screenshot({ path: join(OUT_DIR, 'analyze_vulnerable_cpp_findings.png'), fullPage: true })
  console.log('captured analyze_vulnerable_cpp_findings.png')

  // ---- Part B: Run Code panel compiles + runs a real, complete C++ program
  // (the Analyze samples are structural-analysis snippets with no main(),
  // same as the pre-existing "Vulnerable C" sample - a real Run Code demo
  // needs a complete program, same as a real user would paste one).
  const runHeader = page.locator('#sec-run .panel-head')

  async function setEditorContent(code) {
    // Set the model value directly via the global `window.monaco` API, not
    // keyboard.type() - Monaco's auto-closing brackets/quotes feature (a
    // TYPING feature) would otherwise double up every brace/quote in real
    // C++ source and silently corrupt it into code that genuinely fails to
    // compile, which is not the scenario this screenshot is demonstrating.
    await page.evaluate((text) => {
      const model = window.monaco.editor.getModels()[0]
      model.setValue(text)
      // fire the change event the app's own onChange listener needs, since
      // setValue() alone updates the model but React only re-renders on
      // Monaco's onDidChangeModelContent, which setValue DOES trigger -
      // this call is just here so the event has definitely flushed before
      // we move on.
    }, code)
    await page.waitForTimeout(300)
  }

  async function clickRunCode() {
    await runHeader.scrollIntoViewIfNeeded()
    const collapseBtn = page.locator('#sec-run button[aria-label*="Run Code"]')
    if (await collapseBtn.count()) {
      const label = await collapseBtn.getAttribute('aria-label')
      if (label && label.includes('Expand')) await collapseBtn.click()
    }
    await page.waitForTimeout(200)
    await page.locator('#sec-run').getByText('▶ Run Code').click()
    await page.waitForSelector('#sec-run .run-status', { timeout: 15000 })
    await page.waitForTimeout(300)
    return page.locator('#sec-run .run-status').innerText()
  }

  const RUNNABLE_CPP = [
    '#include <iostream>',
    'class Greeter {',
    'public:',
    '    Greeter(std::string name) : name_(name) {}',
    '    void greet() { std::cout << "Hello, " << name_ << "!" << std::endl; }',
    'private:',
    '    std::string name_;',
    '};',
    'int main() {',
    '    Greeter g("CodeGuardian");',
    '    g.greet();',
    '    return 0;',
    '}',
    '',
  ].join('\n')
  await setEditorContent(RUNNABLE_CPP)
  const runStatus = await clickRunCode()
  if (!runStatus.includes('SUCCESS')) {
    throw new Error(`Expected EXECUTION SUCCESS for a complete C++ program, got "${runStatus}"`)
  }
  console.log('Complete C++ program compiled (g++) and executed successfully ✓')
  // Element-level screenshot of the Run Code panel itself - a full-page
  // shot risks the SPA's internal scroll container leaving the (now
  // expanded, further down the page) panel out of frame even after
  // scrollIntoViewIfNeeded(), since fullPage captures the DOCUMENT's scroll
  // extent, not necessarily an inner scrollable app shell's.
  await page.locator('#sec-run').screenshot({ path: join(OUT_DIR, 'run_code_cpp_compiled_and_executed.png') })
  console.log('captured run_code_cpp_compiled_and_executed.png')

  // ---- Part B: a real compile error (gcc diagnostic, not a generic failure)
  await setEditorContent('int main() { int x = ; return x; }\n')
  const compileStatus = await clickRunCode()
  if (!compileStatus.includes('COMPILE ERROR')) {
    throw new Error(`Expected a COMPILE ERROR status, got "${compileStatus}"`)
  }
  console.log('Broken C file correctly reports COMPILE ERROR (not a generic failure) ✓')
  await page.locator('#sec-run').screenshot({ path: join(OUT_DIR, 'run_code_c_compile_error.png') })
  console.log('captured run_code_c_compile_error.png')

  await browser.close()
  console.log(`Done. Screenshots in ${OUT_DIR}`)
}

main().catch((e) => {
  console.error(e)
  process.exit(1)
})
