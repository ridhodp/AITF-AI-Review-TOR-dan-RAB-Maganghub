// Interaksi antarmuka: pecah teks, muncul saat digulir, manifesto, penghitung, header, menu, kursor, dan guliran halus.
import Lenis from 'lenis'

export const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches
const fine = matchMedia('(pointer: fine)').matches

/* ---------- pecah teks menjadi kata atau huruf (tahan <br>) ---------- */
export function initSplit() {
  document.querySelectorAll('[data-split]').forEach((el) => {
    const mode = el.dataset.split
    let n = 0
    const wrap = (txt) => {
      const frag = document.createDocumentFragment()
      txt.split(/(\s+)/).forEach((part) => {
        if (!part) return
        if (/^\s+$/.test(part)) { frag.append(' '); return }
        const parts = mode === 'chars' ? [...part] : [part]
        const word = document.createElement('span')
        word.className = 'sw'
        word.style.whiteSpace = 'nowrap'
        parts.forEach((ch) => {
          const w = document.createElement('span'); w.className = 'w'
          const i = document.createElement('span'); i.className = 'wi'; i.textContent = ch
          i.style.setProperty('--i', String(n++))
          w.append(i); word.append(w)
        })
        frag.append(word)
      })
      return frag
    }
    const label = el.textContent.replace(/\s+/g, ' ').trim()
    el.setAttribute('aria-label', label)
    ;[...el.childNodes].forEach((node) => {
      if (node.nodeType === 3) { const f = wrap(node.textContent); node.replaceWith(f) }
    })
    el.querySelectorAll('.sw, .w, .wi').forEach((s) => s.setAttribute('aria-hidden', 'true'))
  })
}

/* ---------- muncul saat digulir (sekali) ---------- */
export function initReveal() {
  const targets = [...document.querySelectorAll('.rv, [data-split], .hero, .cta')]
  if (reduce || !('IntersectionObserver' in window)) { targets.forEach((t) => t.classList.add('in')); return }
  // jeda bertingkat untuk saudara .rv dalam satu induk
  document.querySelectorAll('.bento, .rule-list').forEach((p) => [...p.children].forEach((c, i) => c.style.setProperty('--d', `${i * 70}ms`)))
  const io = new IntersectionObserver((es) => {
    es.forEach((e) => { if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target) } })
  }, { threshold: 0.12, rootMargin: '0px 0px -6% 0px' })
  targets.forEach((t) => { if (!t.closest('.hero')) io.observe(t) }) // isi hero menunggu loader selesai (lihat main.js)
}

/* ---------- manifesto: kata menyala mengikuti guliran ---------- */
export function initScrub() {
  const el = document.querySelector('[data-scrub]')
  if (!el) return
  const words = el.textContent.trim().split(/\s+/)
  el.setAttribute('aria-label', words.join(' '))
  el.textContent = ''
  const spans = words.map((w, i) => {
    const s = document.createElement('span')
    s.className = 'mw' + (/bukti/i.test(w) ? ' mark' : '')
    s.setAttribute('aria-hidden', 'true')
    s.textContent = w
    el.append(s, i < words.length - 1 ? ' ' : '')
    return s
  })
  if (reduce) { spans.forEach((s) => s.classList.add('on')); return }
  let ticking = false
  const update = () => {
    ticking = false
    const r = el.getBoundingClientRect()
    const vh = innerHeight
    const p = Math.min(1, Math.max(0, (vh * 0.82 - r.top) / (r.height + vh * 0.35)))
    const lit = Math.round(p * spans.length * 1.04)
    spans.forEach((s, i) => s.classList.toggle('on', i < lit))
  }
  addEventListener('scroll', () => { if (!ticking) { ticking = true; requestAnimationFrame(update) } }, { passive: true })
  addEventListener('resize', update)
  update()
}

