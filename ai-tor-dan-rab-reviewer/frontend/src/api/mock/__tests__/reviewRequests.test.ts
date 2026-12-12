import axios, { AxiosError, type AxiosResponse } from 'axios'
import { describe, expect, it, vi } from 'vitest'
import { request as backendRequest } from '../../../test-fixtures'
import { signIn, testUser } from '../../../test-utils'
import type { Progress } from '../../reviewRequests'
import { createMockAdapter } from '../router'
import { REVIEW_REQUEST_ROUTES } from '../routes/reviewRequests'

vi.mock('../../client')

function api() {
  const instance = axios.create()
  instance.defaults.adapter = createMockAdapter(REVIEW_REQUEST_ROUTES, async (config) => {
    if (new URL(config.url!, 'http://x').pathname === '/api/v1/review-requests/b1') {
      return { data: backendRequest({ id: 'b1', status: 'menunggu_review' }), status: 200, statusText: 'OK', headers: {}, config } as AxiosResponse
    }
    throw new AxiosError('Not Found', 'ERR_BAD_REQUEST', config, {}, { status: 404, data: { detail: 'Pengajuan tidak ditemukan' }, statusText: '', headers: {}, config } as AxiosResponse)
  })
  return instance
}

describe('pipeline sample data', () => {
  it('reports a backend request as not started', async () => {
    signIn(testUser('rocan'))
    const { data } = await api().get<Progress>('/api/v1/review-requests/b1/progress')
    expect(data).toMatchObject({ review_request_id: 'b1', run_id: null, request_status: 'menunggu_review' })
    expect(data.stages).toHaveLength(8)
    expect(data.stages.every((stage) => stage.status === 'menunggu')).toBe(true)
  })

  it('passes on the backend answer for a request that cannot be read', async () => {
    signIn(testUser('satker'))
    const error = await api().get('/api/v1/review-requests/lain/progress').catch((err) => err)
    expect(error.response.status).toBe(404)
  })

  it('says the pipeline is not available yet when ROCAN retries', async () => {
    signIn(testUser('rocan'))
    const error = await api().post('/api/v1/review-requests/b1/retry-review').catch((err) => err)
    expect(error.response.status).toBe(503)
  })

  it('lets only ROCAN retry', async () => {
    signIn(testUser('satker'))
    const error = await api().post('/api/v1/review-requests/b1/retry-review').catch((err) => err)
    expect(error.response.status).toBe(403)
  })
})
