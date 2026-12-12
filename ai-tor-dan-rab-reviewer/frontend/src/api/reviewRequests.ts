import type { Tone } from '../components/StatusMark'
import apiClient, { multipart } from './client'
import { withTotal } from './paging'

export type RequestStatus =
  | 'menunggu_review'
  | 'dalam_proses'
  | 'siap_diverifikasi'
  | 'selesai_revisi'
  | 'selesai_disetujui'
  | 'gagal'

export type Category = `K${number}`

export interface ReviewRequest {
  id: string
  satker_id: string
  master_ro_row_id: string
  fiscal_year: number
  title: string
  description: string
  proposal_category: Category
  hierarchy_snapshot: Record<string, string | null | undefined> | null
  /** Nomor tampilan dan nama setiap kategori saat diajukan: {kode: {display_code, name}}. */
  category_snapshot?: Partial<Record<string, { display_code: string; name: string }>>
  tor_filename: string
  tor_size_bytes: number
  tor_sha256: string
  rab_filename: string
  rab_size_bytes: number
  rab_sha256: string
  status: RequestStatus
  /** Diverifikasi ROCAN tanpa AI karena review AI gagal; tidak bisa kembali ke AI. */
  verified_without_ai?: boolean
  version_number: number
  extraction_path: string | null
  parent_request_id: string | null
  resubmission_count: number
  submitted_at: string
  updated_at: string
}

export const MAX_FILE_MB = 20

/** Urutan antrean kerja ROCAN: yang menunggu tindakan lebih dulu. */
export const STATUS_ORDER: RequestStatus[] = [
  'siap_diverifikasi', 'gagal', 'dalam_proses', 'menunggu_review', 'selesai_revisi', 'selesai_disetujui',
]

const STATUS: Record<RequestStatus, { tone: Tone; label: string }> = {
  menunggu_review: { tone: 'idle', label: 'Menunggu reviu' },
  dalam_proses: { tone: 'idle', label: 'Sedang direviu' },
  siap_diverifikasi: { tone: 'wait', label: 'Siap diverifikasi' },
  selesai_revisi: { tone: 'bad', label: 'Perlu revisi' },
  selesai_disetujui: { tone: 'ok', label: 'Disetujui' },
  gagal: { tone: 'bad', label: 'Gagal' },
}

export function requestStatus(status: RequestStatus): { tone: Tone; label: string } {
  return STATUS[status] ?? { tone: 'idle', label: status }
}

export const CATEGORY_LABEL: Partial<Record<Category, string>> = {
  K1: 'RO Wajib',
  K2: 'RO Prioritas Strategis',
  K3: 'RO Strategis/Diskresioner',
  K4: 'RO Non-Strategis',
}
export const CATEGORIES = Object.keys(CATEGORY_LABEL) as Category[]

/** Kode RO lengkap dari snapshot hierarki; "–" bila snapshot tidak lengkap. */
export function roCode(request: Pick<ReviewRequest, 'hierarchy_snapshot'>): string {
  const h = request.hierarchy_snapshot
  const parts = [h?.program_code, h?.activity_code, h?.kro_code, h?.ro_code]
  return parts.every(Boolean) ? parts.join('.') : '–'
}

const BASE = '/api/v1/review-requests'
// Unggahan memakai multipart() dari client: boundary dari browser, timeout 0 karena dua PDF 20 MB
// melewati batas 30 detik bawaan klien pada jaringan lambat.
type OnUploadProgress = (fraction: number) => void

export type ListFilters = {
  status?: RequestStatus
  fiscal_year?: number
  program_code?: string
  activity_code?: string
  kro_code?: string
  ro_code?: string
  proposal_category?: Category
  /** Tanggal WIB `YYYY-MM-DD`, inklusif. */
  submitted_from?: string
  submitted_to?: string
  /** Cari judul, kode atau nama RO, atau nama satuan kerja (sebagian kata). */
  q?: string
  limit: number
  offset: number
}

