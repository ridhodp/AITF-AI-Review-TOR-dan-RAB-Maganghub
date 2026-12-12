import { useState } from 'react'

type Values = Record<string, string>

/**
 * Isian panel filter sebagai draf: daftar baru berubah setelah "Terapkan" (lihat `FilterPanel`).
 * `applied` adalah filter yang sedang berlaku (state halaman atau parameter URL); bila berubah dari luar
 * (mis. "Hapus filter", ganti tahun), draf ikut menyesuaikan.
 */
export function useFilterDraft<T extends Values>(applied: T) {
  const key = JSON.stringify(applied)
  const [draft, setDraft] = useState<T>(applied)
  const [seen, setSeen] = useState(key)
  if (seen !== key) {
    setSeen(key)
    setDraft(applied)
  }
  const changed = (Object.keys(applied) as (keyof T)[]).some((name) => draft[name] !== applied[name])
  return {
    draft,
    changed,
    set: (patch: Partial<T>) => setDraft((current) => ({ ...current, ...patch })),
    reset: (values: T) => setDraft(values),
  }
}
