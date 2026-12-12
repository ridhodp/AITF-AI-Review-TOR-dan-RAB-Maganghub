// Menguji frontend/nginx.conf yang sebenarnya dengan nginx lokal (unduh ke landing/.nginx-test), tanpa Docker.
// SPA diganti berkas sederhana; /api/ diarahkan ke server JSON palsu (port 8099). Memeriksa rute, header, CSP, dan gzip.
//   node scripts/nginx-test.mjs
import { spawn, spawnSync } from 'node:child_process'
import { createServer as createHttp, get as httpGet } from 'node:http'
import { cpSync, mkdirSync, readFileSync, readdirSync, writeFileSync, rmSync, existsSync } from 'node:fs'
import { resolve } from 'node:path'
import { chromium } from 'playwright'

const T = resolve('.nginx-test')
const NGX = resolve(T, 'nginx-1.27.3')
const PORT = 8089
const html = resolve(T, 'html')
rmSync(html, { recursive: true, force: true })
mkdirSync(resolve(html, 'assets'), { recursive: true })
writeFileSync(resolve(html, 'index.html'), '<!doctype html><title>SPA-STUB</title><div id="root"></div>')
writeFileSync(resolve(html, 'assets/app.js'), 'console.log("spa")')
cpSync(resolve('dist'), resolve(html, 'jeli'), { recursive: true })

const fwd = (p) => p.replaceAll('\\', '/')
let server = readFileSync(resolve('..', 'frontend/nginx.conf'), 'utf8')
server = server.replace('listen 80;', `listen ${PORT};`).replace('/usr/share/nginx/html', fwd(html)).replaceAll('http://api:8000', 'http://127.0.0.1:8099')
const conf = `worker_processes 1;\nerror_log ${fwd(T)}/error.log;\npid ${fwd(T)}/nginx.pid;\nevents { worker_connections 64; }\nhttp {\n include ${fwd(NGX)}/conf/mime.types;\n default_type application/octet-stream;\n access_log off;\n${server}\n}\n`
const confPath = resolve(T, 'test.conf')
writeFileSync(confPath, conf)

const t = spawnSync(resolve(NGX, 'nginx.exe'), ['-t', '-p', NGX, '-c', confPath], { encoding: 'utf8' })
console.log('nginx -t:', (t.stderr + t.stdout).trim().split('\n').pop())
if (t.status !== 0) { console.log(t.stderr); process.exit(1) }

