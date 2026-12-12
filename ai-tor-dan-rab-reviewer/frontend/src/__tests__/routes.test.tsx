import { isValidElement, type ReactNode } from 'react'
import { type RouteObject } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import RequireRole from '../components/RequireRole'
import type { UserRole } from '../hooks/useAuth'
import { routes } from '../routes'

/** Peran yang boleh membuka `path`: irisan penjaga `RequireRole` pada rute induknya. */
function rolesFor(path: string, tree: RouteObject[] = routes, inherited: UserRole[][] = []): UserRole[] | undefined {
  for (const route of tree) {
    const guard = isValidElement(route.element as ReactNode) && (route.element as { type: unknown }).type === RequireRole
    const chain = guard ? [...inherited, (route.element as { props: { roles: UserRole[] } }).props.roles] : inherited
    if (route.path === path) return chain.length ? chain.reduce((left, right) => left.filter((role) => right.includes(role))) : undefined
    const found = route.children && rolesFor(path, route.children, chain)
    if (found) return found
  }
  return undefined
}

describe('who may open which page', () => {
  it('lets Satuan Kerja read the dashboard, requests, checklist, categories and reference documents', () => {
    for (const path of ['/dashboard', '/pengajuan', '/pengajuan/:id', '/checklist', '/kategori', '/dokumen-acuan']) {
      expect(rolesFor(path), path).toContain('satker')
    }
  })

  it('keeps management pages away from Satuan Kerja', () => {
    for (const path of ['/satuan-kerja', '/master-ro', '/pengajuan/:id/verifikasi', '/akun']) {
      expect(rolesFor(path), path).not.toContain('satker')
    }
  })

  it('keeps submitting a request for Satuan Kerja only', () => {
    expect(rolesFor('/pengajuan/baru')).toEqual(['satker'])
  })
})
