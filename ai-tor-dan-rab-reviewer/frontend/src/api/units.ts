// Unit kerja (Eselon I) dan satuan kerja (Eselon II) yang dikelola ROCAN.
import apiClient from './client'

export interface Eselon2 {
  id: string
  eselon1_id: string
  code: string
  name: string
}

export interface Eselon1 {
  id: string
  code: string
  name: string
  eselon2: Eselon2[]
}

export type UnitInput = { code: string; name: string }

export const UNITS_KEY = ['units']

const BASE = '/api/v1/units'

/** Kode tampilan mengikuti induk saat ini, termasuk untuk kode lama yang sudah memiliki awalan. */
export function formatEselon2Code(parentCode: string, childCode: string): string {
  return `${parentCode}.${childCode.replace(/^\d{2}\.(?=\d{2}$)/, '')}`
}

/** Unit kerja beserta satuan kerja di bawahnya, urut kode. */
export async function listUnits(): Promise<Eselon1[]> {
  return (await apiClient.get<Eselon1[]>(BASE)).data
}

/** Tanpa `id`: tambah. Dengan `id`: ubah; akun Satker dan baris Master RO dengan unit ini ikut diperbarui. */
export async function saveEselon1(input: UnitInput, id?: string): Promise<Eselon1> {
  const url = `${BASE}/eselon1`
  return (id ? await apiClient.put<Eselon1>(`${url}/${id}`, input) : await apiClient.post<Eselon1>(url, input)).data
}

export async function saveEselon2(input: UnitInput & { eselon1_id: string }, id?: string): Promise<Eselon2> {
  const url = `${BASE}/eselon2`
  return (id ? await apiClient.put<Eselon2>(`${url}/${id}`, input) : await apiClient.post<Eselon2>(url, input)).data
}

/** Ditolak (409) bila unit kerja masih punya satuan kerja, atau unit dipakai akun atau Master RO. */
export async function deleteEselon1(id: string): Promise<void> {
  await apiClient.delete(`${BASE}/eselon1/${id}`)
}

/** Ditolak (409) bila satuan kerja dipakai akun atau Master RO. */
export async function deleteEselon2(id: string): Promise<void> {
  await apiClient.delete(`${BASE}/eselon2/${id}`)
}