// backend palsu: JSON besar (>1 KB, jenis yang memenuhi syarat dikompres bila gzip dinyalakan untuk JSON)
const api = createHttp((req, res) => { res.setHeader('content-type', 'application/json'); res.end(JSON.stringify({ data: 'x'.repeat(6000), path: req.url })) })
await new Promise((r) => api.listen(8099, '127.0.0.1', r))
const proc = spawn(resolve(NGX, 'nginx.exe'), ['-p', NGX, '-c', confPath], { stdio: 'ignore' })
await new Promise((r) => setTimeout(r, 1500))
const base = `http://127.0.0.1:${PORT}`
let fail = 0
const check = (ok, msg) => { console.log(ok ? 'OK  ' : 'GAGAL', msg); if (!ok) fail++ }
try {
  const get = async (p) => { const r = await fetch(base + p, { redirect: 'manual' }); return { r, body: await r.text() } }

  let { r, body } = await get('/')
  check(r.status === 200 && body.includes('<title>Jeli'), 'GET / -> landing Jeli (200)')
  check((r.headers.get('content-security-policy') || '').includes("script-src 'self'"), 'GET / punya CSP ketat')
  check(r.headers.get('x-content-type-options') === 'nosniff' && r.headers.get('x-frame-options') === 'DENY', 'GET / punya nosniff dan X-Frame-Options')
  check(r.headers.get('cache-control') === 'no-cache', 'GET / tidak di-cache (index berubah tiap deploy)')

  ;({ r, body } = await get('/masuk'))
  check(r.status === 200 && body.includes('SPA-STUB'), 'GET /masuk -> SPA (rute aplikasi tidak berubah)')
  check(!r.headers.get('content-security-policy'), 'GET /masuk tidak diberi CSP landing (perilaku SPA tidak berubah)')
  ;({ r, body } = await get('/pengajuan/123/hasil'))
  check(body.includes('SPA-STUB'), 'rute dalam SPA tetap jatuh ke index.html')
  ;({ r, body } = await get('/index.html'))
  check(body.includes('SPA-STUB'), 'GET /index.html -> SPA')
  ;({ r, body } = await get('/assets/app.js'))
  check(r.status === 200 && body.includes('spa'), 'GET /assets/app.js -> aset SPA')

  const css = /\/jeli\/assets\/index-[\w-]+\.css/.exec(readFileSync(resolve('dist/index.html'), 'utf8'))?.[0]
  ;({ r } = await get(css))
  check(r.status === 200 && (r.headers.get('content-type') || '').startsWith('text/css'), `aset landing ${css} -> text/css`)
  check((r.headers.get('cache-control') || '').includes('immutable'), 'aset ber-hash di-cache lama (immutable)')
  ;({ r, body } = await get('/jeli/boot.js'))
  check(r.status === 200 && (r.headers.get('content-type') || '').includes('javascript') && body.includes('skip-loader'), '/jeli/boot.js -> javascript (skrip sinkron kecil)')
  ;({ r } = await get('/jeli/logo-mark.svg'))
  check(r.status === 200 && (r.headers.get('content-type') || '').includes('svg'), '/jeli/logo-mark.svg -> svg')
  ;({ r } = await get('/jeli/tidak-ada.js'))
  check(r.status === 404, '/jeli/tidak-ada.js -> 404 (tidak jatuh ke index.html)')
  ;({ r, body } = await get('/api/v1/health'))
  check(r.status === 200 && body.includes('"path":"/api/v1/health"'), '/api/v1/ tetap diteruskan ke backend (jawaban dari backend palsu)')
  check(!r.headers.get('content-encoding'), 'JSON dari API tidak dikompres (sengaja)')

  // gzip: file statis dikompres dan diberi Vary; gambar dan font tidak; isi tetap sama setelah dibuka
  // http.get tidak membuka kompresi, jadi n = byte yang benar-benar lewat jaringan
  const gzGet = (p) => new Promise((ok, no) => httpGet(base + p, { headers: { 'accept-encoding': 'gzip' } }, (x) => {
    let n = 0
    x.on('data', (c) => { n += c.length })
    x.on('end', () => ok({ x: { headers: { get: (k) => x.headers[k.toLowerCase()] ?? null } }, n }))
  }).on('error', no))
  const asset = (re) => readFileSync(resolve('dist/index.html'), 'utf8').match(re)?.[0]
  const js = readdirSync(resolve('dist/assets')).find((f) => /^jeli-.*\.js$/.test(f))
  const woff2 = readdirSync(resolve('dist/assets')).find((f) => /latin-800-normal.*\.woff2$/.test(f))
  for (const [label, p, want] of [['JS', `/jeli/assets/${js}`, true], ['CSS', css, true], ['HTML /', '/', true], ['SVG', '/jeli/logo-wordmark.svg', true], ['poster .webp', '/jeli/jeli-poster.webp', false], ['font .woff2', `/jeli/assets/${woff2}`, false]]) {
    const { x, n } = await gzGet(p)
    const enc = x.headers.get('content-encoding')
    check(want ? enc === 'gzip' && /accept-encoding/i.test(x.headers.get('vary') || '') : !enc, `${label}: ${want ? 'dikompres gzip dan ada Vary' : 'tidak dikompres'} (${(n / 1024).toFixed(1)} KB di jaringan)`)
  }
  {
    const plain = await fetch(base + `/jeli/assets/${js}`, { headers: { 'accept-encoding': 'identity' } })
    check(!plain.headers.get('content-encoding'), 'klien tanpa dukungan gzip tetap dilayani tanpa kompresi')
    const a = Buffer.from(await plain.arrayBuffer()), b = readFileSync(resolve('dist/assets', js))
    check(a.equals(b), 'isi JS yang diterima identik dengan berkas build')
  }

  // pemuatan sungguhan di browser: tidak boleh ada pelanggaran CSP atau galat
  const browser = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] })
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
  const bad = []
  page.on('console', (m) => { if (m.type() === 'error' || /Content Security Policy|Refused/i.test(m.text())) bad.push(m.text()) })
  page.on('pageerror', (e) => bad.push('pageerror ' + e.message))
  page.on('requestfailed', (q) => bad.push('requestfailed ' + q.url()))
  await page.goto(base + '/', { waitUntil: 'networkidle' })
  await page.waitForTimeout(3000)
  await page.waitForFunction(() => document.documentElement.classList.contains('ready'), null, { timeout: 40000 })
  check((await page.evaluate(() => document.documentElement.className)).includes('gl-ready'), 'Jeli 3D tampil di bawah CSP (kelas gl-ready)')
  check(bad.length === 0, 'tidak ada pelanggaran CSP atau galat konsol' + (bad.length ? ': ' + bad.slice(0, 3).join(' | ') : ''))
  // Tujuan tautan diperiksa lewat atribut href, dan jawaban nginx untuk /masuk sudah diuji di atas. Klik sungguhan tidak
  // dipakai: di peramban tanpa GPU, penggambaran 3D menahan bingkai dan pemuatan halaman berikutnya terlalu lama.
  check(await page.evaluate(() => document.querySelector('a.pill-sm').getAttribute('href')) === '/masuk', 'tombol "Masuk" menuju /masuk')
  check(await page.evaluate(() => [...document.querySelectorAll('a[href="/masuk"]')].length) >= 3, 'ada beberapa tautan ke /masuk (header, hero, penutup)')
  await browser.close()
} finally {
  proc.kill()
  api.close()
  spawnSync(resolve(NGX, 'nginx.exe'), ['-p', NGX, '-c', confPath, '-s', 'stop'])
}
console.log(fail ? `${fail} pemeriksaan gagal` : 'semua pemeriksaan lolos')
process.exit(fail ? 1 : 0)
