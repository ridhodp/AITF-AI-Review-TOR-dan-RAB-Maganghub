// Mode demo untuk portofolio: memutar ulang jawaban API yang direkam dari backend sungguhan (data contoh).
// Hanya ikut ter-build lewat `vite build --mode demo`; build produksi membuangnya (dijaga check-no-mock).
import { AxiosError, type AxiosAdapter, type AxiosInstance, type AxiosResponse, type InternalAxiosRequestConfig } from 'axios'
import { DEMO_ACCOUNTS, type DemoRole } from './accounts'

/** Satu jawaban rekaman: JSON biasa, atau berkas di public/demo/files. */
export type DemoReply = { status: number; data?: unknown; headers?: Record<string, string>; file?: string; type?: string; name?: string }

export interface DemoData {
  /** Kunci: `METHOD /path?query-terurut` tanpa prefix /api/v1. */
  roles: Record<DemoRole, Record<string, DemoReply>>
}

export const DEMO_NOTICE = 'Ini mode demo: perubahan tidak disimpan.'
const PREFIX = '/api/v1'
const ROLES: DemoRole[] = ['satker', 'rocan', 'super_admin']

/** Kunci rekaman, dipakai juga oleh skrip perekam (urutan parameter tidak berpengaruh). */
export function demoKey(method: string, pathname: string, search: string): string {
  // Urutan kode karakter (bukan localeCompare) agar sama dengan skrip perekam di Python.
  const cmp = (p: string, q: string) => (p < q ? -1 : p > q ? 1 : 0)
  const query = [...new URLSearchParams(search)].sort(([a, x], [b, y]) => cmp(a, b) || cmp(x, y))
  const qs = new URLSearchParams(query).toString()
  return `${method.toUpperCase()} ${pathname.slice(PREFIX.length)}${qs ? `?${qs}` : ''}`
}

function roleFromToken(config: InternalAxiosRequestConfig): DemoRole | null {
  const header = String(config.headers?.Authorization ?? '')
  const role = header.replace(/^Bearer demo-/, '') as DemoRole
  return ROLES.includes(role) ? role : null
}

function parseBody(data: unknown): Record<string, unknown> {
  if (typeof data !== 'string') return (data ?? {}) as Record<string, unknown>
  try {
    return JSON.parse(data)
  } catch {
    return {}
  }
}

let noticeTimer: number | undefined
export function showDemoNotice(text = DEMO_NOTICE): void {
  let box = document.getElementById('demo-notice')
  if (!box) {
    box = document.createElement('div')
    box.id = 'demo-notice'
    box.setAttribute('role', 'status')
    document.body.appendChild(box)
  }
  box.textContent = text
  box.classList.add('tampil')
  window.clearTimeout(noticeTimer)
  noticeTimer = window.setTimeout(() => box?.classList.remove('tampil'), 3500)
}

function respond(config: InternalAxiosRequestConfig, status: number, data: unknown, headers: Record<string, string> = {}): AxiosResponse {
  const response: AxiosResponse = { data, status, statusText: String(status), headers, config, request: {} }
  if (status >= 200 && status < 300) return response
  throw new AxiosError(`Request failed with status code ${status}`, AxiosError.ERR_BAD_REQUEST, config, {}, response)
}

/** Daftar pengajuan yang tidak terekam untuk filter tertentu: saring dari daftar terlengkap, seperti backend. */
function filterRequests(replies: Record<string, DemoReply>, query: URLSearchParams): DemoReply | undefined {
  const lists = Object.entries(replies)
    .filter(([k, r]) => k.split('?')[0] === 'GET /review-requests' && Array.isArray(r.data))
    .map(([, r]) => r.data as Record<string, unknown>[])
  if (!lists.length) return undefined
  let rows = lists.reduce((a, b) => (b.length > a.length ? b : a))
  for (const field of ['status', 'proposal_category', 'fiscal_year']) {
    const want = query.get(field)
    if (want) rows = rows.filter((row) => String(row[field]) === want)
  }
  for (const field of ['program_code', 'activity_code', 'kro_code', 'ro_code']) {
    const want = query.get(field)
    if (want) rows = rows.filter((row) => (row.hierarchy_snapshot as Record<string, unknown> | null)?.[field] === want)
  }
  const q = query.get('q')?.toLowerCase()
  if (q) rows = rows.filter((row) => JSON.stringify([row.title, row.hierarchy_snapshot]).toLowerCase().includes(q))
  const offset = Number(query.get('offset') ?? 0)
  const limit = Number(query.get('limit') ?? 50)
  return { status: 200, data: rows.slice(offset, offset + limit), headers: { 'x-total-count': String(rows.length) } }
}

