import apiClient from './client'

export type InspectionType = 'format_completeness' | 'substance' | 'tor_rab_alignment' | 'reference_table' | 'categorization'
export type CheckMethod = 'rule' | 'lookup' | 'llm_rag' | 'llm' | 'manual'
export type CheckExecutor = 'team1_lapis_a' | 'app'

export const METHOD_LABEL: Record<CheckMethod, string> = {
  rule: 'Aturan',
  lookup: 'Tabel acuan (lookup)',
  llm_rag: 'AI dengan data acuan',
  llm: 'AI dari TOR/RAB saja',
  manual: 'Manual',
}

/** Cara memeriksa yang bisa dipilih ROCAN; `rule` dan `lookup` hanya untuk pemeriksaan bawaan. */
export const AI_METHODS: CheckMethod[] = ['llm_rag', 'llm']

export interface ChecklistItem {
  item_id?: string | null
  display_code?: string | null
  section?: string | null
  inspection_type: InspectionType
  method?: CheckMethod | null
  executor?: CheckExecutor | null
  criterion: string
  instructions?: string | null
  pass_criteria?: string | null
  source?: string | null
  parent_item_id?: string | null
  evidence_requirements?: Record<string, unknown>
  /** Pemeriksaan bawaan (aturan/tabel acuan tetap): ROCAN hanya bisa mengaktifkan/menonaktifkannya lewat `enabled`. */
  builtin?: boolean
  enabled?: boolean
  // Field lain yang disimpan backend ikut dikirim kembali apa adanya.
  [key: string]: unknown
}

export interface ChecklistVersion {
  id: string
  nama_versi: string
  screening_1_items: ChecklistItem[] | null
  screening_2_items: ChecklistItem[] | null
  is_active: boolean
  /** Screening 1 punya item aktif dan Screening 2 terisi. */
  is_complete?: boolean
  /** Sudah dipakai review: isinya terkunci. */
  in_use?: boolean
  created_by: string
  created_at: string
}

const BASE = '/api/v1/checklists'

export async function getChecklist(id: string): Promise<ChecklistVersion> {
  return (await apiClient.get<ChecklistVersion>(`${BASE}/${id}`)).data
}

