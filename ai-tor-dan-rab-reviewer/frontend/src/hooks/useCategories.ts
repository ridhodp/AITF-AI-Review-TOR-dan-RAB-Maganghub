import { useQuery } from '@tanstack/react-query'
import { categoryDisplayCode, listCategories, type CategoryRow } from '../api/categories'
import { CATEGORIES, CATEGORY_LABEL, type Category } from '../api/reviewRequests'

export const CATEGORY_QUERY_KEY = ['categories']

/** Nama awal (PRD) dipakai selama daftar dimuat atau bila gagal dimuat; backend tetap menolak kategori nonaktif. */
const FALLBACK: CategoryRow[] = CATEGORIES.map((code) => ({
  code, name: CATEGORY_LABEL[code] ?? code, description: '', is_active: true, updated_at: '',
}))

/** Catalog in the order returned by the API. */
export function useCategories(): CategoryRow[] {
  const { data } = useQuery({ queryKey: CATEGORY_QUERY_KEY, queryFn: listCategories, staleTime: 5 * 60_000 })
  const rows = Array.isArray(data) ? data.filter((row) => /^K[1-9][0-9]*$/.test(row?.code) && typeof row.name === 'string') : []
  return rows.length ? rows : FALLBACK
}

/**
 * Nomor dan nama kategori sebuah pengajuan saat dikirim (`ReviewRequest.category_snapshot`). Bila diberikan, nomor dan
 * nama di sana dipakai (pengajuan lama tetap tampil apa adanya setelah urutan atau nama kategori diubah); kode yang
 * tidak ada di sana (kategori yang dibuat kemudian) memakai katalog terbaru.
 */
export type CategorySnapshot = Partial<Record<string, { display_code: string; name: string }>>

function lookup(rows: CategoryRow[], code: Category, snapshot?: CategorySnapshot): { display: Category; name?: string } {
  const frozen = snapshot?.[code]
  if (frozen) return { display: frozen.display_code as Category, name: frozen.name }
  const row = rows.find((item) => item.code === code)
  return row ? { display: categoryDisplayCode(row), name: row.name } : { display: code }
}

/** Nomor tampilan sebuah kode tersimpan (mis. K4 cadangan tampil K5 setelah kategori baru ditambah). */
export function useCategoryCode(): (code: Category, snapshot?: CategorySnapshot) => Category {
  const rows = useCategories()
  return (code, snapshot) => lookup(rows, code, snapshot).display
}

/** Nama kategori; `undefined` bila kode tidak dikenal. */
export function useCategoryName(): (code: Category, snapshot?: CategorySnapshot) => string | undefined {
  const rows = useCategories()
  return (code, snapshot) => lookup(rows, code, snapshot).name
}

/** "K2 – RO Prioritas Strategis" dengan nomor tampilan dan nama terbaru, atau yang dibekukan di `snapshot`. */
export function useCategoryLabel(): (code: Category, snapshot?: CategorySnapshot) => string {
  const rows = useCategories()
  return (code, snapshot) => {
    const { display, name } = lookup(rows, code, snapshot)
    return name ? `${display} – ${name}` : code
  }
}

/** Satu kategori dengan deskripsi terbaru; `undefined` bila kode kosong. */
export function useCategory(code?: Category | ''): CategoryRow | undefined {
  const rows = useCategories()
  return code ? rows.find((row) => row.code === code) : undefined
}
