// Mengatur di mana Jeli berdiri dan apa yang ia lakukan selagi halaman digulir.
// Tiap bagian ber-atribut data-stage punya "keadaan"; antar bagian keadaannya dicampur supaya Jeli berpindah mulus.
// Koordinat layar memakai NDC: x -1..1 (kiri ke kanan), feet = posisi telapak kaki (-1 bawah, 1 atas).
const DESK = {
  hero: { x: 0, feet: -0.86, scale: 0.93, rotY: 0, shadow: 1, pose: 'idle', look: [0, 0] },
  manifesto: { x: 0.86, feet: -0.8, scale: 0.6, rotY: -0.4, shadow: 0, pose: 'idle', look: [-0.8, 0.1] },
  story: { x: 0.78, feet: -0.7, scale: 0.72, rotY: -0.55, shadow: 0, pose: 'idle', look: [-0.9, 0] },
  fitur: { x: 1.03, feet: -0.82, scale: 0.62, rotY: -0.7, shadow: 0, pose: 'idle', look: [-0.8, 0.1] },
  hasil: { x: -1.08, feet: -0.82, scale: 0.6, rotY: 0.7, shadow: 0, pose: 'idle', look: [0.8, 0.1] },
  kendali: { x: 1.03, feet: -0.82, scale: 0.62, rotY: -0.7, shadow: 0, pose: 'idle', look: [-0.8, 0.1] },
  cta: { x: 0.56, feet: -0.93, scale: 0.98, rotY: -0.1, shadow: 1, pose: 'cheer', look: [-0.3, 0] },
}
// Ponsel: Jeli hanya tampil di hero dan penutup, supaya tidak menutupi teks.
const MOB = {
  ...Object.fromEntries(Object.keys(DESK).map((k) => [k, { ...DESK[k], scale: 0, shadow: 0 }])),
  hero: { x: 0, feet: -0.5, scale: 0.64, rotY: 0, shadow: 1, pose: 'idle', look: [0, 0] },
  cta: { x: 0.68, feet: -0.96, scale: 0.4, rotY: -0.2, shadow: 1, pose: 'cheer', look: [-0.4, 0] },
}
// Pose per langkah pada bagian "Cara kerja"
const STEP_POSE = ['idle', 'inspect', 'idle', 'cheer']

const smooth = (t) => t * t * (3 - 2 * t)
const mix = (a, b, t) => a + (b - a) * t

export function initStage(ctl) {
  const els = [...document.querySelectorAll('[data-stage]')]
  let tops = [], bottoms = []
  let step = 0
  const measure = () => {
    tops = els.map((e) => e.getBoundingClientRect().top + scrollY)
    bottoms = els.map((e) => e.getBoundingClientRect().bottom + scrollY)
  }
  const stateOf = (el) => {
    const table = innerWidth / innerHeight < 0.85 || innerWidth < 760 ? MOB : DESK
    return table[el.dataset.stage] || table.hero
  }

  let ticking = false
  function update() {
    ticking = false
    if (!els.length) return
    const c = scrollY + innerHeight * 0.55
    let i = 0
    for (let k = 0; k < els.length; k++) if (tops[k] <= c) i = k
    const A = stateOf(els[i])
    const next = els[i + 1]
    const T = innerHeight * 0.5
    let t = 0
    if (next && c > bottoms[i] - T) t = smooth(Math.min(1, (c - (bottoms[i] - T)) / T))
    const B = next ? stateOf(next) : A
    const near = t > 0.5 ? B : A
    const sec = (t > 0.5 ? els[i + 1] : els[i]).dataset.stage
    // Penutup adalah bagian terakhir. Saat footer naik ke layar, kaki Jeli ditambatkan ke tepi bawah penutup
    // (diangkat tanpa jeda) supaya Jeli berdiri di atas footer dan tidak pernah melewati teks di dalamnya.
    const lastBottom = els[els.length - 1].getBoundingClientRect().bottom
    const shift = Math.max(0, innerHeight - lastBottom) // tinggi footer yang sudah terlihat (px)
    // + celah kecil yang naik halus bersama munculnya footer, agar kaki dan bayangan tidak menyentuh tepinya
    const lift = shift > 0 ? (2 * shift) / innerHeight + 0.07 * Math.min(1, shift / 100) : 0
    ctl.setLayout({
      lift,
      x: mix(A.x, B.x, t), feet: mix(A.feet, B.feet, t), scale: mix(A.scale, B.scale, t), rotY: mix(A.rotY, B.rotY, t),
      shadow: mix(A.shadow, B.shadow, t), look: near.look,
    })
    ctl.setPose(sec === 'story' ? STEP_POSE[step] : near.pose)
  }
  const kick = () => { if (!ticking) { ticking = true; requestAnimationFrame(update) } }
  const remeasure = () => { measure(); update() }

  addEventListener('scroll', kick, { passive: true })
  addEventListener('resize', remeasure)
  document.addEventListener('story-step', (e) => { step = e.detail; if (step === 2 || step === 3) ctl.hop(); update() })
  // tata letak halaman bisa bergeser setelah font dan gambar selesai dimuat
  new ResizeObserver(remeasure).observe(document.body)
  measure()
  update()
  return { update: remeasure }
}

// Posisi awal untuk gambar cadangan dan pengujian
export const HERO_STATE = DESK.hero
