import type { Category } from '../api/reviewRequests'
import { useCategory } from '../hooks/useCategories'

/** Deskripsi kategori dari halaman Kategori, agar arti kategori terbaca tanpa membuka halaman lain. */
export default function CategoryDescription({ code, placeholder }: { code?: Category | ''; placeholder?: string }) {
  const description = useCategory(code)?.description?.trim()
  if (!description) return placeholder ? <p className="kategori-deskripsi redup">{placeholder}</p> : null
  return <p className="kategori-deskripsi">{description}</p>
}
