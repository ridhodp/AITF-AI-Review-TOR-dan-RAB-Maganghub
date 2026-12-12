// code is stable in saved records; display_code is the current position.
import apiClient from './client'
import type { Category } from './reviewRequests'

export interface CategoryRow {
  code: Category
  display_code?: Category
  is_fallback?: boolean
  name: string
  /** Penjelasan untuk Satker saat memilih kategori; tidak dibaca AI. */
  description: string
  /** Ciri yang dicari AI di TOR, satu per isian. */
  traits?: string[]
  /** Contoh RO kategori ini; kosong = tanpa contoh. */
  example?: string
  /** Jenis dokumen acuan yang dicari AI sebagai pembanding; kosong = tanpa dokumen acuan. */
  reference_types?: string[]
  is_active: boolean
  updated_at: string
}

export type CategoryWrite = Pick<CategoryRow, 'name' | 'description'> & {
  traits: string[]
  example: string
  reference_types: string[]
}

const BASE = '/api/v1/categories'

export async function listCategories(): Promise<CategoryRow[]> {
  return (await apiClient.get<CategoryRow[]>(BASE)).data
}

export async function createCategory(body: CategoryWrite): Promise<CategoryRow> {
  return (await apiClient.post<CategoryRow>(BASE, body)).data
}

/** Urutan baru semua kategori selain RO Non-Strategis (dari nomor terkecil); hasilnya katalog dengan urutan baru. */
export async function reorderCategories(codes: Category[]): Promise<CategoryRow[]> {
  return (await apiClient.put<CategoryRow[]>(`${BASE}/order`, { codes })).data
}

export function categoryDisplayCode(row: CategoryRow): Category {
  return row.display_code ?? row.code
}

export function isFallback(row: CategoryRow): boolean {
  return row.is_fallback ?? row.code === 'K4'
}

export async function updateCategory(code: Category, body: CategoryWrite): Promise<CategoryRow> {
  return (await apiClient.put<CategoryRow>(`${BASE}/${code}`, body)).data
}

export async function setCategoryStatus(code: Category, isActive: boolean): Promise<CategoryRow> {
  return (await apiClient.patch<CategoryRow>(`${BASE}/${code}/status`, { is_active: isActive })).data
}

/** Ditolak (409) untuk kategori cadangan dan kategori yang sudah dipakai pengajuan. */
export async function deleteCategory(code: Category): Promise<void> {
  await apiClient.delete(`${BASE}/${code}`)
}