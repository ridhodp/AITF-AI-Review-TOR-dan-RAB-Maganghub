// Bentuk mengikuti docs/api/contract.md §3.6. Hampir semua field opsional:
// hasil ditulis pipeline, dan tampilan harus tetap hidup bila ada yang kosong.
import type { Tone } from '../components/StatusMark'
import apiClient from './client'
import type { Category } from './reviewRequests'

export type ResultStatus = 'Sesuai' | 'Tidak Sesuai atau perlu revisi' | 'Terjadi Kesalahan pada proses'
export const RESULT_STATUSES: ResultStatus[] = ['Sesuai', 'Tidak Sesuai atau perlu revisi', 'Terjadi Kesalahan pada proses']
export const ERROR_STATUS: ResultStatus = 'Terjadi Kesalahan pada proses'

/** Penilaian ROCAN hanya dua; "Terjadi Kesalahan" adalah hasil proses AI, bukan penilaian manusia. */
export type RocanStatus = Exclude<ResultStatus, 'Terjadi Kesalahan pada proses'>
export const ROCAN_STATUSES: RocanStatus[] = ['Sesuai', 'Tidak Sesuai atau perlu revisi']

export type EvidenceSource = 'tor' | 'rab' | 'reference_document' | 'reference_table'

export interface Evidence {
  source: EvidenceSource
  document_id?: string | null
  page?: number | null
  block_id?: string | null
  table_id?: string | null
  reference_table_row_id?: string | null
  quote?: string | null
  /** Judul bagian TOR/RAB tempat bukti diambil. */
  section?: string | null
  /** Bukti dokumen acuan: jalur judul lengkap bila ``section`` hanya memuat tingkat terakhirnya. */
  section_path?: string | null
  /** Ringkasan satu kalimat dari model; bukan kutipan persis. */
  summary?: string | null
  /** Kotak kutipan [x0, y0, x1, y1] (satuan PDF) bila pipeline mengirimnya. */
  bbox?: number[] | null
  /** Aspek butir yang dinilai per bagian (mis. "WHEN" pada 5W+1H). */
  aspect?: string | null
  /** Bukti berupa gambar TOR (model mengutip deskripsi otomatis gambar): ditampilkan "Gambar di hal. N", tanpa kutipan. */
  figure?: boolean | null
}

/** Satu tabel di pop-up "Rincian": isi sel berupa teks; kolom "Hasil" berisi Sesuai / Tidak sesuai / Periksa manual. */
export interface DetailTableSection {
  title: string | null
  headers: string[]
  rows: string[][]
  /** Diisi bila baris dipotong (tabel sangat panjang): jumlah baris sebenarnya. */
  total_rows?: number
}

/** Tabel rincian pemeriksaan aturan Tim A untuk butir IV.B-D (BAS, SBM, biaya pendukung). */
export interface DetailTable {
  title: string
  /** Dokumen acuan, mis. "Kedirjen Perbendaharaan No: KEP-331/PB/2021"; null bila tidak diketahui. */
  reference: string | null
  tables: DetailTableSection[]
}

/** Hasil satu aspek butir yang dinilai per aspek (mis. 5W+1H, digabung dengan AND). */
export interface AspectResult {
  kode: string
  lolos: boolean
  alasan: string
}

export interface ResultItem {
  item_id: string
  display_code?: string | null
  section?: string | null
  inspection_type?: string | null
  method?: string | null
  executor?: string | null
  status?: ResultStatus
  explanation?: string | null
  /** Saran perbaikan konkret untuk Satker; kosong bila item sudah sesuai. */
  recommendation?: string | null
  evidence?: Evidence[] | null
  calculation?: {
    formula?: string
    inputs?: { label: string; value: number | string; source?: string }[]
    result?: number | string
  } | null
  error_reason?: string | null
  /** Hasil AI dipakai, tetapi ROCAN diminta memeriksanya (mis. "Sesuai" tanpa bukti kutipan di TOR). Tidak dikirim ke Satker. */
  needs_check?: string | null
  /** Hanya di hasil_final untuk ROCAN: item sudah dinilai ROCAN (walau sama dengan AI). Tidak dikirim ke Satker. */
  checked?: boolean | null
  /** Catatan ROCAN, terpisah dari tulisan AI; Satker melihatnya setelah finalisasi. */
  rocan_note?: string | null
  /** Hanya butir banyak aspek: hasil tiap aspek untuk tampilan ringkas. */
  aspects?: AspectResult[] | null
  /** Hanya di hasil untuk Satker: teks pertanyaan checklist butir ini (ROCAN membacanya dari versi checklist). */
  criterion?: string | null
  /** Hanya butir IV.B-D: tabel rincian pemeriksaan aturan, dibuka lewat tombol "Rincian" (menggantikan daftar bukti). */
  detail_table?: DetailTable | null
  /** Hanya untuk ROCAN, item dengan dokumen acuan: acuan hasil pencarian yang dikirim ke model (R1, ...). */
  references?: FoundReference[] | null
}

