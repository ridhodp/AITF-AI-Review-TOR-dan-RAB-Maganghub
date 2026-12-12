import apiClient, { type TokenPair } from './client'

export const MIN_PASSWORD = 8
export const MAX_PASSWORD = 128

/** Mengganti kata sandi sendiri. Backend mencabut semua sesi lain dan mengembalikan token baru. */
export async function changePassword(currentPassword: string, newPassword: string): Promise<TokenPair> {
  const body = { current_password: currentPassword, new_password: newPassword }
  return (await apiClient.post<TokenPair>('/api/v1/auth/change-password', body)).data
}
