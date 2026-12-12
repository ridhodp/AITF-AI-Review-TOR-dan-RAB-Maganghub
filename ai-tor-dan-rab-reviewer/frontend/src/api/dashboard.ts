// Ringkasan dashboard satu tahun anggaran (kontrak §3.4.3).
import apiClient from './client'

export type ActiveCount = { total: number; active: number; inactive: number }

export type UnitSummary = {
  unit_eselon1_code: string | null
  unit_eselon1_name: string | null
  unit_eselon2_code: string | null
  unit_eselon2_name: string | null
  total: number
  lolos: number
  tidak_lolos: number
  dalam_proses: number
}

export type Dashboard = {
  fiscal_year: number | null  // null = semua tahun
  requests: { total: number; menunggu_verifikasi: number; lolos: number; tidak_lolos: number; dalam_proses: number }
  /** Hanya untuk ROCAN; Satker menerima null. */
  master_data: Record<'checklist' | 'reference_documents' | 'categories' | 'master_ro', ActiveCount> | null
  units: UnitSummary[] | null
  /** Usulan baru per hari WIB, hanya hari yang ada pengajuannya. */
  daily: { date: string; count: number }[]
}

export const DASHBOARD_KEY = ['dashboard']

/** `fiscalYear` kosong = semua tahun anggaran. */
export async function getDashboard(fiscalYear?: number): Promise<Dashboard> {
  return (await apiClient.get<Dashboard>('/api/v1/dashboard', { params: { fiscal_year: fiscalYear } })).data
}
