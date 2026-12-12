import type { AxiosResponse } from 'axios'

/** Ukuran halaman bawaan daftar backend (kontrak §1). */
export const PAGE = 50

/** Satu halaman daftar beserta total dari header `X-Total-Count` (null bila backend tidak mengirimnya). */
export function withTotal<T>(response: AxiosResponse<T[]>): { rows: T[]; total: number | null } {
  const total = Number(response.headers?.['x-total-count'])
  return { rows: response.data, total: Number.isFinite(total) ? total : null }
}

/** Pilihan "Baris per halaman"; backend menerima limit sampai 200. */
export const PAGE_SIZES = [10, 20, 50, 100] as const

/** Halaman pertama, terakhir, dan yang bersebelahan dengan halaman aktif; celah diganti "…". */
export function pageNumbers(current: number, count: number): (number | '…')[] {
  const pages = [...new Set([1, current - 1, current, current + 1, count])].filter((page) => page >= 1 && page <= count).sort((a, b) => a - b)
  return pages.flatMap((page, index) => (index && page - pages[index - 1] > 1 ? ['…' as const, page] : [page]))
}
