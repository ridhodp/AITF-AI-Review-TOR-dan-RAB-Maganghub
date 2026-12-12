// Aturan penilaian ROCAN per item, tanpa React: dipakai komponen item, rekap, dan bilah simpan.
import { ERROR_STATUS, RESULT_STATUSES, ROCAN_STATUSES, type ItemEdit, type ResultItem, type ResultStatus, type RocanStatus } from '../../api/results'

/** Perubahan satu item yang belum disimpan. */
export type Draft = Omit<ItemEdit, 'item_id'>
export type Drafts = Record<string, Draft>

/** Penilaian yang dipilih ROCAN sendiri: draf bila ada, selain itu yang tersimpan. `null` = belum dipilih ROCAN. */
export function assessmentOf(item: ResultItem, draft?: Draft): RocanStatus | null {
  if (draft?.status) return draft.status
  return item.checked ? (item.status as RocanStatus) : null
}

/** Hasil AI sebagai penilaian awal; `null` bila AI gagal menilai item itu (atau tidak ada hasil AI). */
export function aiDefault(ai: ResultItem | undefined): RocanStatus | null {
  return (ROCAN_STATUSES as readonly (string | null | undefined)[]).includes(ai?.status) ? (ai!.status as RocanStatus) : null
}

/**
 * Penilaian yang tampil dan berlaku saat finalisasi: pilihan ROCAN, atau hasil AI bila ROCAN belum mengubahnya.
 * `null` hanya untuk item yang gagal dinilai AI dan belum dinilai ROCAN.
 */
export function shownAssessment(item: ResultItem, ai: ResultItem | undefined, draft?: Draft): RocanStatus | null {
  return assessmentOf(item, draft) ?? aiDefault(ai)
}

/** Asal penilaian yang tampil, untuk tanda di setiap item. */
export type AssessmentSource = 'rocan' | 'ai' | 'none'

export function assessmentSource(item: ResultItem, ai: ResultItem | undefined, draft?: Draft): AssessmentSource {
  return assessmentOf(item, draft) ? 'rocan' : aiDefault(ai) ? 'ai' : 'none'
}

/** Penilaian yang tampil berbeda dari hasil AI (item ditandai kuning). Item yang gagal dinilai AI tidak dibandingkan. */
export function differsFromAi(item: ResultItem, ai: ResultItem | undefined, draft?: Draft): boolean {
  const aiStatus = aiDefault(ai)
  const assessment = shownAssessment(item, ai, draft)
  return !!aiStatus && !!assessment && assessment !== aiStatus
}

export function noteOf(item: ResultItem, draft?: Draft): string {
  return draft?.rocan_note ?? item.rocan_note ?? ''
}

/** Catatan wajib bila ROCAN tidak setuju dengan AI (bukan untuk item yang gagal dinilai AI). */
export function needsNote(item: ResultItem, ai: ResultItem | undefined, draft?: Draft): boolean {
  const assessment = assessmentOf(item, draft)
  return !!assessment && !!ai?.status && ai.status !== ERROR_STATUS && assessment !== ai.status && !noteOf(item, draft).trim()
}

/** Terapkan perubahan ke draf satu item; nilai yang kembali sama dengan data tersimpan bukan perubahan. */
export function applyEdit(previous: Drafts, item: ResultItem, patch: Draft): Drafts {
  const next: Draft = { ...previous[item.item_id], ...patch }
  if (next.status !== undefined && item.checked && next.status === item.status) delete next.status
  if (next.rocan_note !== undefined && next.rocan_note === (item.rocan_note ?? '')) delete next.rocan_note
  const rest = { ...previous }
  delete rest[item.item_id]
  return next.status !== undefined || next.rocan_note !== undefined ? { ...rest, [item.item_id]: next } : rest
}

/** Jumlah per status; status tanpa nilai tidak dihitung. */
export function tally(statuses: (ResultStatus | null | undefined)[]): Record<ResultStatus, number> {
  const counts = Object.fromEntries(RESULT_STATUSES.map((status) => [status, 0])) as Record<ResultStatus, number>
  for (const status of statuses) if (status) counts[status] += 1
  return counts
}

/** Id elemen item di daftar maupun tabel, untuk melompat dari ringkasan item gagal. */
export const itemAnchor = (itemId: string) => `butir-${itemId}`
