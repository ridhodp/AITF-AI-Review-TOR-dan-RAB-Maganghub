// Pencocok route untuk lapisan data contoh. Hanya dimuat lewat import() dinamis di mode dev.
import { AxiosError, type AxiosAdapter, type AxiosResponse, type InternalAxiosRequestConfig } from 'axios'

export const PASS = Symbol('teruskan ke backend')

export type MockReply = { status: number; data?: unknown; headers?: Record<string, string> }

export type MockRequest = {
  method: string
  path: string
  params: Record<string, string>
  query: URLSearchParams
  body: unknown
  /** Kirim request yang sama ke backend asli (untuk overlay yang menggabungkan data). */
  pass: () => Promise<AxiosResponse>
  /** GET lain ke backend asli dengan token yang sama, path tanpa /api/v1. */
  backend: (path: string) => Promise<AxiosResponse>
}

export interface MockRoute {
  method: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  /** Tanpa prefix /api/v1; parameter ditulis `:nama`. */
  path: string
  /** Bagian di docs/api/contract.md. */
  section: string
  /** `contoh`: endpoint belum ada di backend. `overlay`: endpoint ada, tetapi id-nya milik data contoh. */
  kind: 'contoh' | 'overlay'
  handle: (req: MockRequest) => MockReply | typeof PASS | Promise<MockReply | typeof PASS>
}

export const ok = (data: unknown, status = 200, headers?: Record<string, string>): MockReply => ({ status, data, headers })
export const fail = (status: number, detail: string, extra: Record<string, unknown> = {}): MockReply => ({ status, data: { detail, ...extra } })

const PREFIX = '/api/v1'

function compile(path: string): RegExp {
  return new RegExp(`^${path.replace(/:(\w+)/g, '(?<$1>[^/]+)')}$`)
}

function parseBody(data: unknown): unknown {
  if (typeof data !== 'string') return data
  try {
    return JSON.parse(data)
  } catch {
    return data
  }
}

/** Adapter asli mengembalikan teks mentah; axios baru mengurai JSON sesudah adapter. Handler butuh objeknya. */
function parsed(response: AxiosResponse): AxiosResponse {
  if (typeof response.data === 'string') {
    try {
      response.data = JSON.parse(response.data)
    } catch {
      // bukan JSON: biarkan apa adanya
    }
  }
  return response
}

function respond(config: InternalAxiosRequestConfig, reply: MockReply): AxiosResponse {
  // Salinan, seperti JSON lewat jaringan: halaman tidak boleh memegang objek milik penyimpanan mock.
  const data = reply.data instanceof Blob || reply.data === undefined ? reply.data ?? null : JSON.parse(JSON.stringify(reply.data))
  const response: AxiosResponse = {
    data,
    status: reply.status,
    statusText: String(reply.status),
    headers: reply.headers ?? {},
    config,
    request: {},
  }
  const valid = config.validateStatus ? config.validateStatus(reply.status) : reply.status >= 200 && reply.status < 300
  if (valid) return response
  // Bentuk sama dengan error dari backend: errorMessage() dan setiap halaman tidak perlu tahu bedanya.
  const code = reply.status >= 500 ? AxiosError.ERR_BAD_RESPONSE : AxiosError.ERR_BAD_REQUEST
  throw new AxiosError(`Request failed with status code ${reply.status}`, code, config, {}, response)
}

export function createMockAdapter(routes: MockRoute[], real: AxiosAdapter, latencyMs = 0): AxiosAdapter {
  const compiled = routes.map((route) => ({ route, pattern: compile(route.path) }))

  return async (config) => {
    const url = new URL(config.url ?? '', config.baseURL || 'http://lokal')
    if (!url.pathname.startsWith(PREFIX)) return real(config)
    const path = url.pathname.slice(PREFIX.length)
    const method = (config.method ?? 'get').toUpperCase()

    for (const { route, pattern } of compiled) {
      if (route.method !== method) continue
      const match = pattern.exec(path)
      if (!match) continue
      const query = new URLSearchParams(url.search)
      for (const [key, value] of Object.entries((config.params ?? {}) as Record<string, unknown>)) {
        if (value !== undefined && value !== null && value !== '') query.set(key, String(value))
      }
      let reply: MockReply | typeof PASS
      try {
        reply = await route.handle({
          method, path, params: { ...match.groups }, query, body: parseBody(config.data),
          pass: async () => parsed(await real(config)),
          backend: async (other) => parsed(await real({ ...config, method: 'get', url: `${PREFIX}${other}`, params: undefined, data: undefined })),
        })
      } catch (err) {
        // Error dari backend asli (lewat pass/backend) diteruskan apa adanya.
        if (err instanceof AxiosError) throw err
        // Bug di handler: tampilkan sebagai 500 yang jelas, bukan "tidak dapat terhubung".
        console.error(`[data contoh] ${method} ${route.path} gagal`, err)
        reply = fail(500, `Data contoh gagal menjawab ${method} ${route.path}: ${err instanceof Error ? err.message : String(err)}`)
      }
      if (reply === PASS) return real(config)
      if (latencyMs) await new Promise((resolve) => setTimeout(resolve, latencyMs))
      return respond(config, reply)
    }
    return real(config)
  }
}
