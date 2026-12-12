/**
 * Unit tests untuk src/api/client.ts
 *
 * Verifikasi:
 * 1. Access token dilampirkan ke setiap request via Authorization header
 * 2. Jika respons 401, client mencoba refresh token dan mengulang request
 * 3. Jika refresh token gagal, logout handler dipanggil dan error diteruskan
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import axios from 'axios'
import AxiosMockAdapter from 'axios-mock-adapter'
import {
  apiClient,
  setAuthTokens,
  clearAuthTokens,
  registerLogoutHandler,
  registerTokenHandler,
  getAccessToken,
  getRefreshToken,
} from '../client'

// ─── Setup mock adapter ───────────────────────────────────────────────────────
// Kita perlu mock dua instance: apiClient (untuk request bisnis) dan
// axios default (untuk POST /api/v1/auth/refresh di dalam interceptor).

let mockApi: AxiosMockAdapter
let mockAxios: AxiosMockAdapter

beforeEach(() => {
  mockApi = new AxiosMockAdapter(apiClient)
  // Intercept semua request axios (instance default) untuk endpoint refresh
  mockAxios = new AxiosMockAdapter(axios)
  clearAuthTokens()
})

afterEach(() => {
  mockApi.restore()
  mockAxios.restore()
  vi.restoreAllMocks()
})

// ─── Tests ────────────────────────────────────────────────────────────────────

describe('apiClient — request interceptor', () => {
  it('melampirkan access token ke header Authorization', async () => {
    setAuthTokens({ access_token: 'test-access-token', refresh_token: 'test-refresh-token' })

    mockApi.onGet('/api/users').reply(200, { data: [] })

    const response = await apiClient.get('/api/users')

    const requestHeaders = mockApi.history.get[0]?.headers as Record<string, string>
    expect(requestHeaders['Authorization']).toBe('Bearer test-access-token')
    expect(response.status).toBe(200)
  })

  it('tidak melampirkan header Authorization jika tidak ada token', async () => {
    mockApi.onGet('/api/users').reply(200, [])

    await apiClient.get('/api/users')

    const requestHeaders = mockApi.history.get[0]?.headers as Record<string, string>
    expect(requestHeaders['Authorization']).toBeUndefined()
  })
})

describe('apiClient — response interceptor (auto-refresh on 401)', () => {
  it('jika 401, melakukan refresh dan mengulang request asli', async () => {
    setAuthTokens({
      access_token: 'old-access-token',
      refresh_token: 'valid-refresh-token',
    })

    // Respons pertama: 401; respons kedua (retry): 200
    let callCount = 0
    mockApi.onGet('/api/protected').reply(() => {
      callCount++
      if (callCount === 1) return [401, { detail: 'Token kadaluarsa' }]
      return [200, { data: 'protected resource' }]
    })

    // Mock endpoint refresh di axios default — gunakan URL lengkap agar cocok dengan
    // BASE_URL yang digunakan interceptor (http://localhost:8000 dari import.meta.env fallback)
    mockAxios.onPost('http://localhost:8000/api/v1/auth/refresh').reply(200, {
      access_token: 'new-access-token',
      refresh_token: 'new-refresh-token',
    })

    const onTokens = vi.fn()
    registerTokenHandler(onTokens)

    const response = await apiClient.get('/api/protected')

    expect(response.status).toBe(200)
    // Token baru diteruskan ke store agar tersimpan dan bertahan setelah muat ulang
    expect(onTokens).toHaveBeenCalledWith({ access_token: 'new-access-token', refresh_token: 'new-refresh-token' })
    expect(getAccessToken()).toBe('new-access-token')
    expect(getRefreshToken()).toBe('new-refresh-token')
    // Request diulang sehingga total 2 kali
    expect(callCount).toBe(2)
  })

  it('jika refresh gagal, memanggil logout handler dan meneruskan error', async () => {
    setAuthTokens({
      access_token: 'old-access-token',
      refresh_token: 'expired-refresh-token',
    })

    const logoutHandler = vi.fn()
    registerLogoutHandler(logoutHandler)

    mockApi.onGet('/api/protected').reply(401, { detail: 'Unauthorized' })
    mockAxios.onPost('http://localhost:8000/api/v1/auth/refresh').reply(401, { detail: 'Refresh token kadaluarsa' })

    await expect(apiClient.get('/api/protected')).rejects.toThrow()

    expect(logoutHandler).toHaveBeenCalledOnce()
    expect(getAccessToken()).toBeNull()
    expect(getRefreshToken()).toBeNull()
  })

  it('tidak mencoba refresh untuk endpoint /api/v1/auth/refresh itu sendiri', async () => {
    setAuthTokens({ access_token: 'token', refresh_token: 'refresh' })

    mockApi.onPost('/api/v1/auth/refresh').reply(401, { detail: 'Tidak valid' })

    await expect(apiClient.post('/api/v1/auth/refresh', {})).rejects.toMatchObject({
      response: { status: 401 },
    })

    // Pastikan tidak ada loop — hanya satu call ke endpoint refresh
    expect(mockApi.history.post.length).toBe(1)
  })
})

describe('setAuthTokens / clearAuthTokens', () => {
  it('menyimpan dan menghapus token dengan benar', () => {
    setAuthTokens({ access_token: 'acc', refresh_token: 'ref' })
    expect(getAccessToken()).toBe('acc')
    expect(getRefreshToken()).toBe('ref')

    clearAuthTokens()
    expect(getAccessToken()).toBeNull()
    expect(getRefreshToken()).toBeNull()
  })

  it('menolak semua request yang mengantre bila refresh gagal', async () => {
    setAuthTokens({ access_token: 'old', refresh_token: 'dead' })
    mockApi.onGet('/api/a').reply(401, { detail: 'x' })
    mockApi.onGet('/api/b').reply(401, { detail: 'x' })
    mockAxios.onPost('http://localhost:8000/api/v1/auth/refresh').reply(401, { detail: 'x' })

    const settled = await Promise.race([
      Promise.allSettled([apiClient.get('/api/a'), apiClient.get('/api/b')]),
      new Promise((resolve) => setTimeout(() => resolve('menggantung'), 500)),
    ])

    expect(settled).not.toBe('menggantung')
    expect((settled as PromiseSettledResult<unknown>[]).map((item) => item.status)).toEqual(['rejected', 'rejected'])
  })
})