/** Satu acuan hasil pencarian (RAG), teks utuh seperti yang dibaca model. ``cited``: dikutip model sebagai bukti. */
export interface FoundReference {
  code: string
  /** Hanya acuan kategorisasi: kode kategori yang mencari acuan ini. */
  category?: string | null
  title: string
  section?: string | null
  pages?: number[] | null
  score?: number | null
  text?: string | null
  document_id?: string | null
  cited?: boolean | null
}

export interface HasilFinal {
  items: ResultItem[]
  final_category: Category | null
  /** Catatan ROCAN untuk kategori final; Satker melihatnya setelah finalisasi. */
  category_note?: string | null
  revision: number
  updated_by: string | null
  updated_at: string | null
}

export type Decision = 'selesai_revisi' | 'selesai_disetujui'

export interface ReviewResult {
  review_request_id: string
  hasil_final: HasilFinal
  decision: Decision | null
  finalized_at: string | null
  /** Catatan ROCAN saat finalisasi; dilihat ROCAN dan Satker. */
  finalization_note?: string | null
  /** false = hasil AI yang belum diverifikasi ROCAN (hanya untuk Satker). */
  verified?: boolean
  /** Hanya untuk Satker: rekomendasi kategori AI (tanpa bukti), sebelum dan sesudah finalisasi. */
  ai_category?: {
    claimed_category?: Category | null
    recommended_category?: Category | null
    status?: ResultStatus | null
    explanation?: string | null
    evidence?: Evidence[] | null
  } | null
  // Hanya untuk ROCAN; Satker tidak menerima field di bawah ini.
  run_id?: string
  checklist_version_id?: string
  extraction_path?: string | null
  provenance?: Record<string, unknown> | null
  hasil_ai?: {
    items?: ResultItem[]
    screening_2?: {
      claimed_category?: Category
      recommended_category?: Category | null
      /** Pilihan asli AI bila kategori itu nonaktif saat reviu dimulai; `recommended_category` = hasil pengalihan. */
      ai_recommended_category?: Category | null
      redirect_reason?: string | null
      status?: ResultStatus
      explanation?: string | null
      evidence?: Evidence[] | null
      /** Kategori yang diperiksa AI, urut prioritas sampai yang lolos (satu inference per kategori). */
      checked?: { code: Category; display_code?: string; lolos: boolean; alasan: string }[] | null
      /** Acuan hasil pencarian yang dikirim ke model kategori, dengan kode kategorinya (tidak bisa dikutip sebagai bukti). */
      references?: FoundReference[] | null
    } | null
    generated_at?: string
  } | null
}

const STATUS: Record<ResultStatus, { tone: Tone; label: string }> = {
  Sesuai: { tone: 'ok', label: 'Sesuai' },
  'Tidak Sesuai atau perlu revisi': { tone: 'bad', label: 'Tidak sesuai' },
  'Terjadi Kesalahan pada proses': { tone: 'wait', label: 'Gagal diperiksa' },
}

export function resultStatus(status?: ResultStatus | null): { tone: Tone; label: string } {
  return (status && STATUS[status]) || { tone: 'idle', label: '–' }
}

export const DECISION_LABEL: Record<Decision, string> = { selesai_disetujui: 'Disetujui', selesai_revisi: 'Perlu revisi' }

/** Teks acuan tanpa baris jalur judul di depannya (``section`` ditulis di atas isinya): yang ada di PDF dan disorot. */
export function referenceBody(reference: FoundReference): string {
  const text = reference.text ?? ''
  return reference.section && text.startsWith(`${reference.section}\n`) ? text.slice(reference.section.length + 1) : text
}

/** Judul dokumen acuan dari bagian bukti ("Renstra 2025-2029 — 5. Pos dan Logistik"). */
export function referenceTitle(entry: Evidence): string {
  return (entry.section ?? '').split(' — ')[0] || 'Dokumen acuan'
}

/** Acuan hasil pencarian sebagai bukti yang dibuka di dokumennya: halaman pertamanya, isinya disorot. */
export function referenceEvidence(reference: FoundReference): Evidence {
  const last = reference.section?.split(' > ').pop()
  return {
    source: 'reference_document', document_id: reference.document_id, page: reference.pages?.[0] ?? null,
    quote: referenceBody(reference), section: last ? `${reference.title} — ${last}` : reference.title,
  }
}

const squeeze = (text: string) => text.replace(/\s+/g, ' ').trim().toLowerCase()

/**
 * Bukti dokumen acuan tanpa halaman (potongannya melintasi halaman) memakai halaman pertama acuan yang dikutipnya:
 * dokumen yang sama dan teksnya memuat kutipan, atau acuan pertama dari dokumen itu.
 */
