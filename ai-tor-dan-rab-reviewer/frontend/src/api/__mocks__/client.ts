// Dipakai otomatis oleh vi.mock('.../api/client') tanpa factory.
import { vi } from 'vitest'

const apiClient = { get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn(), delete: vi.fn() }

export const setAuthTokens = vi.fn()
export const clearAuthTokens = vi.fn()
export const registerLogoutHandler = vi.fn()
export const registerTokenHandler = vi.fn()
// Opsi unggahan: cukup bentuknya; tes memanggil onUploadProgress sendiri bila perlu.
export const multipart = vi.fn((onProgress?: (fraction: number) => void) => ({
  headers: { 'Content-Type': undefined },
  timeout: 0,
  onUploadProgress: onProgress && ((event: { loaded: number; total?: number }) => event.total && onProgress(event.loaded / event.total)),
}))
export { apiClient }
export default apiClient
