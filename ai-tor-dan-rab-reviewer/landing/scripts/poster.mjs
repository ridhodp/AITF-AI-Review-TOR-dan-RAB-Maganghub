// Membuat gambar cadangan Jeli (WebP transparan, dipotong rapat) dari adegan 3D di halaman utama,
// untuk pengunjung tanpa WebGL dan sebagai gambar sementara selagi 3D dimuat. Server dev Vite dinyalakan skrip ini.
//   node scripts/poster.mjs [keluaran=public/jeli-poster.webp]
import { chromium } from 'playwright'
import { createServer } from 'vite'
import { writeFileSync } from 'node:fs'

const out = process.argv[2] || 'public/jeli-poster.webp'
const server = await createServer({ server: { port: 5180, strictPort: false }, logLevel: 'error' })
await server.listen()
const base = server.resolvedUrls.local[0]
const browser = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] })
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1.5 })
  page.on('pageerror', (e) => console.log('[pageerror]', e.message))
  await page.goto(base + '?poster=1', { waitUntil: 'networkidle' })
  await page.waitForFunction(() => window.__jeli && document.documentElement.classList.contains('gl-ready'), null, { timeout: 40000 })
  await page.waitForTimeout(1500)
  const res = await page.evaluate(() => {
    const ctl = window.__jeli
    ctl.draw()
    const src = ctl.renderer.domElement
    const w = src.width, h = src.height
    const tmp = document.createElement('canvas'); tmp.width = w; tmp.height = h
    const x = tmp.getContext('2d', { willReadFrequently: true })
    x.drawImage(src, 0, 0)
    const d = x.getImageData(0, 0, w, h).data
    let x0 = w, y0 = h, x1 = 0, y1 = 0
    for (let yy = 0; yy < h; yy++) for (let xx = 0; xx < w; xx++) {
      if (d[(yy * w + xx) * 4 + 3] > 8) { if (xx < x0) x0 = xx; if (xx > x1) x1 = xx; if (yy < y0) y0 = yy; if (yy > y1) y1 = yy }
    }
    const pad = 6
    x0 = Math.max(0, x0 - pad); y0 = Math.max(0, y0 - pad); x1 = Math.min(w - 1, x1 + pad); y1 = Math.min(h - 1, y1 + pad)
    const cw = x1 - x0 + 1, ch = y1 - y0 + 1
    const crop = document.createElement('canvas'); crop.width = cw; crop.height = ch
    crop.getContext('2d').drawImage(tmp, x0, y0, cw, ch, 0, 0, cw, ch)
    return { url: crop.toDataURL('image/webp', 0.9), cw, ch }
  })
  writeFileSync(out, Buffer.from(res.url.split(',')[1], 'base64'))
  console.log('ditulis', out, `${res.cw}x${res.ch}`, Math.round((res.url.length * 0.75) / 1024), 'KB')
} finally {
  await browser.close()
  await server.close()
}