/** Satu halaman pengajuan, terbaru dulu; `total` dari header `X-Total-Count`. */
export async function listRequests(filters: ListFilters): Promise<{ rows: ReviewRequest[]; total: number | null }> {
  const params = Object.fromEntries(Object.entries(filters).filter(([, value]) => value !== undefined && value !== ''))
  return withTotal(await apiClient.get<ReviewRequest[]>(BASE, { params }))
}

/** Jumlah pengajuan per status untuk tab antrean (meminta satu baris, membaca totalnya). */
/** Jumlah pengajuan yang cocok dengan filter (tanpa paging), dari X-Total-Count. */
export async function countRequests(filters: Omit<ListFilters, 'limit' | 'offset'> = {}): Promise<number | null> {
  return (await listRequests({ ...filters, limit: 1, offset: 0 })).total
}

export async function getRequest(id: string): Promise<ReviewRequest> {
  return (await apiClient.get<ReviewRequest>(`${BASE}/${id}`)).data
}

export async function getVersions(id: string): Promise<ReviewRequest[]> {
  return (await apiClient.get<ReviewRequest[]>(`${BASE}/${id}/versions`)).data
}

export async function createRequest(form: FormData, onProgress?: OnUploadProgress): Promise<ReviewRequest> {
  return (await apiClient.post<ReviewRequest>(BASE, form, multipart(onProgress))).data
}

export async function resubmitRequest(id: string, form: FormData, onProgress?: OnUploadProgress): Promise<ReviewRequest> {
  return (await apiClient.post<ReviewRequest>(`${BASE}/${id}/resubmit`, form, multipart(onProgress))).data
}

/** PDF diambil dengan token (tautan biasa tidak membawanya). Pemanggil wajib me-revoke URL-nya. */
export async function fetchDocumentUrl(id: string, kind: 'tor' | 'rab'): Promise<string> {
  const { data } = await apiClient.get<Blob>(`${BASE}/${id}/documents/${kind}`, { responseType: 'blob', timeout: 0 })
  return URL.createObjectURL(data)
}

// ── Progres pipeline (kontrak §3.5). Belum ada di backend; di dev dijawab data contoh. ──

export type StageName =
  | 'extraction' | 'format_check' | 'sectioning' | 'reference_table_check'
  | 'retrieval' | 'substance_assessment' | 'categorization' | 'aggregation'

export type StageStatus = 'menunggu' | 'berjalan' | 'selesai' | 'gagal' | 'dilewati'

export interface PipelineStage {
  stage: StageName
  status: StageStatus
  started_at: string | null
  finished_at: string | null
  message: string | null
}

export interface Progress {
  review_request_id: string
  run_id: string | null
  request_status: RequestStatus
  extraction_path: string | null
  stages: PipelineStage[]
  started_at: string | null
  updated_at: string
}

/** Urutan T1–T8 (PRD §7.4) dengan label tampilan. */
export const PIPELINE_STAGES: { stage: StageName; label: string }[] = [
  { stage: 'extraction', label: 'Ekstraksi TOR dan RAB' },
  { stage: 'format_check', label: 'Pemeriksaan format' },
  { stage: 'sectioning', label: 'Pemetaan bagian' },
  { stage: 'reference_table_check', label: 'Pemeriksaan tabel acuan' },
  { stage: 'retrieval', label: 'Pencarian dokumen acuan' },
  { stage: 'substance_assessment', label: 'Penilaian substansi' },
  { stage: 'categorization', label: 'Pengecekan kategori' },
  { stage: 'aggregation', label: 'Penggabungan hasil' },
]

export async function getProgress(id: string): Promise<Progress> {
  return (await apiClient.get<Progress>(`${BASE}/${id}/progress`)).data
}

export async function retryReview(id: string): Promise<{ review_request_id: string; run_id: string; status: RequestStatus; started_at: string }> {
  return (await apiClient.post(`${BASE}/${id}/retry-review`)).data
}
