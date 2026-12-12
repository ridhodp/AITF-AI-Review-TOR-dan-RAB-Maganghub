import { useQuery } from '@tanstack/react-query'
import { create } from 'zustand'
import { createJSONStorage, persist } from 'zustand/middleware'
import { getFiscalYears } from '../api/masterData'
import { useAuth } from './useAuth'

/** Pilihan "Semua tahun" di bilah atas. */
export const ALL_YEARS = 'semua'
export type YearChoice = number | typeof ALL_YEARS

type YearState = { year: YearChoice | null; setYear: (year: YearChoice) => void }

/** Tahun anggaran yang dipilih di bilah atas; berlaku untuk Dashboard, Pengajuan, Ajukan reviu, dan Master RO. */
export const useYearStore = create<YearState>()(
  persist((set) => ({ year: null, setYear: (year) => set({ year }) }), {
    name: 'tahun-anggaran',
    storage: createJSONStorage(() => sessionStorage),
  }),
)

export const FISCAL_YEARS_KEY = ['master-data', 'years']

/**
 * Tahun anggaran aktif (seperti AIREN): pilihan tersimpan bila masih ada di daftar, selain itu tahun terbaru yang punya
 * baris aktif. `year` kosong bila "Semua tahun" dipilih (`all`), selama daftar dimuat, atau bila belum ada tahun sama
 * sekali; daftar lalu tidak disaring per tahun.
 *
 * ROCAN juga melihat tahun yang semua barisnya masih tersembunyi (`hidden`), mis. data tahun depan yang baru diimpor,
 * agar bisa dibuka dan diaktifkan di halaman Master RO. Satker hanya melihat tahun yang bisa diajukan.
 * ROCAN juga mendapat satu tahun berikutnya yang belum punya baris (`upcoming`), agar baris Master RO tahun baru bisa
 * ditambahkan; tahun itu tidak pernah dipilih otomatis.
 */
export function useFiscalYear() {
  const isRocan = useAuth((state) => state.user?.role) === 'rocan'
  const years = useQuery({ queryKey: [...FISCAL_YEARS_KEY, isRocan], queryFn: () => getFiscalYears(isRocan), retry: false })
  const stored = useYearStore((state) => state.year)
  const setYear = useYearStore((state) => state.setYear)
  const rows = [...(years.data ?? [])].sort((a, b) => b.fiscal_year - a.fiscal_year)
  const existing = [...new Set(rows.map((item) => item.fiscal_year))]
  const upcoming = isRocan && years.isSuccess ? Math.max(new Date().getFullYear(), ...existing) + 1 : undefined
  const options = upcoming !== undefined ? [upcoming, ...existing] : existing
  const hidden = new Set(rows.filter((item) => item.active_row_count === 0).map((item) => item.fiscal_year))
  const all = stored === ALL_YEARS && options.length > 0
  const fallback = existing.find((option) => !hidden.has(option)) ?? existing[0] ?? upcoming
  const year = all ? undefined : typeof stored === 'number' && options.includes(stored) ? stored : fallback
  // Selesai menentukan tahun: daftar berhasil dimuat, atau gagal (lalu tidak disaring).
  const settled = years.isSuccess || years.isError
  return { year, all, options, existing, hidden, upcoming, setYear, settled, query: years }
}
