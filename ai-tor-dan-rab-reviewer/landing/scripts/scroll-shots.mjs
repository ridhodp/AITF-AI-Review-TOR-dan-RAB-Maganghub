// Tangkapan layar di beberapa posisi gulir, untuk memeriksa posisi dan pose Jeli di tiap bagian.
//   node scripts/scroll-shots.mjs <awalan-berkas> [lebar] [tinggi]
import { chromium } from 'playwright'
import { createServer } from 'vite'
const [prefix = 'shots/s', w = '1440', h = '900', only = ''] = process.argv.slice(2)
const want = only ? only.split(',') : null
const server = await createServer({ server: { port: 5180, strictPort: false }, logLevel: 'error' })
await server.listen()
const base = server.resolvedUrls.local[0]
const browser = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] })
try {
  const page = await browser.newPage({ viewport: { width: +w, height: +h } })
  const logs = []
  await page.addInitScript(() => { window.__noAdapt = true })
  page.on('pageerror', (e) => logs.push('[pageerror] ' + e.message))
  page.on('console', (m) => { if (m.type() === 'error') logs.push('[console] ' + m.text()) })
  await page.goto(base, { waitUntil: 'networkidle' })
  await page.waitForFunction(() => document.documentElement.classList.contains('ready'), null, { timeout: 40000 })
  await page.waitForTimeout(2500)
  // posisi: [nama, fungsi yang mengembalikan y gulir]
  const spots = [
    ['manifesto', "(() => { const e = document.getElementById('manifesto'); return e.offsetTop + e.offsetHeight * 0.18 })()"],
    ['story0', "(() => { const e = document.getElementById('cara-kerja'); return e.offsetTop + (e.offsetHeight - innerHeight) * 0.06 })()"],
    ['story1', "(() => { const e = document.getElementById('cara-kerja'); return e.offsetTop + (e.offsetHeight - innerHeight) * 0.37 })()"],
    ['story2', "(() => { const e = document.getElementById('cara-kerja'); return e.offsetTop + (e.offsetHeight - innerHeight) * 0.62 })()"],
    ['story3', "(() => { const e = document.getElementById('cara-kerja'); return e.offsetTop + (e.offsetHeight - innerHeight) * 0.92 })()"],
    ['fitur', "(() => { const e = document.getElementById('fitur'); return e.offsetTop + 120 })()"],
    ['fitur2', "(() => { const e = document.getElementById('fitur'); return e.offsetTop + e.offsetHeight * 0.55 })()"],
    ['hasil', "(() => { const e = document.getElementById('hasil-uji'); return e.offsetTop + e.offsetHeight * 0.2 })()"],
    ['kendali', "(() => { const e = document.getElementById('kendali'); return e.offsetTop + e.offsetHeight * 0.25 })()"],
    ['cta', "(() => { const e = document.getElementById('cta'); return e.offsetTop })()"],
    ['bawah', "document.documentElement.scrollHeight"],
  ]
  for (const [name, expr] of spots) {
    if (want && !want.includes(name)) continue
    const y = await page.evaluate(expr)
    await page.evaluate((yy) => window.scrollTo(0, yy), y)
    await page.waitForTimeout(+(process.env.WAIT || 2600))
    await page.screenshot({ path: `${prefix}-${name}.png` })
    console.log(name, Math.round(y))
  }
  console.log(logs.join('\n') || 'tidak ada galat konsol')
} finally { await browser.close(); await server.close() }
