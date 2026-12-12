// Mencari kutipan bukti di teks satu halaman PDF, untuk disorot di penampil. Halaman bukti selalu dari backend
// (hasil ekstraksi); di sini hanya ditentukan apa yang disorot di halaman itu.
//
// Hanya kecocokan yang isinya benar-benar sama dengan kutipan; tingkat 2 hanya dicoba bila tingkat 1 gagal:
//   1. persis: huruf besar/kecil dan spasi ganda diabaikan;
//   2. huruf dan angka saja: spasi dan tanda baca diabaikan (kata terpecah "Komuni"+"kasi", pemenggalan "pelak-sanaan",
//      tanda kutip/strip berbeda, pemisah sel tabel "|"). Bukti berlabel: nilai tepat sesudah labelnya, sependek apa pun.
// Tidak ditemukan: tidak ada yang disorot. Potongan sebagian kutipan, label saja, atau nilai yang kebetulan sama di
// tempat lain sengaja tidak dipakai: sorotan seperti itu sering menunjuk tempat yang salah.

const normalize = (text: string) => text.toLowerCase().replace(/\s+/g, ' ').trim()
/** Hanya huruf dan angka (semua aksara), huruf kecil. */
const compact = (text: string) => text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '')
const withoutEllipsis = (text: string) => text.replace(/[…]+\s*$|\.{3}\s*$/, '')

/** Panjang awal kutipan yang dicari: cukup khas, dan tahan terhadap kutipan yang dipotong pipeline. */
const PROBE = 60
/** Kutipan tanpa label lebih pendek dari ini terlalu umum untuk ditunjuk. */
const MIN_QUOTE = 4
/** Label lebih pendek dari ini tidak dipakai (terlalu umum, mis. "I/I"). */
const MIN_LABEL = 4
/** Nilai berlabel dicari paling jauh sejauh ini (huruf dan angka) sesudah labelnya: isian ada di samping atau di bawah label. */
const NEAR_LABEL = 80
export type QuoteLevel = 1 | 2
export type QuoteMatch = { items: number[]; level: QuoteLevel }

type Index = { text: string; spans: { start: number; end: number }[] }

/** Teks halaman dalam satu bentuk (dinormalkan atau ringkas) beserta letak setiap potongan pdf.js di dalamnya. */
function indexOf(items: { str: string }[], form: (text: string) => string, separator: string): Index {
  let text = ''
  const spans: Index['spans'] = []
  for (const item of items) {
    const part = form(item.str)
    if (text && part) text += separator
    const start = text.length
    text += part
    spans.push({ start, end: text.length })
  }
  return { text, spans }
}

const covering = ({ spans }: Index, start: number, end: number) =>
  spans.flatMap((span, index) => (span.end > start && span.start < end && span.end > span.start ? [index] : []))

/** Posisi ``wanted`` di ``text``: kemunculan pertama sesudah ``after`` bila ada, selain itu kemunculan pertama. */
function locate(text: string, wanted: string, after: number): number {
  const fromLabel = after >= 0 ? text.indexOf(wanted, after) : -1
  return fromLabel >= 0 ? fromLabel : text.indexOf(wanted)
}

/**
 * Letak label bukti di teks ringkas: label lengkap dulu, lalu dipendekkan dari belakang per kata (minimal ``MIN_LABEL``
 * huruf). Nama isian checklist ("Volume Rincian Output") sering ditulis lebih pendek di dokumen ("Volume/Target").
 * Untuk setiap bentuk label, semua kemunculannya berurutan.
 */
function labelPositions(text: string, anchor: string | null | undefined): { at: number; length: number }[] {
  const words = (anchor ?? '').split(/\s+/).filter(Boolean)
  const found: { at: number; length: number }[] = []
  for (let count = words.length; count >= 1; count -= 1) {
    const label = compact(words.slice(0, count).join(' '))
    if (label.length < MIN_LABEL) continue
    for (let at = text.indexOf(label); at >= 0; at = text.indexOf(label, at + 1)) found.push({ at, length: label.length })
  }
  return found
}

/**
 * Kutipan di potongan teks satu halaman (urutan pdf.js `getTextContent().items`): indeks potongan yang disorot dan
 * tingkat kecocokannya, atau ``null`` bila tidak ditemukan.
 * ``anchor``: label bukti (mis. "Volume"); bila ada di halaman, kutipan dicari sesudahnya, dan nilai pendek (mis. "1")
 * hanya dianggap cocok tepat sesudah label itu.
 */
export function findQuote(items: { str: string }[], quote?: string | null, anchor?: string | null): QuoteMatch | null {
  const cleanQuote = withoutEllipsis(quote ?? '')
  const spaced = indexOf(items, normalize, ' ')
  const tight = indexOf(items, compact, '')
  const labels = labelPositions(tight.text, anchor)
  const labelAt = labels.length ? labels[0].at : -1
  const wantedTight = compact(cleanQuote)

  // 1. Persis.
  const wanted = normalize(cleanQuote).slice(0, PROBE)
  if (wanted.length >= MIN_QUOTE) {
    const spacedLabel = normalize(anchor ?? '').length >= MIN_LABEL ? spaced.text.indexOf(normalize(anchor ?? '')) : -1
    const at = locate(spaced.text, wanted, spacedLabel)
    if (at >= 0) {
      const end = at + Math.min(normalize(cleanQuote).length, spaced.text.length - at)
      return { items: covering(spaced, at, end), level: 1 }
    }
  }

  // 2a. Bukti berlabel: nilai (sependek apa pun) tepat sesudah label; label dan nilainya disorot bersama. Dari semua
  // kemunculan label, yang nilainya paling dekat (label di daftar isi tidak menang atas isian sebenarnya).
  if (wantedTight) {
    let best: { at: number; end: number; gap: number } | null = null
    for (const { at, length } of labels) {
      const from = at + length
      const gap = tight.text.slice(from, from + NEAR_LABEL).indexOf(wantedTight)
      if (gap >= 0 && (!best || gap < best.gap)) best = { at, end: from + gap + wantedTight.length, gap }
    }
    if (best) return { items: covering(tight, best.at, best.end), level: 2 }
  }

  // 2b. Huruf dan angka saja: kutipan utuh, atau awalnya bila kutipan dipotong.
  if (wantedTight.length >= MIN_QUOTE) {
    for (const probe of [wantedTight, wantedTight.slice(0, PROBE)]) {
      const at = locate(tight.text, probe, labelAt)
      if (at >= 0) return { items: covering(tight, at, at + probe.length), level: 2 }
    }
  }

  return null
}

/** Indeks potongan teks yang disorot (lihat ``findQuote``); kosong bila tidak ditemukan. */
export function findQuoteItems(items: { str: string }[], quote?: string | null, anchor?: string | null): number[] {
  return findQuote(items, quote, anchor)?.items ?? []
}
