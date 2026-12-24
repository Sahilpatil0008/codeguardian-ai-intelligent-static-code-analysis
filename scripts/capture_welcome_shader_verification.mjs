// Verifies the black-hole shader background: screenshots /welcome with
// the effect running, confirms the dashboard pages show no trace of it,
// and pulls REAL frame-time stats from the running canvas (not assumed).
//
// Requires the backend + frontend dev server already running.
// Usage:  BASE_URL=http://localhost:5173 node scripts/capture_welcome_shader_verification.mjs
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
import { mkdirSync } from 'node:fs'
import { createRequire } from 'node:module'

const __dirname = dirname(fileURLToPath(import.meta.url))
const { chromium } = createRequire(join(__dirname, '..', 'frontend', 'package.json'))('playwright')
const OUT_DIR = join(__dirname, '..', 'docs', 'screenshots', 'v2', 'welcome-shader')
const BASE_URL = process.env.BASE_URL || 'http://localhost:5173'

mkdirSync(OUT_DIR, { recursive: true })

async function main() {
  const browser = await chromium.launch()
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })

  console.log(`Loading ${BASE_URL}/welcome ...`)
  await page.goto(`${BASE_URL}/welcome`, { waitUntil: 'networkidle' })

  // The Continue button must be clickable immediately - check BEFORE
  // waiting for the canvas, so this measures real initial interactivity,
  // not interactivity-after-the-effect-settles.
  await page.waitForSelector('button', { timeout: 3000 })
  const btnEnabled = await page.locator('button', { hasText: 'Continue to Dashboard' }).isEnabled()
  if (!btnEnabled) throw new Error('Continue button not immediately interactive')
  console.log('Continue button is interactive immediately ✓')

  await page.waitForSelector('[data-testid="bh-canvas"]', { timeout: 5000 })
  console.log('Canvas mounted (WebGL available in this browser) ✓')

  // Let it run for a few seconds to collect real frame-time samples.
  await page.waitForTimeout(3000)

  const stats = await page.evaluate(() => window.__cgBlackHoleStats?.())
  if (!stats) throw new Error('No frame stats exposed - window.__cgBlackHoleStats missing')
  console.log('Real measured frame stats (inter-frame deltas, not draw-call submission time):', stats)
  console.log(`  -> average: ${stats.avgFrameMs.toFixed(2)} ms/frame (~${(1000 / stats.avgFrameMs).toFixed(1)} fps)`)
  console.log(`  -> worst single frame: ${stats.maxFrameMs.toFixed(2)} ms`)
  console.log(`  -> internal canvas resolution: ${stats.canvasW}x${stats.canvasH}`)

  const dpr = await page.evaluate(() => window.devicePixelRatio)
  console.log(`  -> devicePixelRatio (uncapped, browser-reported): ${dpr}`)

  await page.screenshot({ path: join(OUT_DIR, 'welcome_shader_running.png') })
  console.log('captured welcome_shader_running.png')

  // ---- prefers-reduced-motion: static fallback, no canvas ----
  const page2 = await browser.newPage({
    viewport: { width: 1440, height: 900 },
    reducedMotion: 'reduce',
  })
  await page2.goto(`${BASE_URL}/welcome`, { waitUntil: 'networkidle' })
  await page2.waitForTimeout(500)
  const canvasCount = await page2.locator('[data-testid="bh-canvas"]').count()
  if (canvasCount !== 0) throw new Error('Canvas rendered despite prefers-reduced-motion:reduce')
  console.log('prefers-reduced-motion -> static fallback, no canvas ✓')
  await page2.screenshot({ path: join(OUT_DIR, 'welcome_reduced_motion.png') })
  console.log('captured welcome_reduced_motion.png')
  await page2.close()

  // ---- dashboard pages: zero trace of the effect ----
  const dashboardPages = [
    { path: '/', name: 'overview' },
    { path: '/analyze', name: 'analyze' },
    { path: '/repository', name: 'repository' },
  ]
  for (const { path, name } of dashboardPages) {
    await page.goto(`${BASE_URL}${path}`, { waitUntil: 'networkidle' })
    await page.waitForTimeout(400)
    const leaked = await page.evaluate(() => ({
      canvas: document.querySelectorAll('[data-testid="bh-canvas"]').length,
      bhRoot: document.querySelectorAll('.cg-bh-root').length,
      welcomeRoot: document.querySelectorAll('.cg-welcome').length,
    }))
    if (leaked.canvas || leaked.bhRoot || leaked.welcomeRoot) {
      throw new Error(`Shader/welcome markup leaked into ${path}: ${JSON.stringify(leaked)}`)
    }
    console.log(`${path} (${name}): no shader/welcome markup present ✓`)
    await page.screenshot({ path: join(OUT_DIR, `dashboard_${name}_unaffected.png`) })
    console.log(`captured dashboard_${name}_unaffected.png`)
  }

  await browser.close()
  console.log(`\nDone. Screenshots in ${OUT_DIR}`)
}

main().catch((e) => {
  console.error(e)
  process.exit(1)
})
