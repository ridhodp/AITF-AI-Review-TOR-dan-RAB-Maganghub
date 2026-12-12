import type { Tone } from '../components/StatusMark'
import apiClient, { multipart } from './client'
import { withTotal } from './paging'

export type IngestionStatus = 'pending' | 'processing' | 'active' | 'failed' | 'inactive'
export type Validity = 'berlaku' | 'draf' | 'historis'

export interface ReferenceDocument {
  id: string
  title: string
  doc_type: string
  number: string | null
  effective_year: number | null
  validity: Validity
  filename: string
  sha256: string
  status: IngestionStatus
  chunks_count: number
  error_message: string | null
  /** Judul atau tahun diubah sejak di-embed; Proses ulang memperbarui vektornya. */
  needs_reingest: boolean
  uploaded_by: string
  uploaded_at: string
  processed_at: string | null
}

// Salinan backend/app/services/ingestion_data_acuan/categories.py; backend menolak nilai di luar daftar ini.
export const DOC_TYPES: Record<string, string> = {
  rpjmn: 'RPJMN',
  rkp: 'Rencana Kerja Pemerintah',
  renstra: 'Rencana Strategis',
  sbm_bas: 'Standar Biaya Masukan / BAS',
  kepmen: 'Keputusan Menteri',
  pmk: 'Peraturan Menteri Keuangan',
  perpres: 'Peraturan Presiden',
  direktif_presiden: 'Direktif Presiden',
  pkpn: 'PKPN',
  pn: 'Prioritas Nasional',
  lainnya: 'Lainnya',
}

export const VALIDITY_LABEL: Record<Validity, string> = { berlaku: 'Berlaku', draf: 'Draf', historis: 'Historis' }

export const MAX_REFERENCE_FILE_MB = 100

const STATUS: Record<IngestionStatus, { tone: Tone; label: string }> = {
  pending: { tone: 'idle', label: 'Menunggu' },
  processing: { tone: 'idle', label: 'Sedang diproses' },
  active: { tone: 'ok', label: 'Aktif' },
  failed: { tone: 'bad', label: 'Gagal' },
  inactive: { tone: 'idle', label: 'Nonaktif' },
}

export function ingestionStatus(status: IngestionStatus): { tone: Tone; label: string } {
  return STATUS[status] ?? { tone: 'idle', label: status }
}

const BASE = '/api/v1/reference-documents'

/** Dokumen acuan untuk dibaca Satuan Kerja: hanya yang aktif, tanpa isian pemrosesan. */
export type PublicReferenceDocument = Pick<ReferenceDocument, 'id' | 'title' | 'doc_type' | 'number' | 'effective_year' | 'validity' | 'uploaded_at'>

export async function listActiveReferenceDocuments(page: { limit: number; offset: number }) {
  return withTotal(await apiClient.get<PublicReferenceDocument[]>(`${BASE}/active`, { params: page }))
}

/** Satu halaman dokumen, terbaru dulu; `total` dari `X-Total-Count`. */
export async function listReferenceDocuments(page: { limit: number; offset: number }) {
  return withTotal(await apiClient.get<ReferenceDocument[]>(BASE, { params: page }))
}

export async function uploadReferenceDocument(form: FormData, onProgress?: (fraction: number) => void): Promise<ReferenceDocument> {
  // Unggahan besar: batas waktu bawaan klien (30 detik) terlalu pendek untuk 100 MB.
  return (await apiClient.post<ReferenceDocument>(BASE, form, multipart(onProgress))).data
}

export type ReferenceDocumentInput = Pick<ReferenceDocument, 'title' | 'doc_type' | 'validity' | 'number' | 'effective_year'>

/** Ubah metadata. Jenis yang pindah ke atau dari SBM/BAS membuat dokumen aktif diproses ulang. */
export async function updateReferenceDocument(id: string, input: ReferenceDocumentInput): Promise<ReferenceDocument> {
  return (await apiClient.put<ReferenceDocument>(`${BASE}/${id}`, input)).data
}

/** Berkas asli dokumen acuan sebagai object URL (diunduh dengan token); pemanggil mencabut URL-nya. */
export async function fetchReferenceFileUrl(id: string): Promise<string> {
  const { data } = await apiClient.get<Blob>(`${BASE}/${id}/file`, { responseType: 'blob', timeout: 0 })
  return URL.createObjectURL(data)
}

/** Nama berkas dari ``Content-Disposition`` (``filename*`` UTF-8 didahulukan). */
export function dispositionName(header: string | undefined, fallback: string): string {
  const encoded = header?.match(/filename\*=UTF-8''([^;]+)/i)?.[1]
  if (encoded) {
    try {
      return decodeURIComponent(encoded)
    } catch {
      // Penyandian rusak: pakai nama biasa di bawah.
    }
  }
  return header?.match(/filename="([^"]+)"/i)?.[1] ?? fallback
}

/** Berkas dokumen acuan untuk penampil: object URL, PDF atau bukan (DOCX/XLSX diunduh), dan nama aslinya. */
export async function fetchReferenceFile(id: string): Promise<{ url: string; pdf: boolean; name: string }> {
  const { data, headers } = await apiClient.get<Blob>(`${BASE}/${id}/file`, { responseType: 'blob', timeout: 0 })
  const type = String(headers?.['content-type'] ?? data.type ?? '')
  return { url: URL.createObjectURL(data), pdf: type.includes('application/pdf'), name: dispositionName(headers?.['content-disposition'], 'dokumen-acuan') }
}

export async function reingest(id: string): Promise<ReferenceDocument> {
  return (await apiClient.post<ReferenceDocument>(`${BASE}/${id}/reingest`)).data
}

export async function deleteReferenceDocument(id: string): Promise<void> {
  await apiClient.delete(`${BASE}/${id}`)
}

export async function setActive(id: string, active: boolean): Promise<ReferenceDocument> {
  return (await apiClient.post<ReferenceDocument>(`${BASE}/${id}/${active ? 'activate' : 'deactivate'}`)).data
}
