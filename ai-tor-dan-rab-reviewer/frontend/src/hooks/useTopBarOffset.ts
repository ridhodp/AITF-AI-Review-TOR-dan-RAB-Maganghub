import { useEffect } from 'react'

/** Tinggi bilah atas bila ia menempel di layar (layar lebar); di layar sempit bilah ikut tergulir, jadi 0. */
export function topBarOffset(): number {
  const bar = document.querySelector<HTMLElement>('.bilah-atas')
  if (!bar || getComputedStyle(bar).position !== 'sticky') return 0
  return Math.round(bar.getBoundingClientRect().height)
}

/**
 * `--atas-bilah`: tinggi bilah atas yang menempel. Elemen yang menempel di bawahnya (judul kolom tabel lewat
 * `--atas-tabel`, kepala halaman Verifikasi) memakai nilai ini. Diukur hanya saat ukuran bilah atau jendela berubah.
 */
export function useTopBarOffset(): void {
  useEffect(() => {
    const update = () => document.documentElement.style.setProperty('--atas-bilah', `${topBarOffset()}px`)
    update()
    window.addEventListener('resize', update)
    const bar = document.querySelector('.bilah-atas')
    const observer = typeof ResizeObserver === 'undefined' || !bar ? null : new ResizeObserver(update)
    if (bar) observer?.observe(bar)
    return () => {
      window.removeEventListener('resize', update)
      observer?.disconnect()
    }
  }, [])
}
