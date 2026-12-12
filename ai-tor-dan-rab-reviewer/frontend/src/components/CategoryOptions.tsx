import { categoryDisplayCode } from '../api/categories'
import type { Category } from '../api/reviewRequests'
import { useCategories, type CategorySnapshot } from '../hooks/useCategories'

/**
 * Pilihan dengan nomor dan nama dari katalog kategori.
 * `activeOnly`: kategori nonaktif tidak bisa diklaim di pengajuan baru; `keep` tetap tampil
 * (kategori lama sebuah revisi). Tanpa `activeOnly`, kategori nonaktif diberi tanda.
 * `snapshot`: nomor dan nama saat pengajuan dikirim (urutan pilihan mengikuti nomor itu).
 */
export default function CategoryOptions({ activeOnly = false, keep, snapshot }: { activeOnly?: boolean; keep?: Category; snapshot?: CategorySnapshot }) {
  const rows = useCategories()
  const number = (code: Category) => Number(snapshot?.[code]?.display_code.slice(1) ?? Infinity)
  const shown = rows.filter((row) => !activeOnly || row.is_active || row.code === keep)
  const ordered = snapshot ? [...shown].sort((a, b) => number(a.code) - number(b.code)) : shown
  return ordered.map((row) => {
    const frozen = snapshot?.[row.code]
    return (
      <option key={row.code} value={row.code}>
        {frozen ? frozen.display_code : categoryDisplayCode(row)} – {frozen ? frozen.name : row.name}{row.is_active ? '' : ' (nonaktif)'}
      </option>
    )
  })
}