/* ---------- penghitung angka ---------- */
export function initCounters() {
  const els = document.querySelectorAll('[data-count]')
  const fmt = (v, dec) => v.toLocaleString('id-ID', { minimumFractionDigits: dec, maximumFractionDigits: dec })
  if (reduce || !('IntersectionObserver' in window)) return
  const io = new IntersectionObserver((es) => {
    es.forEach((e) => {
      if (!e.isIntersecting) return
      io.unobserve(e.target)
      const el = e.target, to = parseFloat(el.dataset.count), dec = parseInt(el.dataset.dec || '0', 10)
      const t0 = performance.now(), dur = 1700
      const tick = (now) => {
        const t = Math.min(1, (now - t0) / dur)
        el.textContent = fmt(to * (1 - Math.pow(1 - t, 4)), dec)
        if (t < 1) requestAnimationFrame(tick)
      }
      el.textContent = fmt(0, dec)
      requestAnimationFrame(tick)
    })
  }, { threshold: 0.4 })
  els.forEach((el) => io.observe(el))
}

/* ---------- header: sembunyi saat turun, ganti warna di bagian gelap, menu ponsel ---------- */
export function initHeader() {
  const top = document.getElementById('top')
  const burger = document.getElementById('burger')
  const nav = document.getElementById('nav')
  const darks = [...document.querySelectorAll('.story, .cta')]
  let lastY = scrollY, ticking = false
  const update = () => {
    ticking = false
    const y = scrollY
    if (!top.classList.contains('menu-open')) top.classList.toggle('hide', y > lastY && y > 160)
    lastY = y
    const probe = 40
    top.classList.toggle('on-dark', top.classList.contains('menu-open') || darks.some((d) => { const r = d.getBoundingClientRect(); return r.top <= probe && r.bottom >= probe }))
  }
  addEventListener('scroll', () => { if (!ticking) { ticking = true; requestAnimationFrame(update) } }, { passive: true })
  update()

  const setMenu = (open) => {
    nav.classList.toggle('open', open)
    top.classList.toggle('menu-open', open)
    burger.setAttribute('aria-expanded', String(open))
    burger.setAttribute('aria-label', open ? 'Tutup menu' : 'Buka menu')
    document.documentElement.classList.toggle('menu-lock', open)
    update()
  }
  burger.addEventListener('click', () => setMenu(!nav.classList.contains('open')))
  nav.addEventListener('click', (e) => { if (e.target.closest('a')) setMenu(false) })
  addEventListener('keydown', (e) => { if (e.key === 'Escape' && nav.classList.contains('open')) { setMenu(false); burger.focus() } })
}

/* ---------- kursor: titik kuning yang mengikuti dengan jeda ---------- */
export function initCursor() {
  const c = document.getElementById('cursor')
  if (!c || !fine || reduce) return
  let x = -100, y = -100, cx = -100, cy = -100, raf = 0
  addEventListener('pointermove', (e) => {
    x = e.clientX; y = e.clientY
    c.classList.remove('hidden')
    if (!raf) raf = requestAnimationFrame(loop)
  }, { passive: true })
  document.addEventListener('pointerleave', () => c.classList.add('hidden'))
  document.addEventListener('pointerover', (e) => c.classList.toggle('big', !!e.target.closest('[data-cursor], a, button')))
  function loop() {
    cx += (x - cx) * 0.2; cy += (y - cy) * 0.2
    c.style.transform = `translate3d(${cx}px, ${cy}px, 0)`
    raf = Math.abs(x - cx) + Math.abs(y - cy) > 0.3 ? requestAnimationFrame(loop) : 0
  }
}

/* ---------- guliran halus (Lenis); dimatikan bila "kurangi gerakan" ---------- */
export function initScroll() {
  if (reduce) return null
  const lenis = new Lenis({ lerp: 0.1, smoothWheel: true })
  const raf = (t) => { lenis.raf(t); requestAnimationFrame(raf) }
  requestAnimationFrame(raf)
  document.querySelectorAll('a[href^="#"]').forEach((a) => {
    a.addEventListener('click', (e) => {
      const id = a.getAttribute('href')
      const target = id.length > 1 ? document.querySelector(id) : null
      if (!target) return
      e.preventDefault()
      lenis.scrollTo(target, { offset: 0, duration: 1.4 })
    })
  })
  return lenis
}
