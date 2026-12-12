// Master RO (kontrak §3.3): dropdown pengajuan dan kelola baris manual oleh ROCAN.
import apiClient from './client'
import { withTotal } from './paging'

export interface CodeLabel {
  code: string
  name: string
}

export interface MasterRORow {
  id: string
  fiscal_year: number
  program: CodeLabel
  activity: CodeLabel
  kro: CodeLabel
  ro: CodeLabel
  unit_eselon1: CodeLabel
  unit_eselon2: CodeLabel
}

/** Tampilan kelola ROCAN: termasuk baris tersembunyi; `in_use` = sudah dipakai pengajuan. */
export interface MasterRORowAdmin extends MasterRORow {
  is_active: boolean
  in_use: boolean
  created_by: string | null
  /** Username penambah baris; kosong untuk baris impor atau akun yang sudah dihapus. */
  created_by_username: string | null
  created_at: string
  updated_at: string
}

/** Unit dikirim sebagai kode dari daftar satuan kerja; namanya diisi backend. */
export interface UnitRef {
  unit_eselon1_code: string
  unit_eselon2_code: string
}

export type MasterROInput = Omit<MasterRORow, 'id' | 'unit_eselon1' | 'unit_eselon2'>

/** Ubah baris: satu RO untuk satu satuan kerja. */
export type MasterRORowInput = MasterROInput & UnitRef

/** Tambah baris: satu RO untuk satu satuan kerja atau lebih; jadi satu baris per satuan kerja. */
export type MasterRORowCreate = MasterROInput & { units: UnitRef[] }

const BASE = '/api/v1/master-data'

async function get<T>(path: string, params?: Record<string, string | number>): Promise<T> {
  return (await apiClient.get<T>(`${BASE}/${path}`, params && { params })).data
}

export type FiscalYearOption = { fiscal_year: number; active_row_count: number; row_count?: number }

/**
 * Tahun yang punya minimal satu baris aktif, terbaru dulu. `includeHidden` (hanya berlaku untuk ROCAN): juga tahun yang
 * semua barisnya masih tersembunyi (`active_row_count` 0), agar bisa dibuka di halaman Master RO.
 */
export const getFiscalYears = (includeHidden = false) =>
  get<FiscalYearOption[]>('fiscal-years', includeHidden ? { include_hidden: 'true' } : undefined)

export const getPrograms = (fiscal_year: number) => get<CodeLabel[]>('programs', { fiscal_year })

export const getActivities = (fiscal_year: number, program_code: string) =>
  get<CodeLabel[]>('activities', { fiscal_year, program_code })

export const getKros = (fiscal_year: number, program_code: string, activity_code: string) =>
  get<CodeLabel[]>('kros', { fiscal_year, program_code, activity_code })

export const getRos = (fiscal_year: number, program_code: string, activity_code: string, kro_code: string) =>
  get<MasterRORow[]>('ros', { fiscal_year, program_code, activity_code, kro_code })

// ── Kelola baris (ROCAN) ────────────────────────────────────────────────

export async function listRows(filters: { fiscal_year?: number; is_active?: boolean; q?: string; limit: number; offset: number }): Promise<{ rows: MasterRORowAdmin[]; total: number | null }> {
  const params = Object.fromEntries(Object.entries(filters).filter(([, value]) => value !== undefined))
  return withTotal(await apiClient.get<MasterRORowAdmin[]>(`${BASE}/rows`, { params }))
}

export async function createRows(input: MasterRORowCreate): Promise<MasterRORowAdmin[]> {
  return (await apiClient.post<MasterRORowAdmin[]>(`${BASE}/rows`, input)).data
}

export async function updateRow(id: string, input: MasterRORowInput): Promise<MasterRORowAdmin> {
  return (await apiClient.put<MasterRORowAdmin>(`${BASE}/rows/${id}`, input)).data
}

export async function deleteRow(id: string): Promise<void> {
  await apiClient.delete(`${BASE}/rows/${id}`)
}

export async function setRowActive(id: string, active: boolean): Promise<MasterRORowAdmin> {
  return (await apiClient.post<MasterRORowAdmin>(`${BASE}/rows/${id}/${active ? 'activate' : 'deactivate'}`)).data
}

export interface BulkActiveResult {
  active: boolean
  fiscal_year: number | null
  changed: number
  active_row_count: number
  total_row_count: number
}

/** Aktifkan atau sembunyikan semua baris; tanpa `fiscal_year` berlaku untuk semua tahun anggaran. */
export async function setAllRowsActive(active: boolean, fiscal_year?: number): Promise<BulkActiveResult> {
  return (await apiClient.post<BulkActiveResult>(`${BASE}/rows/bulk-active`, { active, ...(fiscal_year && { fiscal_year }) })).data
}

// ── Struktur Program → Kegiatan → KRO → RO (ROCAN) ──────────────────────

export type HierarchyLevel = 'program' | 'activity' | 'kro' | 'ro'

/** Satu Program/Kegiatan/KRO/RO dalam setahun, termasuk baris tersembunyi; `row_count`: jumlah baris di bawahnya. */
export interface StructureNode extends CodeLabel {
  row_count: number
  children: StructureNode[]
}

export const getStructure = (fiscal_year: number) => get<StructureNode[]>('structure', { fiscal_year })

/**
 * Ganti kode dan/atau nama satu tingkat untuk semua barisnya di tahun itu. `path`: kode lama dari Program sampai tingkat
 * itu. Kode yang sudah ada ditolak (409), tidak digabung.
 */
export async function changeStructure(input: { fiscal_year: number; level: HierarchyLevel; path: string[]; code: string; name: string }): Promise<number> {
  return (await apiClient.put<{ changed: number }>(`${BASE}/structure`, input)).data.changed
}
