// Tangkapan layar halaman landing (untuk memeriksa tampilan). Server dev Vite dinyalakan dan dimatikan oleh skrip ini.
//   node scripts/shot.mjs <berkas.png> [lebar] [tinggi] [penuh=1] [path=/]
import { chromium } from 'playwright'
import { createServer } from 'vite'

const [out, w = '1440', h = '900', full = '0', path = '/'] = process.argv.slice(2)
const server = await createServer({ server: { port: 5180, strictPort: false }, logLevel: 'error' })
await server.listen()
const base = server.resolvedUrls.local[0].replace(/\/$/, '')
const browser = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] })
try {
  const page = await browser.newPage({ viewport: { width: +w, height: +h }, deviceScaleFactor: 1 })
  const logs = []
  await page.addInitScript(() => { window.__noAdapt = true })
  page.on('console', (m) => { if (['error', 'warning'].includes(m.type())) logs.push(`[${m.type()}] ${m.text()}`) })
  page.on('pageerror', (e) => logs.push(`[pageerror] ${e.message}`))
  page.on('requestfailed', (r) => logs.push(`[requestfailed] ${r.url()}`))
  await page.goto(base + path, { waitUntil: 'networkidle' })
  await page.waitForFunction(() => document.documentElement.classList.contains('ready'), null, { timeout: 30000 })
  await page.waitForTimeout(3500) // animasi masuk hero selesai
  if (full === '1') { // picu animasi muncul untuk seluruh halaman
    await page.evaluate(async () => { for (let y = 0; y < document.body.scrollHeight; y += 500) { scrollTo(0, y); await new Promise((r) => setTimeout(r, 120)) } scrollTo(0, 0); document.querySelectorAll('.rv').forEach((e) => e.classList.add('in')); document.querySelectorAll('.bar').forEach((b) => b.style.setProperty('--w', b.dataset.w + '%')) })
    await page.waitForTimeout(1500)
  }
  if (full === '1') await page.addStyleTag({ content: '.top{position:absolute !important}' }) // sticky merusak tangkapan penuh
  await page.screenshot({ path: out, fullPage: full === '1' })
  console.log('kelas <html>:', await page.evaluate(() => document.documentElement.className))
  console.log(logs.join('\n') || 'tidak ada galat konsol')
} finally {
  await browser.close()
  await server.close()
}
