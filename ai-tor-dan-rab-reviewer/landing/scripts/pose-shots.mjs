// Memotret wajah dan pose Jeli dari dekat (idle, inspect, cheer) untuk memeriksa ekspresi dan kaca pembesar.
//   node scripts/pose-shots.mjs <awalan=shots/pose> [lebar=1100] [tinggi=800]
import { chromium } from 'playwright'
import { createServer } from 'vite'

const [prefix = 'shots/pose', w = '1100', h = '800'] = process.argv.slice(2)
const server = await createServer({ server: { port: 5180, strictPort: false }, logLevel: 'error' })
await server.listen()
const base = server.resolvedUrls.local[0]
const browser = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] })
try {
  const page = await browser.newPage({ viewport: { width: +w, height: +h } })
  page.on('pageerror', (e) => console.log('[pageerror]', e.message))
  await page.goto(base + '?poster=1', { waitUntil: 'networkidle' })
  await page.waitForFunction(() => window.__jeli && document.documentElement.classList.contains('gl-ready'), null, { timeout: 40000 })
  // sembunyikan teks halaman agar yang terlihat hanya Jeli di latar biru
  await page.addStyleTag({ content: 'main, .top, .loader, .cursor { visibility: hidden !important } body { background: #46aef0 }' })
  const shots = [
    ['idle-wajah', { x: 0, feet: -1.5, scale: 1.7, rotY: 0, shadow: 0, pose: 'idle', look: [0, 0] }],
    ['cheer-wajah', { x: 0, feet: -1.5, scale: 1.7, rotY: 0, shadow: 0, pose: 'cheer', look: [0, 0] }],
    ['inspect', { x: 0.05, feet: -0.8, scale: 0.95, rotY: -0.5, shadow: 0, pose: 'inspect', look: [-0.9, 0] }],
    ['cheer', { x: 0, feet: -0.8, scale: 0.95, rotY: 0, shadow: 1, pose: 'cheer', look: [0, 0] }],
  ]
  for (const [name, l] of shots) {
    await page.evaluate((layout) => window.__jeli.snap(layout), l)
    await page.waitForTimeout(500)
    await page.screenshot({ path: `${prefix}-${name}.png` })
    console.log('ok', name)
  }
} finally { await browser.close(); await server.close() }
