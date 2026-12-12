import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient, { registerLogoutHandler, registerTokenHandler } from '../../api/client'
import { homeFor, useAuth } from '../useAuth'

vi.mock('../../api/client')

const me = { id: '1', username: 'Rani01', nama: 'Rani', role: 'rocan', email: null, is_active: true }

// Ditangkap sebelum clearAllMocks: store mendaftarkan handler satu kali saat modul dimuat.
const onForcedLogout = vi.mocked(registerLogoutHandler).mock.calls[0]?.[0]
const onTokens = vi.mocked(registerTokenHandler).mock.calls[0]?.[0]

describe('useAuth', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    useAuth.setState({ user: null, accessToken: null, refreshToken: null, isAuthenticated: false })
  })

  it('logs in, then loads the user from /auth/me', async () => {
    vi.mocked(apiClient.post).mockResolvedValue({ data: { access_token: 'a', refresh_token: 'r' } })
    vi.mocked(apiClient.get).mockResolvedValue({ data: me })

    await useAuth.getState().login('Rani01', 'rahasia123')

    expect(apiClient.post).toHaveBeenCalledWith('/api/v1/auth/login', { username: 'Rani01', password: 'rahasia123' })
    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/auth/me')
    expect(useAuth.getState().user?.username).toBe('Rani01')
    expect(useAuth.getState().isAuthenticated).toBe(true)
  })

  it('stays signed out when /auth/me fails', async () => {
    vi.mocked(apiClient.post).mockResolvedValue({ data: { access_token: 'a', refresh_token: 'r' } })
    vi.mocked(apiClient.get).mockRejectedValue(new Error('boom'))

    await expect(useAuth.getState().login('Rani01', 'x')).rejects.toThrow()
    expect(useAuth.getState().isAuthenticated).toBe(false)
    expect(useAuth.getState().refreshToken).toBeNull()
  })

  it('revokes the session on logout and clears the store', () => {
    vi.mocked(apiClient.post).mockResolvedValue({ data: {} })
    useAuth.setState({ user: me as never, accessToken: 'a', refreshToken: 'r', isAuthenticated: true })

    useAuth.getState().logout()

    expect(apiClient.post).toHaveBeenCalledWith('/api/v1/auth/logout', { refresh_token: 'r' })
    expect(useAuth.getState().user).toBeNull()
  })

  it('sends each role to its first page', () => {
    expect(homeFor('super_admin')).toBe('/akun')
    expect(homeFor('satker')).toBe('/dashboard')
    expect(homeFor('rocan')).toBe('/dashboard')
  })

  it('signs out when the client reports that the session cannot be refreshed', () => {
    useAuth.setState({ user: me as never, accessToken: 'a', refreshToken: 'r', isAuthenticated: true })
    onForcedLogout!()
    expect(useAuth.getState().user).toBeNull()
    expect(useAuth.getState().sessionExpired).toBe(true)
    expect(apiClient.post).not.toHaveBeenCalled()
  })

  it('does not call a manual logout an expired session', () => {
    useAuth.setState({ user: me as never, accessToken: 'a', refreshToken: 'r', isAuthenticated: true, sessionExpired: true })
    vi.mocked(apiClient.post).mockResolvedValue({})
    useAuth.getState().logout()
    expect(useAuth.getState().sessionExpired).toBe(false)
  })

  it('stores rotated tokens so a reload keeps the session', () => {
    useAuth.setState({ user: me as never, accessToken: 'a', refreshToken: 'r', isAuthenticated: true })
    onTokens!({ access_token: 'a2', refresh_token: 'r2' })
    expect(useAuth.getState().refreshToken).toBe('r2')
    expect(JSON.parse(sessionStorage.getItem('auth-storage')!).state.refreshToken).toBe('r2')
  })
})
