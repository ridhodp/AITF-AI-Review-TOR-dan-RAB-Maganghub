// Bentuk tampilan kutipan bukti.

/**
 * Kutipan berupa daftar bernomor yang dilebur jadi satu baris oleh ekstraksi ("1. A 2. B 3. C"): butir-butirnya, bila
 * kutipan diawali nomor 1 dan nomor berikutnya berurutan; selain itu ``null``.
 */
export function numberedItems(quote: string): string[] | null {
  const marks = [...quote.matchAll(/(?:^|\s)(\d{1,2})[.)]\s+/g)]
  const sequence: RegExpMatchArray[] = []
  for (const mark of marks) if (Number(mark[1]) === sequence.length + 1) sequence.push(mark)
  if (!sequence.length || (sequence[0].index ?? 0) > 0) return null
  return sequence.map((mark, index) => {
    const start = (mark.index ?? 0) + mark[0].length
    const end = index + 1 < sequence.length ? sequence[index + 1].index ?? quote.length : quote.length
    return quote.slice(start, end).trim()
  })
}

export type QuoteTable = { headers: string[]; rows: string[][] }

const SEPARATOR_ROW = /\|(?:\s*:?-{3,}:?\s*\|)+/

/**
 * Kutipan berupa tabel markdown, termasuk yang barisnya sudah dilebur jadi satu baris oleh model
 * ("| No | Kegiatan | | --- | --- | | 1 | Rapat |"): kepala dan baris tabelnya. Jumlah kolom diambil dari baris pemisah
 * ``| --- | --- |``; tanpa baris pemisah, atau bila jumlah sel tidak pas dengan jumlah kolom, ``null`` (tampil sebagai teks).
 */
export function markdownTable(quote: string): QuoteTable | null {
  const separator = quote.match(SEPARATOR_ROW)
  if (!separator || separator.index === undefined) return null
  const columns = (separator[0].match(/-{3,}/g) ?? []).length
  const header = cells(quote.slice(0, separator.index))
  const body = cells(quote.slice(separator.index + separator[0].length))
  if (header.length !== columns || !body.length) return null
  // Tiap baris: N sel, lalu satu "sel" kosong di antara "|" penutup baris dan "|" pembuka baris berikutnya.
  // Pada kutipan yang barisnya utuh, pemisah barisnya adalah baris baru, jadi sel pemisah itu berisi baris baru saja.
  const rows: string[][] = []
  for (let start = 0; start < body.length; start += columns + 1) {
    const row = body.slice(start, start + columns)
    const gap = body[start + columns]
    if (row.length !== columns || (gap !== undefined && gap.trim() !== '')) return null
    rows.push(row.map((cell) => cell.trim()))
  }
  return { headers: header.map((cell) => cell.trim()), rows }
}

/** Sel di antara tanda "|" pertama dan terakhir; spasi di tepi teks diabaikan. */
function cells(text: string): string[] {
  const trimmed = text.trim()
  if (!trimmed.startsWith('|') || !trimmed.endsWith('|') || trimmed.length < 2) return []
  return trimmed.slice(1, -1).split('|')
}
