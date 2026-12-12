/**
 * Auth store (zustand), disimpan di sessionStorage agar muat ulang halaman
 * tidak mengeluarkan pengguna.
 */
import { create } from 'zustand'
import { createJSONStorage, persist } from 'zustand/middleware'
import apiClient, {
  clearAuthTokens,
  registerLogoutHandler,
  registerTokenHandler,
  setAuthTokens,
  type TokenPair,
} from '../api/client'

export type UserRole = 'super_admin' | 'rocan' | 'satker'

export interface AuthUser {
  id: string
  username: string
  role: UserRole
  is_active: boolean
  unit_eselon1_code: string | null
  unit_eselon1_name: string | null
  unit_eselon2_code: string | null
  unit_eselon2_name: string | null
}

export interface AuthState {
  user: AuthUser | null
  accessToken: string | null
  refreshToken: string | null
  isAuthenticated: boolean
  /** Sesi berakhir sendiri (refresh token ditolak), bukan karena pengguna menekan Keluar. Tidak disimpan. */
  sessionExpired: boolean
  login: (username: string, password: string) => Promise<void>
  logout: () => void
  /** Ganti pasangan token sesi ini (mis. sesudah ubah kata sandi). */
  setTokens: (tokens: TokenPair) => void
}

const SIGNED_OUT = { user: null, accessToken: null, refreshToken: null, isAuthenticated: false }

export const ROLE_LABEL: Record<UserRole, string> = {
  satker: 'Satuan Kerja',
  rocan: 'ROCAN',
  super_admin: 'Super Admin',
}

export function homeFor(role: UserRole): string {
  return role === 'super_admin' ? '/akun' : '/dashboard'
}

export const useAuth = create<AuthState>()(
  persist(
    (set, get) => {
      const clear = () => {
        clearAuthTokens()
        set(SIGNED_OUT)
      }
      // Refresh gagal: sesi sudah mati di server, cukup bersihkan state lokal dan beri tahu halaman masuk.
      registerLogoutHandler(() => {
        clear()
        set({ sessionExpired: true })
      })
      registerTokenHandler((tokens) => set({ accessToken: tokens.access_token, refreshToken: tokens.refresh_token }))

      return {
        ...SIGNED_OUT,
        sessionExpired: false,

        login: async (username, password) => {
          const { data: tokens } = await apiClient.post<TokenPair>('/api/v1/auth/login', { username, password })
          setAuthTokens(tokens)
          try {
            const { data: user } = await apiClient.get<AuthUser>('/api/v1/auth/me')
            set({ user, accessToken: tokens.access_token, refreshToken: tokens.refresh_token, isAuthenticated: true, sessionExpired: false })
          } catch (err) {
            clear()
            throw err
          }
        },

        logout: () => {
          const refreshToken = get().refreshToken
          // Gagal mencabut sesi tidak boleh menahan pengguna; token kedaluwarsa sendiri.
          if (refreshToken) apiClient.post('/api/v1/auth/logout', { refresh_token: refreshToken }).catch(() => {})
          clear()
          set({ sessionExpired: false })
        },

        setTokens: (tokens) => {
          setAuthTokens(tokens)
          set({ accessToken: tokens.access_token, refreshToken: tokens.refresh_token })
        },
      }
    },
    {
      name: 'auth-storage',
      storage: createJSONStorage(() => sessionStorage),
      partialize: ({ user, accessToken, refreshToken, isAuthenticated }) => ({ user, accessToken, refreshToken, isAuthenticated }),
      onRehydrateStorage: () => (state) => {
        if (state?.accessToken && state?.refreshToken) {
          setAuthTokens({ access_token: state.accessToken, refresh_token: state.refreshToken })
        }
      },
    },
  ),
)
