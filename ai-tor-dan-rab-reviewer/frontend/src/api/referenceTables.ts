import type { Tone } from '../components/StatusMark'
import apiClient, { multipart } from './client'
import { withTotal } from './paging'

export type TableType = 'sbm' | 'bas'
export type TableStatus = 'pending' | 'processing' | 'draft' | 'active' | 'failed'

/** Hal yang perlu diperiksa ROCAN sebelum mengaktifkan, dalam bahasa sehari-hari (dari backend). */
export interface TableWarning {
  kode: string
  judul: string
  penjelasan: string
  jumlah: number
  lokasi: string[]
  halaman: number[]
}

/**
 * Satu tabel SBM/BAS. SBM unik per tahun anggaran, BAS satu untuk semua tahun: per jenis dan tahun ada tabel yang dipakai
 * (`active`, unggahan atau bawaan sistem ber-`id` `bawaan-sbm-2027`/`bawaan-bas`) dan paling banyak satu calon penggantinya.
 */
export interface ReferenceTable {
  id: string
  table_type: TableType
  fiscal_year: number | null
  legal_basis: string
  status: TableStatus
  is_builtin: boolean
  filename: string | null
  row_count: number
  warnings: TableWarning[]
  error_message: string | null
  uploaded_at: string | null
  activated_at: string | null
  /** Versi aktif unggahan ROCAN: tabel yang dipakai pemeriksaan bila versi ini dihapus. */
  replacement: string | null
}

export interface TableRow {
  values: Record<string, string>
  source_page: number | null
}

const STATUS: Record<TableStatus, { tone: Tone; label: string }> = {
  pending: { tone: 'idle', label: 'Menunggu' },
  processing: { tone: 'idle', label: 'Sedang diproses' },
  draft: { tone: 'wait', label: 'Draf' },
  active: { tone: 'ok', label: 'Aktif' },
  failed: { tone: 'bad', label: 'Gagal' },
}

export function tableStatus(status: TableStatus): { tone: Tone; label: string } {
  return STATUS[status] ?? { tone: 'idle', label: status }
}

/** Mis. "SBM 2027" atau "BAS". */
export function tableName(table: Pick<ReferenceTable, 'table_type' | 'fiscal_year'>): string {
  const name = table.table_type === 'sbm' ? 'SBM' : 'BAS'
  return table.fiscal_year ? `${name} ${table.fiscal_year}` : name
}

/** Pemeriksaan yang membaca tabel ini. */
export function checkName(type: TableType): string {
  return type === 'sbm' ? 'IV.C' : 'IV.B'
}

export const isBusy = (table: ReferenceTable) => table.status === 'pending' || table.status === 'processing'
export const canActivate = (table: ReferenceTable) => table.status === 'draft'
export const canDelete = (table: ReferenceTable) => !table.is_builtin && !isBusy(table)

type TableKey = Pick<ReferenceTable, 'table_type' | 'fiscal_year'>
const sameKey = (a: TableKey, b: TableKey) => a.table_type === b.table_type && a.fiscal_year === b.fiscal_year

/** Tabel yang sedang dipakai untuk jenis dan tahun yang sama. */
export function activeFor(tables: ReferenceTable[], key: TableKey): ReferenceTable | undefined {
  return tables.find((other) => other.status === 'active' && sameKey(other, key))
}

/** Unggahan yang belum aktif (diproses, draf, atau gagal) untuk jenis dan tahun yang sama; paling banyak satu. */
export function candidateFor(tables: ReferenceTable[], key: TableKey): ReferenceTable | undefined {
  return tables.find((other) => other.status !== 'active' && sameKey(other, key))
}

/** Mis. "KMK 296/2026, bawaan sistem". */
export function tableSource(table: ReferenceTable): string {
  return [table.legal_basis, table.is_builtin ? 'bawaan sistem' : ''].filter(Boolean).join(', ')
}

/** Mis. "SBM 2027 (KMK 296/2026, bawaan sistem)". */
export function describeTable(table: ReferenceTable): string {
  const details = tableSource(table)
  return details ? `${tableName(table)} (${details})` : tableName(table)
}

const BASE = '/api/v1/reference-tables'

export async function listReferenceTables(): Promise<ReferenceTable[]> {
  return (await apiClient.get<ReferenceTable[]>(BASE)).data
}

export async function getReferenceTable(id: string): Promise<ReferenceTable> {
  return (await apiClient.get<ReferenceTable>(`${BASE}/${id}`)).data
}

/** Isi tabel; `search` mencari di semua kolom; `total` dari `X-Total-Count`. */
export async function listTableRows(id: string, params: { search?: string; limit: number; offset: number }) {
  return withTotal(await apiClient.get<TableRow[]>(`${BASE}/${id}/rows`, { params: { ...params, search: params.search || undefined } }))
}

export async function uploadReferenceTable(form: FormData, onProgress?: (fraction: number) => void): Promise<ReferenceTable> {
  return (await apiClient.post<ReferenceTable>(BASE, form, multipart(onProgress))).data
}

/** PDF sumber sebagai object URL (diunduh dengan token); pemanggil mencabut URL-nya. */
export async function fetchTablePdfUrl(id: string): Promise<string> {
  const { data } = await apiClient.get<Blob>(`${BASE}/${id}/file`, { responseType: 'blob', timeout: 0 })
  return URL.createObjectURL(data)
}

export async function activateTable(id: string): Promise<ReferenceTable> {
  return (await apiClient.post<ReferenceTable>(`${BASE}/${id}/activate`)).data
}

export async function deleteReferenceTable(id: string): Promise<void> {
  await apiClient.delete(`${BASE}/${id}`)
}
