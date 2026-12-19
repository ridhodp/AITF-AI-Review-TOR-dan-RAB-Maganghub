/**
 * Axios HTTP client dengan interceptor JWT.
 *
 * - Request interceptor: melampirkan access token dari auth store ke header Authorization.
 * - Response interceptor: jika respons 401, mencoba refresh token secara otomatis;
 *   jika refresh berhasil, mengulang request asli; jika gagal, logout pengguna.
 *
 * Requirements: 1.1 (autentikasi), 1.4 (antarmuka Bahasa Indonesia)
 */

import axios, { type AxiosError, type AxiosInstance, type InternalAxiosRequestConfig } from 'axios'

// ─── Types ───────────────────────────────────────────────────────────────────

export interface TokenPair {
  access_token: string
  refresh_token: string
}

/**
 * Callback yang dipanggil saat token berhasil di-refresh agar semua subscriber
 * yang tertunda bisa melanjutkan request-nya.
 */
type RefreshSubscriber = { resolve: (accessToken: string) => void; reject: (error: unknown) => void }

// ─── Konfigurasi dasar ───────────────────────────────────────────────────────

// `npm run dev`: origin yang sama, vite.config.ts meneruskan /api ke backend.
// Build lain memakai VITE_API_BASE_URL (image Docker mengosongkannya; nginx yang meneruskan).
// Mode demo portofolio juga memakai origin yang sama: jawabannya rekaman (src/demo), bukan backend.
const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? (['development', 'demo'].includes(import.meta.env.MODE) ? '' : 'http://localhost:8000')

// ─── Shared refresh state (singleton per modul) ──────────────────────────────

let isRefreshing = false
let refreshSubscribers: RefreshSubscriber[] = []

function subscribeTokenRefresh(cb: RefreshSubscriber): void {
  refreshSubscribers.push(cb)
}

function notifySubscribers(accessToken: string): void {
  refreshSubscribers.forEach((cb) => cb.resolve(accessToken))
  refreshSubscribers = []
}

// ─── Auth store helpers ──────────────────────────────────────────────────────
// Implementasi ringan yang menyimpan token di memori.
// useAuth hook (src/hooks/useAuth.ts) akan mengelola state ini via zustand;
// client mengaksesnya melalui fungsi-fungsi di bawah agar tidak ada circular import.

let _accessToken: string | null = null
let _refreshToken: string | null = null
let _onLogout: (() => void) | null = null
let _onTokens: ((tokens: TokenPair) => void) | null = null

/**
 * Daftarkan token aktif. Dipanggil oleh useAuth setelah login berhasil.
 */
export function setAuthTokens(tokens: TokenPair): void {
  _accessToken = tokens.access_token
  _refreshToken = tokens.refresh_token
}

/**
 * Hapus token. Dipanggil oleh useAuth saat logout.
 */
export function clearAuthTokens(): void {
  _accessToken = null
  _refreshToken = null
}

/**
 * Daftarkan callback logout agar client dapat memicu logout global
 * ketika refresh token gagal.
 */
export function registerLogoutHandler(handler: () => void): void {
  _onLogout = handler
}

/**
 * Daftarkan callback yang menerima token hasil refresh, agar store dapat
 * menyimpannya (refresh token dirotasi; token lama tidak berlaku setelah muat ulang).
 */
export function registerTokenHandler(handler: (tokens: TokenPair) => void): void {
  _onTokens = handler
}

export function getAccessToken(): string | null {
  return _accessToken
}

export function getRefreshToken(): string | null {
  return _refreshToken
}

// ─── Axios instance ──────────────────────────────────────────────────────────

export const apiClient: AxiosInstance = axios.create({
  baseURL: BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
  timeout: 30_000,
})

// ─── Request interceptor: lampirkan access token ─────────────────────────────

apiClient.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    const token = getAccessToken()
    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }
    return config
  },
  (error: AxiosError) => Promise.reject(error),
)

// ─── Response interceptor: auto-refresh on 401 ───────────────────────────────

apiClient.interceptors.response.use(
  // Respons sukses — teruskan langsung
  (response) => response,

  // Respons error
  async (error: AxiosError) => {
    const originalRequest = error.config as InternalAxiosRequestConfig & {
      _retry?: boolean
    }

    // Hanya tangani 401 dan hindari loop tak terbatas
    const is401 = error.response?.status === 401
    const alreadyRetried = originalRequest._retry === true
    const isRefreshEndpoint = originalRequest.url?.includes('/api/v1/auth/refresh')

    if (!is401 || alreadyRetried || isRefreshEndpoint) {
      return Promise.reject(error)
    }

    originalRequest._retry = true

    // Jika refresh sudah berjalan, antri request dan tunggu
    if (isRefreshing) {
      return new Promise<string>((resolve, reject) => {
        subscribeTokenRefresh({ resolve, reject })
      }).then((newAccessToken) => {
        originalRequest.headers.Authorization = `Bearer ${newAccessToken}`
        return apiClient(originalRequest)
      })
    }

    // Mulai proses refresh
    isRefreshing = true

    try {
      const refreshToken = getRefreshToken()
      if (!refreshToken) {
        throw new Error('Tidak ada refresh token')
      }

      // Gunakan axios biasa (bukan apiClient) agar tidak terkena interceptor ini lagi
      const { data } = await axios.post<TokenPair>(
        `${BASE_URL}/api/v1/auth/refresh`,
        { refresh_token: refreshToken },
      )

      setAuthTokens(data)
      _onTokens?.(data)
      notifySubscribers(data.access_token)

      // Ulangi request asli dengan token baru
      originalRequest.headers.Authorization = `Bearer ${data.access_token}`
      return apiClient(originalRequest)
    } catch {
      // Refresh gagal — logout pengguna
      clearAuthTokens()
      // Tanpa ini request yang mengantre menggantung selamanya dan halaman terus "memuat".
      refreshSubscribers.forEach((cb) => cb.reject(error))
      refreshSubscribers = []
      _onLogout?.()
      return Promise.reject(error)
    } finally {
      isRefreshing = false
    }
  },
)

/** Opsi unggahan multipart: boundary ditulis browser, tanpa batas waktu, dan melaporkan kemajuan (0–1). */
export function multipart(onProgress?: (fraction: number) => void) {
  return {
    headers: { 'Content-Type': undefined },
    timeout: 0,
    onUploadProgress: onProgress && ((event: { loaded: number; total?: number }) => {
      if (event.total) onProgress(event.loaded / event.total)
    }),
  }
}

export default apiClient