/** Jawaban untuk GET yang tidak terekam persis: rekaman path yang sama dengan parameter paling mirip, atau tidak ada. */
function nearest(replies: Record<string, DemoReply>, key: string, query: URLSearchParams): DemoReply | undefined {
  if (replies[key]) return replies[key]
  const path = key.split('?')[0]
  if (path === 'GET /review-requests') return filterRequests(replies, query)
  let best: DemoReply | undefined
  let bestScore = -1
  for (const [k, reply] of Object.entries(replies)) {
    if (k.split('?')[0] !== path) continue
    const params = new URLSearchParams(k.split('?')[1] ?? '')
    let score = 0
    params.forEach((value, name) => { if (query.get(name) === value) score += 1 })
    if (score > bestScore) [best, bestScore] = [reply, score]
  }
  return best
}

export function createDemoAdapter(client: AxiosInstance, data: DemoData): AxiosAdapter {
  return async (config) => {
    const url = new URL(client.getUri(config), window.location.origin)
    const method = (config.method ?? 'get').toUpperCase()
    const path = url.pathname.slice(PREFIX.length)
    await new Promise((resolve) => setTimeout(resolve, 150))

    if (path === '/auth/login' && method === 'POST') {
      const { username, password } = parseBody(config.data)
      const role = DEMO_ACCOUNTS.find((a) => a.username === username && a.password === password)?.role
      if (!role) return respond(config, 401, { detail: 'Username atau kata sandi salah. Pilih salah satu akun demo.' })
      return respond(config, 200, { access_token: `demo-${role}`, refresh_token: `demo-${role}`, token_type: 'bearer' })
    }
    if (path === '/auth/refresh') {
      const role = String(parseBody(config.data).refresh_token ?? '').replace(/^demo-/, '')
      if (!ROLES.includes(role as DemoRole)) return respond(config, 401, { detail: 'Sesi demo berakhir' })
      return respond(config, 200, { access_token: `demo-${role}`, refresh_token: `demo-${role}`, token_type: 'bearer' })
    }
    if (path === '/auth/logout') return respond(config, 204, null)

    const role = roleFromToken(config)
    if (!role) return respond(config, 401, { detail: 'Not authenticated' })

    if (method !== 'GET') {
      showDemoNotice()
      return respond(config, 403, { detail: DEMO_NOTICE })
    }

    const reply = nearest(data.roles[role], demoKey(method, url.pathname, url.search), url.searchParams)
    if (!reply) return respond(config, 404, { detail: 'Data ini tidak tersedia di mode demo.' })
    if (reply.file) {
      const blob = await (await fetch(`/demo/${reply.file}`)).blob()
      const typed = new Blob([blob], { type: reply.type ?? blob.type })
      const headers: Record<string, string> = { 'content-type': reply.type ?? typed.type }
      if (reply.name) headers['content-disposition'] = `attachment; filename="${reply.name}"`
      return respond(config, reply.status, typed, headers)
    }
    // Salinan, seperti JSON lewat jaringan: halaman tidak boleh mengubah data rekaman.
    return respond(config, reply.status, reply.data === undefined ? null : JSON.parse(JSON.stringify(reply.data)), reply.headers)
  }
}

export async function installDemo(client: AxiosInstance): Promise<DemoData> {
  const data = (await (await fetch('/demo/data.json')).json()) as DemoData
  client.defaults.adapter = createDemoAdapter(client, data)
  // Penanda ini dicari scripts/check-no-mock.mjs; tidak boleh ada di build produksi.
  console.info('__DEMO_MODE__ aktif')
  return data
}
