// Kelola checklist per item (kontrak §3.7.1). Satu checklist yang berlaku; versi dikelola backend.
import apiClient from './client'
import type { CheckMethod, ChecklistItem, InspectionType } from './checklists'

export type AppliesTo = 'tor' | 'rab' | 'tor_rab'

export const APPLIES_TO_LABEL: Record<AppliesTo, string> = { tor: 'TOR', rab: 'RAB', tor_rab: 'TOR & RAB' }

export const INSPECTION_LABEL: Record<InspectionType, string> = {
  format_completeness: 'Kelengkapan',
  substance: 'Substansi',
  tor_rab_alignment: 'Kesesuaian TOR–RAB',
  reference_table: 'Tabel acuan',
  categorization: 'Kategorisasi',
}

export interface TableItem extends ChecklistItem {
  item_id: string
  applies_to?: AppliesTo | null
  /** tor_sections: bagian TOR yang dikirim ke AI sebagai evidence (kunci dari listTorSections). */
  evidence_requirements?: { tor_sections?: string[]; reference_types?: string[] } & Record<string, unknown>
  /** Selalu 1: kategorisasi (Screening 2) dikelola di halaman Kategori. */
  screening: 1 | 2
}

export interface ChecklistItemsView {
  checklist_id: string | null
  is_active: boolean
  /** Yang masih kurang agar checklist bisa dipakai reviu; kosong bila aktif. */
  missing: string[]
  items: TableItem[]
}

/** Isian item buatan ROCAN; `PUT` mengganti semuanya. */
export interface ItemWrite {
  /** Wajib dan unik. */
  display_code: string
  section: string
  method: Extract<CheckMethod, 'llm' | 'llm_rag'>
  applies_to: AppliesTo
  criterion: string
  /** Wajib untuk item AI: rubrik yang dibaca model. */
  pass_criteria: string
  /** Wajib bila applies_to memuat TOR; kosong untuk RAB. */
  tor_sections: string[]
  /** Data acuan: kategori dokumen acuan yang menjadi filter pencarian di Qdrant (hanya llm_rag); kosong = semua kategori. */
  reference_types: string[]
}

export interface TorSectionOption {
  key: string
  label: string
}

const BASE = '/api/v1/checklist/items'

export async function listItems(): Promise<ChecklistItemsView> {
  return (await apiClient.get<ChecklistItemsView>(BASE)).data
}

export async function listTorSections(): Promise<TorSectionOption[]> {
  return (await apiClient.get<TorSectionOption[]>(`${BASE}/tor-sections`)).data
}

export interface ReferenceTypeOption extends TorSectionOption {
  /** Jumlah dokumen acuan aktif berjenis ini; 0 = pencarian tidak menemukan apa pun. */
  documents?: number
}

export async function listReferenceTypes(): Promise<ReferenceTypeOption[]> {
  return (await apiClient.get<ReferenceTypeOption[]>(`${BASE}/reference-types`)).data
}

export async function createItem(body: ItemWrite): Promise<ChecklistItemsView> {
  return (await apiClient.post<ChecklistItemsView>(BASE, body)).data
}

export async function updateItem(id: string, body: ItemWrite): Promise<ChecklistItemsView> {
  return (await apiClient.put<ChecklistItemsView>(`${BASE}/${id}`, body)).data
}

export async function setItemStatus(id: string, enabled: boolean): Promise<ChecklistItemsView> {
  return (await apiClient.patch<ChecklistItemsView>(`${BASE}/${id}/status`, { enabled })).data
}

/** Hanya item buatan ROCAN; pemeriksaan bawaan ditolak (409), cukup dinonaktifkan. */
export async function deleteItem(id: string): Promise<ChecklistItemsView> {
  return (await apiClient.delete<ChecklistItemsView>(`${BASE}/${id}`)).data
}
