import { useState } from 'react'
import { PAGE, PAGE_SIZES } from '../api/paging'

/** Pilihan "Baris per halaman" per daftar, diingat di browser ini saja. Penyimpanan bisa tidak tersedia. */
export function usePageSize(list: string, fallback: number = PAGE): [number, (size: number) => void] {
  const key = `baris:${list}`
  const [size, setSize] = useState(() => {
    try {
      const saved = Number(localStorage.getItem(key))
      return (PAGE_SIZES as readonly number[]).includes(saved) ? saved : fallback
    } catch {
      return fallback
    }
  })
  function choose(next: number) {
    setSize(next)
    try {
      localStorage.setItem(key, String(next))
    } catch {
      // Penyimpanan tidak tersedia (mode privat): pilihan berlaku sampai halaman ditutup.
    }
  }
  return [size, choose]
}
