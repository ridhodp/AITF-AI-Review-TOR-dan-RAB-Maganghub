import { act, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { signIn, testUser } from '../../test-utils'
import type { AuthUser } from '../../hooks/useAuth'
import RequireRole from '../RequireRole'

vi.mock('../../api/client')

function renderRoutes(user: AuthUser | null) {
  signIn(user)
  return render(
    <MemoryRouter initialEntries={['/pengajuan']}>
      <Routes>
        <Route path="/masuk" element={<p>halaman masuk</p>} />
        <Route path="/akun" element={<p>halaman akun</p>} />
        <Route element={<RequireRole roles={['satker', 'rocan']} />}>
          <Route path="/pengajuan" element={<p>isi</p>} />
        </Route>
      </Routes>
    </MemoryRouter>,
  )
}

describe('RequireRole', () => {
  it('sends a signed-out visitor to the login page', () => {
    renderRoutes(null)
    expect(screen.getByText('halaman masuk')).toBeInTheDocument()
  })

  it('sends a user with the wrong role to their own first page', () => {
    renderRoutes(testUser('super_admin'))
    expect(screen.getByText('halaman akun')).toBeInTheDocument()
  })

  it('shows the page to an allowed role', () => {
    renderRoutes(testUser('satker'))
    expect(screen.getByText('isi')).toBeInTheDocument()
  })

  it('moves to the login page when the session ends while the page is open', () => {
    renderRoutes(testUser('satker'))
    act(() => signIn(null))
    expect(screen.getByText('halaman masuk')).toBeInTheDocument()
  })
})
