// @ts-expect-error -- modul Node hanya ada saat Vitest berjalan; tsconfig aplikasi sengaja tanpa tipe Node.
import { readFileSync } from 'node:fs'
import { describe, expect, it, vi } from 'vitest'
import { ROUTES } from '../index'

vi.mock('../../client')

// Vitest berjalan dari folder frontend/; Vite menolak mengimpor berkas di luar root proyek.
const cwd = (globalThis as unknown as { process: { cwd(): string } }).process.cwd()
const doc: string = readFileSync(`${cwd}/../docs/frontend/integrasi-backend.md`, 'utf8')

/** Baris tabel status: | `METHOD /path` | kontrak | status | ... */
function documentedRoutes(): Map<string, string> {
  const rows = new Map<string, string>()
  for (const line of doc.split('\n')) {
    const match = /^\|\s*`(GET|POST|PUT|PATCH|DELETE) (\/[^`]+)`\s*\|[^|]*\|\s*(asli|contoh|overlay)\s*\|/.exec(line)
    if (match) rows.set(`${match[1]} ${match[2]}`, match[3])
  }
  return rows
}

const key = (route: { method: string; path: string }) => `${route.method} ${route.path.replace(/:(\w+)/g, '{$1}')}`

describe('docs/frontend/integrasi-backend.md', () => {
  it('lists every sample-data route with its kind', () => {
    const documented = documentedRoutes()
    const missing = ROUTES.filter((route) => documented.get(key(route)) !== route.kind).map((route) => `${key(route)} (${route.kind})`)
    expect(missing).toEqual([])
  })

  it('has no sample-data row without a handler', () => {
    const handled = new Set(ROUTES.map(key))
    const stale = [...documentedRoutes()].filter(([route, status]) => status !== 'asli' && !handled.has(route)).map(([route]) => route)
    expect(stale).toEqual([])
  })
})
