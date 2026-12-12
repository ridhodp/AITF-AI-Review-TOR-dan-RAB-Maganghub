// Bagian "Cara kerja": bagian lengket (sticky) dengan empat langkah. Kemajuan guliran menentukan langkah aktif,
// yang mengubah daftar, dokumen contoh, dan (lewat event) pose Jeli.
const STEPS = 4

export function initStory() {
  const sec = document.getElementById('cara-kerja')
  const doc = document.getElementById('doc')
  const items = [...document.querySelectorAll('#steps li')]
  if (!sec || !doc) return
  let cur = -1
  const set = (i) => {
    if (i === cur) return
    cur = i
    items.forEach((li, k) => li.classList.toggle('on', k === i))
    doc.dataset.step = String(i)
    document.dispatchEvent(new CustomEvent('story-step', { detail: i }))
  }
  let ticking = false
  const update = () => {
    ticking = false
    const r = sec.getBoundingClientRect()
    const total = r.height - innerHeight
    // di layar sempit bagian ini tidak lengket: semua langkah terlihat dan dokumen menampilkan hasil akhir
    if (total < 40 || getComputedStyle(sec.firstElementChild).position !== 'sticky') { set(STEPS - 1); return }
    const p = Math.min(0.999, Math.max(0, -r.top / total))
    set(Math.min(STEPS - 1, Math.floor(p * STEPS)))
  }
  addEventListener('scroll', () => { if (!ticking) { ticking = true; requestAnimationFrame(update) } }, { passive: true })
  addEventListener('resize', update)
  update()
}
