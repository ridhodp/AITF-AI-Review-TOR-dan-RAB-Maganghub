import apiClient, { multipart } from './client'
import type { Category, ReviewRequest } from './reviewRequests'

/** Draf pengajuan baru (`parent_request_id` kosong) atau revisi; semua isian boleh kosong. */
export interface RequestDraft {
  id: string
  /** Terisi = draf revisi dari versi ini; isian kosong ikut versi induk. */
  parent_request_id: string | null
  parent_version_number: number | null
  parent_title: string | null
  master_ro_row_id: string | null
  fiscal_year: number | null
  hierarchy: { program_code: string; activity_code: string; kro_code: string; ro_code: string; ro_name: string } | null
  title: string | null
  description: string | null
  proposal_category: Category | null
  tor_filename: string | null
  tor_size_bytes: number | null
  rab_filename: string | null
  rab_size_bytes: number | null
  created_at: string
  updated_at: string
}

export type DocumentKind = 'tor' | 'rab'

const BASE = '/api/v1/review-request-drafts'
/** Kunci cache: daftar draf saya; satu draf; draf revisi sebuah versi. */
export const DRAFTS_KEY = ['drafts']
export const draftKey = (id: string) => [...DRAFTS_KEY, 'draf', id]
export const revisionDraftKey = (requestId: string) => [...DRAFTS_KEY, 'revisi', requestId]

export async function listDrafts(parentRequestId?: string): Promise<RequestDraft[]> {
  const params = parentRequestId ? { parent_request_id: parentRequestId } : undefined
  return (await apiClient.get<RequestDraft[]>(BASE, { params })).data
}

export async function getDraft(id: string): Promise<RequestDraft> {
  return (await apiClient.get<RequestDraft>(`${BASE}/${id}`)).data
}

/**
 * Simpan draf: baru bila `id` kosong, selain itu menggantikan isian draf itu. Isian teks yang tidak dikirim
 * dikosongkan; PDF yang tidak dikirim tetap tersimpan kecuali `remove_tor`/`remove_rab`.
 */
export async function saveDraft(id: string | null, form: FormData, onProgress?: (fraction: number) => void): Promise<RequestDraft> {
  const request = id ? apiClient.put<RequestDraft>(`${BASE}/${id}`, form, multipart(onProgress))
    : apiClient.post<RequestDraft>(BASE, form, multipart(onProgress))
  return (await request).data
}

export async function deleteDraft(id: string): Promise<void> {
  await apiClient.delete(`${BASE}/${id}`)
}

/** Kirim draf: aturannya sama dengan "Kirim pengajuan"/"Kirim revisi"; drafnya lalu dihapus. */
export async function submitDraft(id: string): Promise<ReviewRequest> {
  return (await apiClient.post<ReviewRequest>(`${BASE}/${id}/submit`)).data
}

/** PDF draf diambil dengan token. Pemanggil wajib me-revoke URL-nya. */
export async function fetchDraftDocumentUrl(id: string, kind: DocumentKind): Promise<string> {
  const { data } = await apiClient.get<Blob>(`${BASE}/${id}/documents/${kind}`, { responseType: 'blob', timeout: 0 })
  return URL.createObjectURL(data)
}

/** Berkas yang sudah tersimpan di draf, untuk ditampilkan di pengunggah. */
export function storedFile(draft: RequestDraft | null, kind: DocumentKind): { name: string; size: number | null } | null {
  const name = draft?.[`${kind}_filename`]
  return name ? { name, size: draft?.[`${kind}_size_bytes`] ?? null } : null
}

/**
 * Bagian berkas pada isi simpan draf: PDF baru dikirim; PDF tersimpan yang dilepas pengguna diminta dihapus.
 * `kept` = PDF tersimpan masih dipakai.
 */
export function appendFiles(body: FormData, files: Record<DocumentKind, File | null>, saved: RequestDraft | null, kept: Record<DocumentKind, boolean>) {
  for (const kind of ['tor', 'rab'] as const) {
    const file = files[kind]
    if (file) body.set(`${kind}_file`, file)
    else if (storedFile(saved, kind) && !kept[kind]) body.set(`remove_${kind}`, 'true')
  }
}
