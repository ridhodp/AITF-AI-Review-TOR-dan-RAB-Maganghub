import type { TableItem } from './api/checklistItems'

/** Hasil pemeriksaan kode butir saat diketik: sama persis (ditolak) atau mirip (peringatan). */
export type CodeClash = { kind: 'same' | 'similar'; message: string } | null

// Huruf yang di layar mirip angka: "I.A.I" mudah tertukar dengan "I.A.1", "II.B.O" dengan "II.B.0".
const LOOKALIKE: Record<string, string> = { I: '1', L: '1', O: '0' }

/** Sama dengan backend: spasi di tepi dan huruf besar/kecil diabaikan. */
const key = (code: string | null | undefined) => (code ?? '').trim().toUpperCase()

/** Beda hanya pada huruf yang tertukar dengan angka di posisi yang sama (bukan dua huruf berbeda, mis. I.I.1 dan I.L.1). */
function lookAlike(typed: string, existing: string): boolean {
  if (typed.length !== existing.length || typed === existing) return false
  return [...typed].every((char, index) => {
    const other = existing[index]
    return char === other || LOOKALIKE[char] === other || LOOKALIKE[other] === char
  })
}

/**
 * Kode yang diketik dibandingkan dengan semua item checklist (bawaan, buatan ROCAN, aktif, nonaktif).
 * ``ownId``: item yang sedang diubah, tidak dibandingkan dengan dirinya sendiri. Backend tetap menolak kode yang sama (409).
 */
export function checkCode(code: string, items: TableItem[], ownId?: string): CodeClash {
  const typed = key(code)
  const others = items.filter((entry) => entry.item_id !== ownId && key(entry.display_code))
  const same = others.find((entry) => key(entry.display_code) === typed)
  if (same) {
    const owner = same.builtin ? 'pemeriksaan bawaan' : 'item lain'
    const state = same.enabled === false ? ' (nonaktif)' : ''
    return { kind: 'same', message: `Kode ${same.display_code} sudah dipakai ${owner}${state}. Gunakan kode lain.` }
  }
  const similar = others.find((entry) => lookAlike(typed, key(entry.display_code)))
  if (similar) {
    return {
      kind: 'similar',
      message: `Kode ${code.trim()} mirip dengan ${similar.display_code} yang sudah ada. Pastikan huruf dan angkanya benar (angka 1 dan 0, bukan huruf I, l, atau O).`,
    }
  }
  return null
}
