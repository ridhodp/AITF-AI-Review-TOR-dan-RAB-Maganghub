import { useState } from 'react'

export type Layout = 'daftar' | 'tabel'

const LAYOUT_KEY = 'hasil-tampilan'

function readLayout(): Layout {
  try {
    return localStorage.getItem(LAYOUT_KEY) === 'daftar' ? 'daftar' : 'tabel'
  } catch {
    return 'tabel'
  }
}

/** Tampilan hasil reviu Satker (Tabel bawaan, atau Daftar + dokumen), diingat browser terpisah dari pilihan ROCAN. */
export function useResultLayout(): [Layout, (next: Layout) => void] {
  const [layout, setLayoutState] = useState<Layout>(readLayout)
  function setLayout(next: Layout) {
    setLayoutState(next)
    try {
      localStorage.setItem(LAYOUT_KEY, next)
    } catch {
      // Penyimpanan tidak tersedia: pilihan berlaku sampai halaman ditutup.
    }
  }
  return [layout, setLayout]
}
