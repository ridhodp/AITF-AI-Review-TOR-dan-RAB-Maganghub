import type { AuthUser, UserRole } from '../hooks/useAuth'
import apiClient from './client'
import { withTotal } from './paging'

export interface User extends AuthUser {
  created_at: string | null
  updated_at: string | null
}

export interface UserInput {
  username: string
  password: string
  role: UserRole
  unit_eselon1_code: string | null
  unit_eselon1_name: string | null
  unit_eselon2_code: string | null
  unit_eselon2_name: string | null
}

export type UserPatch = Partial<UserInput> & { is_active?: boolean }

const BASE = '/api/v1/users'

/** Satu halaman akun (kontrak §3.2); `total` dari `X-Total-Count`. */
export async function listUsers({ role, ...page }: { role?: UserRole; limit: number; offset: number }) {
  return withTotal(await apiClient.get<User[]>(BASE, { params: role ? { role, ...page } : page }))
}

export async function createUser(input: UserInput): Promise<User> {
  return (await apiClient.post<User>(BASE, input)).data
}

export async function updateUser(id: string, patch: UserPatch): Promise<User> {
  return (await apiClient.put<User>(`${BASE}/${id}`, patch)).data
}

/** Backend menonaktifkan (bukan menghapus) dan mencabut sesi akun. */
export async function deactivateUser(id: string): Promise<void> {
  await apiClient.delete(`${BASE}/${id}`)
}

/** Hapus akun permanen. Ditolak (409) bila akun punya pengajuan atau riwayat, atau akun sendiri. */
export async function deleteUser(id: string): Promise<void> {
  await apiClient.delete(`${BASE}/${id}`, { params: { permanent: true } })
}