import { describe, expect, it } from 'vitest'
import { errorMessage, isMissingEndpoint } from '../errors'

describe('errorMessage', () => {
  it('returns a string detail as is', () => {
    expect(errorMessage({ response: { data: { detail: 'Username sudah dipakai' } } })).toBe('Username sudah dipakai')
  })

  it('returns the first message of a validation list', () => {
    expect(errorMessage({ response: { data: { detail: [{ msg: 'Wajib diisi', loc: ['body', 'nama'] }] } } })).toBe('Wajib diisi')
  })

  it('reports a connection problem when there is no response', () => {
    expect(errorMessage(new Error('Network Error'))).toBe('Tidak dapat terhubung ke server')
  })

  it('recognises an endpoint the backend does not have yet', () => {
    expect(isMissingEndpoint({ response: { status: 404, data: { detail: 'Not Found' } } })).toBe(true)
    expect(isMissingEndpoint({ response: { status: 405, data: { detail: 'Method Not Allowed' } } })).toBe(true)
    expect(isMissingEndpoint({ response: { status: 404, data: { detail: 'Pengajuan tidak ditemukan' } } })).toBe(false)
    expect(isMissingEndpoint(new Error('Network Error'))).toBe(false)
  })
})
