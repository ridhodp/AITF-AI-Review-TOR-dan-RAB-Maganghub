import './style.css'
import { reduce, initSplit, initReveal, initScrub, initCounters, initHeader, initCursor, initScroll } from './ui.js'
import { initStory } from './story.js'

const root = document.documentElement
const loader = document.getElementById('loader')
const countEl = document.getElementById('loader-count')
const barEl = document.getElementById('loader-bar')
const skipLoader = root.classList.contains('skip-loader') || reduce

// --- antarmuka yang tidak bergantung pada 3D
initSplit()
initReveal()
initScrub()
initCounters()
initHeader()
initCursor()
initStory()
const lenis = initScroll()

// --- Jeli 3D: dimuat terpisah agar teks tampil lebih dulu; tanpa WebGL, gambar cadangan tetap tampil
const hasWebGL = (() => {
  try { const c = document.createElement('canvas'); return !!(c.getContext('webgl2') || c.getContext('webgl')) } catch { return false }
})()
let glDone = !hasWebGL
let ctl = null
const glReady = !hasWebGL
  ? Promise.resolve(null)
  : import('./jeli.js').then(async ({ mountJeli }) => {
      const { initStage, HERO_STATE } = await import('./stage.js')
      const poster = import.meta.env.DEV && location.search.includes('poster')
      ctl = mountJeli(document.getElementById('stage'), { onReady: () => {}, onFail: () => {}, still: reduce || poster })
      if (ctl) {
        ctl.snap(HERO_STATE) // mulai langsung di posisi hero, tanpa tumbuh dari nol
        initStage(ctl)
        root.classList.add('gl-ready')
        if (poster || import.meta.env.DEV) window.__jeli = ctl
      }
      return ctl
    }).catch(() => null)
glReady.finally(() => { glDone = true })

if (!hasWebGL) root.classList.add('no-gl')

// --- loader: hitungan naik mengikuti kesiapan nyata (font + 3D), minimal tampil sebentar
function revealPage() {
  root.classList.add('ready')
  document.querySelectorAll('.hero, .hero [data-split]').forEach((e) => e.classList.add('in'))
  try { sessionStorage.setItem('jeli-seen', '1') } catch {}
}

if (skipLoader) {
  loader?.classList.add('gone')
  glReady.finally(revealPage)
  if (!glDone) setTimeout(revealPage, 1500)
} else {
  const t0 = performance.now()
  let fontsDone = false
  document.fonts?.ready.then(() => { fontsDone = true })
  if (!document.fonts) fontsDone = true
  let shown = 0, finished = false
  const tick = (now) => {
    const el = now - t0
    const target = Math.min(100, (fontsDone ? 35 : 10) + (glDone ? 55 : 0) + Math.min(10, el / 100))
    shown += (target - shown) * 0.12 + 0.2
    const v = Math.min(100, Math.round(shown))
    countEl.textContent = String(v).padStart(3, '0')
    barEl.style.transform = `scaleX(${v / 100})`
    const ready = fontsDone && glDone && el > 1000
    if ((ready && v >= 100) || el > 4000) {
      if (finished) return
      finished = true
      countEl.textContent = '100'
      barEl.style.transform = 'scaleX(1)'
      loader.classList.add('done')
      setTimeout(revealPage, 450)
      setTimeout(() => loader.classList.add('gone'), 1200)
      return
    }
    requestAnimationFrame(tick)
  }
  requestAnimationFrame(tick)
}

// tombol kembali atau muat ulang: Lenis harus tahu tata letak berubah
addEventListener('load', () => lenis?.resize?.())

// klik di hero membuat Jeli melompat
document.getElementById('hero')?.addEventListener('pointerdown', (e) => {
  if (e.target.closest('a, button')) return
  ctl?.hop()
})
