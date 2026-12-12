import axios, { type AxiosAdapter, type AxiosResponse } from 'axios'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMockAdapter, fail, ok, PASS, type MockRoute } from '../router'

function realAdapter(): AxiosAdapter & ReturnType<typeof vi.fn> {
  return vi.fn(async (config) => ({ data: { dari: 'backend' }, status: 200, statusText: 'OK', headers: {}, config }) as AxiosResponse) as never
}

function client(routes: MockRoute[], real = realAdapter()) {
  const instance = axios.create({ headers: { 'Content-Type': 'application/json' } })
  instance.defaults.adapter = createMockAdapter(routes, real)
  return { instance, real }
}

describe('createMockAdapter', () => {
  let seen: unknown[]
  beforeEach(() => { seen = [] })

  const routes: MockRoute[] = [
    {
      method: 'GET', path: '/master-data/datasets/:id/issues', section: '3.3.3', kind: 'contoh',
      handle: (req) => { seen.push(req.params, req.query.get('fiscal_year')); return ok([{ row_number: 2 }]) },
    },
    { method: 'POST', path: '/master-data/datasets', section: '3.3.3', kind: 'contoh', handle: (req) => { seen.push(req.body); return ok({ id: 'd1' }, 201) } },
    { method: 'GET', path: '/review-requests/:id', section: '3.4.2', kind: 'overlay', handle: (req) => (req.params.id.startsWith('contoh-') ? ok({ id: req.params.id }) : PASS) },
    { method: 'POST', path: '/review-requests/:id/retry-review', section: '3.5', kind: 'contoh', handle: () => fail(409, 'Hanya pengajuan gagal yang dapat direviu ulang') },
  ]

  it('answers a matching route with its path params and query', async () => {
    const { instance, real } = client(routes)
    const { data, status } = await instance.get('/api/v1/master-data/datasets/d1/issues', { params: { fiscal_year: 2026 } })

    expect(status).toBe(200)
    expect(data).toEqual([{ row_number: 2 }])
    expect(seen).toEqual([{ id: 'd1' }, '2026'])
    expect(real).not.toHaveBeenCalled()
  })

  it('hands the parsed JSON body to the handler', async () => {
    const { instance } = client(routes)
    await instance.post('/api/v1/master-data/datasets', { fiscal_year: 2026 })
    expect(seen).toEqual([{ fiscal_year: 2026 }])
  })

  it('sends unmatched requests to the backend', async () => {
    const { instance, real } = client(routes)
    const { data } = await instance.get('/api/v1/users')
    expect(data).toEqual({ dari: 'backend' })
    expect(real).toHaveBeenCalledTimes(1)
  })

  it('sends a request to the backend when the handler passes', async () => {
    const { instance, real } = client(routes)
    const sample = await instance.get('/api/v1/review-requests/contoh-1')
    const backend = await instance.get('/api/v1/review-requests/1234')

    expect(sample.data).toEqual({ id: 'contoh-1' })
    expect(backend.data).toEqual({ dari: 'backend' })
    expect(real).toHaveBeenCalledTimes(1)
  })

  it('rejects an error reply the way the backend does', async () => {
    const { instance } = client(routes)
    const error = await instance.post('/api/v1/review-requests/r1/retry-review').catch((err) => err)

    expect(axios.isAxiosError(error)).toBe(true)
    expect(error.response.status).toBe(409)
    expect(error.response.data).toEqual({ detail: 'Hanya pengajuan gagal yang dapat direviu ulang' })
  })

  it('also matches a full URL with a base URL', async () => {
    const { instance, real } = client(routes)
    instance.defaults.baseURL = 'http://localhost:8000'
    await instance.get('/api/v1/master-data/datasets/d9/issues')
    expect(seen[0]).toEqual({ id: 'd9' })
    expect(real).not.toHaveBeenCalled()
  })

  it('replies with a copy so callers cannot change the stored data', async () => {
    const stored = { items: [{ status: 'Sesuai' }] }
    const { instance } = client([{ method: 'GET', path: '/data', section: '-', kind: 'contoh', handle: () => ok(stored) }])
    const { data } = await instance.get('/api/v1/data')
    data.items[0].status = 'diubah'
    expect(stored.items[0].status).toBe('Sesuai')
  })

  it('reports a failing handler as a clear 500 instead of a connection error', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    const { instance } = client([{ method: 'GET', path: '/rusak', section: '-', kind: 'contoh', handle: () => { throw new TypeError('x is undefined') } }])
    const error = await instance.get('/api/v1/rusak').catch((err) => err)
    expect(error.response.status).toBe(500)
    expect(error.response.data.detail).toContain('x is undefined')
  })

  it('gives handlers the parsed JSON of a backend reply, as the real adapter returns raw text', async () => {
    const raw: AxiosAdapter = async (config) => ({ data: '[{"id":"b1"}]', status: 200, statusText: 'OK', headers: { 'content-type': 'application/json' }, config }) as AxiosResponse
    const { instance } = client([{
      method: 'GET', path: '/gabung', section: '-', kind: 'overlay',
      handle: async ({ pass, backend }) => ok({ list: (await pass()).data, one: (await backend('/lain')).data }),
    }], raw as never)
    const { data } = await instance.get('/api/v1/gabung')
    expect(data).toEqual({ list: [{ id: 'b1' }], one: [{ id: 'b1' }] })
  })
})
