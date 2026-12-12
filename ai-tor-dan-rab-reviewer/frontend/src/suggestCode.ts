import type { TableItem } from './api/checklistItems'

/**
 * Usulan kode berikutnya untuk satu kelompok: kode terakhir di kelompok itu dengan angka paling belakang dinaikkan
 * (II.B.2 menjadi II.B.3) sampai belum dipakai. Kosong bila kelompok belum punya kode yang polanya dikenali.
 */
export function suggestCode(section: string, items: Pick<TableItem, 'section' | 'display_code'>[]): string {
  const taken = new Set(items.map((entry) => (entry.display_code ?? '').trim().toLowerCase()))
  const inGroup = items.filter((entry) => entry.section?.trim() === section.trim() && entry.display_code)
  for (const entry of [...inGroup].reverse()) {
    const match = /^(.*?)(\d+)$/.exec(entry.display_code!.trim())
    if (!match) continue
    let number = Number(match[2]) + 1
    while (taken.has(`${match[1]}${number}`.toLowerCase())) number += 1
    return `${match[1]}${number}`
  }
  return ''
}
