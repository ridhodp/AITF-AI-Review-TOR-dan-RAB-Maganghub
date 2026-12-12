// Menguji jalur cadangan: (1) tanpa WebGL poster statis tetap tampil dan halaman tetap terbuka,
// (2) "kurangi gerakan" membuat Jeli diam dan semua konten langsung terlihat tanpa loader.
import { chromium } from 'playwright'
import { createServer } from 'vite'

const server = await createServer({ server: { port: 5180, strictPort: false }, logLevel: 'error' })
await server.listen()
const base = server.resolvedUrls.local[0]
let fail = 0
const check = (ok, msg) => { console.log(ok ? 'OK  ' : 'GAGAL', msg); if (!ok) fail++ }
const ready = (page) => page.waitForFunction(() => document.documentElement.classList.contains('ready'), null, { timeout: 40000 })
try {
  // 1. tanpa WebGL
  let browser = await chromium.launch({ args: ['--disable-3d-apis', '--disable-gpu'] })
  let page = await browser.newPage({ viewport: { width: 1200, height: 800 } })
  const errs = []
  page.on('pageerror', (e) => errs.push(e.message))
  await page.goto(base, { waitUntil: 'networkidle' })
  await ready(page).catch(() => {})
  await page.waitForTimeout(1500)
  const noGl = await page.evaluate(() => { const c = document.createElement('canvas'); return !(c.getContext('webgl2') || c.getContext('webgl')) })
  check(noGl, 'WebGL memang dimatikan di sesi uji')
  const st = await page.evaluate(() => ({
    cls: document.documentElement.className,
    canvas: !!document.querySelector('#stage canvas'),
    poster: (() => { const i = document.getElementById('poster'); return i.complete && i.naturalWidth > 0 && getComputedStyle(i).opacity === '1' })(),
    loaderGone: document.getElementById('loader').classList.contains('gone') || getComputedStyle(document.getElementById('loader')).display === 'none',
    heroIn: document.getElementById('hero').classList.contains('in'),
  }))
  check(st.cls.includes('no-gl') && !st.cls.includes('gl-ready') && !st.canvas, 'tanpa WebGL: tidak ada kanvas, kelas no-gl terpasang')
  check(st.poster, 'tanpa WebGL: poster statis tampil')
  check(st.heroIn && st.loaderGone, 'tanpa WebGL: loader selesai dan hero tampil (halaman tidak macet)')
  check(errs.length === 0, 'tanpa WebGL: tidak ada galat skrip' + (errs.length ? ': ' + errs[0] : ''))
  await browser.close()

  // 2. kurangi gerakan
  browser = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] })
  const ctx = await browser.newContext({ viewport: { width: 1200, height: 800 }, reducedMotion: 'reduce' })
  page = await ctx.newPage()
  await page.goto(base, { waitUntil: 'networkidle' })
  await ready(page)
  await page.waitForTimeout(2500)
  const snap = () => page.evaluate(() => document.querySelector('#stage canvas').toDataURL('image/png').length)
  const a = await snap()
  await page.waitForTimeout(1500)
  const b = await snap()
  const s2 = await page.evaluate(() => ({
    gl: document.documentElement.classList.contains('gl-ready'),
    loaderHidden: getComputedStyle(document.getElementById('loader')).display === 'none',
    rv: [...document.querySelectorAll('.rv')].every((e) => e.classList.contains('in')),
    words: [...document.querySelectorAll('.mw')].every((e) => e.classList.contains('on')),
    lenis: document.documentElement.classList.contains('lenis'),
    cursor: getComputedStyle(document.getElementById('cursor')).display,
  }))
  check(s2.gl, 'kurangi gerakan: Jeli tetap tampil')
  check(a === b, 'kurangi gerakan: kanvas tidak berubah antar bingkai (diam)')
  check(s2.loaderHidden, 'kurangi gerakan: loader tidak ditampilkan')
  check(s2.rv && s2.words, 'kurangi gerakan: semua bagian dan kata manifesto langsung terlihat')
  check(!s2.lenis, 'kurangi gerakan: guliran halus (Lenis) tidak dipasang')
  await browser.close()
} finally {
  await server.close()
}
console.log(fail ? `${fail} pemeriksaan gagal` : 'semua pemeriksaan lolos')
process.exit(fail ? 1 : 0)