export function withReferencePages(evidence: Evidence[] | null | undefined, references: FoundReference[] | null | undefined): Evidence[] | null | undefined {
  if (!evidence || !references?.length) return evidence
  return evidence.map((entry) => {
    if (entry.source !== 'reference_document' || entry.page || !entry.document_id) return entry
    const same = references.filter((reference) => reference.document_id === entry.document_id && reference.pages?.length)
    const quote = squeeze(entry.quote ?? '')
    const cited = (quote && same.find((reference) => squeeze(reference.text ?? '').includes(quote))) || same[0]
    return cited ? { ...entry, page: cited.pages![0] } : entry
  })
}

export const SOURCE_LABEL: Record<EvidenceSource, string> = {
  tor: 'TOR', rab: 'RAB', reference_document: 'Dokumen acuan', reference_table: 'Tabel acuan',
}

const GROUPS: [string, string][] = [
  ['format_completeness', 'Format dan kelengkapan'],
  ['substance', 'Substansi'],
  ['tor_rab_alignment', 'Kesesuaian TOR dan RAB'],
  ['reference_table', 'Tabel acuan'],
]

export type ItemGroup = { type: string; label: string; items: ResultItem[] }

/** Kelompokkan per jenis pemeriksaan dalam urutan tetap; jenis tak dikenal masuk "Lainnya". */
export function groupItems(items: ResultItem[] | null | undefined): ItemGroup[] {
  const known = new Set(GROUPS.map(([type]) => type))
  const groups = GROUPS.map(([type, label]) => ({ type, label, items: (items ?? []).filter((item) => item.inspection_type === type) }))
  groups.push({ type: 'other', label: 'Lainnya', items: (items ?? []).filter((item) => !known.has(item.inspection_type ?? '')) })
  return groups.filter((group) => group.items.length > 0)
}

export type SectionRun = { section: string; items: ResultItem[] }

/**
 * Item berturut-turut dengan kelompok checklist (`section`) yang sama. Nama kelompok ditampilkan sekali sebagai judul,
 * bukan di setiap item. Urutan item tidak diubah: bila kode dan kelompoknya tidak sejalan, judulnya bisa muncul lagi.
 */
export function sectionRuns(items: ResultItem[]): SectionRun[] {
  const runs: SectionRun[] = []
  for (const item of items) {
    const section = item.section?.trim() ?? ''
    const last = runs[runs.length - 1]
    if (last && last.section === section) last.items.push(item)
    else runs.push({ section, items: [item] })
  }
  return runs
}

const sameText = (a?: string | null, b?: string | null) =>
  (a ?? '').replace(/\s+/g, ' ').trim().toLowerCase() === (b ?? '').replace(/\s+/g, ' ').trim().toLowerCase()

/**
 * Judul yang ditampilkan untuk satu kelompok, atau kosong. Di sebagian checklist nama kelompok sama dengan pertanyaan
 * item-itemnya; bila pertanyaan itu sudah tampil di setiap item, judulnya hanya mengulang dan tidak ditampilkan.
 */
export function runHeading(run: SectionRun, questionOf: (item: ResultItem) => string | null | undefined): string {
  return run.items.every((item) => sameText(questionOf(item), run.section)) ? '' : run.section
}

const base = (id: string) => `/api/v1/review-requests/${id}`

export async function getResult(id: string): Promise<ReviewResult> {
  return (await apiClient.get<ReviewResult>(`${base(id)}/result`)).data
}

/** Penilaian ROCAN untuk satu item; tulisan AI tidak bisa diubah. `rocan_note` kosong = hapus catatan. */
export interface ItemEdit {
  item_id: string
  status?: RocanStatus
  rocan_note?: string
}

export type FinalUpdate = { expected_revision: number; items?: ItemEdit[]; final_category?: Category; category_note?: string }

/** 409 bila `expected_revision` tertinggal dari revisi tersimpan (ada yang menyimpan lebih dulu). */
export async function patchFinal(id: string, body: FinalUpdate): Promise<ReviewResult> {
  return (await apiClient.patch<ReviewResult>(`${base(id)}/result/final`, body)).data
}

/** Verifikasi tanpa AI untuk pengajuan `gagal`: semua item dinilai ROCAN. Status lain → 409. */
export async function startWithoutAi(id: string): Promise<ReviewResult> {
  return (await apiClient.post<ReviewResult>(`${base(id)}/verification-without-ai`)).data
}

/** Hanya dari status `siap_diverifikasi`; selain itu backend menjawab 409. */
/** Kategori yang difinalisasi adalah kategori final yang sudah disimpan saat verifikasi. */
export async function finalize(id: string, body: { decision: Decision; note?: string }): Promise<ReviewResult> {
  return (await apiClient.post<ReviewResult>(`${base(id)}/finalize`, body)).data
}
