/* eslint-disable react-refresh/only-export-components -- berkas bantu tes, bukan modul aplikasi */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within, type RenderResult } from '@testing-library/react'
import type { UserEvent } from '@testing-library/user-event'
import type { ReactElement } from 'react'
import { createMemoryRouter, RouterProvider, useLocation } from 'react-router-dom'
import { useAuth, type AuthUser, type UserRole } from './hooks/useAuth'
import { useYearStore, type YearChoice } from './hooks/useFiscalYear'

/** Jawab dialog konfirmasi (useConfirm) dengan menekan salah satu tombolnya; kembalikan dialognya. */
export async function answerConfirm(user: UserEvent, button: string): Promise<HTMLElement> {
  const dialog = await screen.findByRole('alertdialog')
  await user.click(within(dialog).getByRole('button', { name: button }))
  return dialog
}

export function testUser(role: UserRole, extra: Partial<AuthUser> = {}): AuthUser {
  return {
    id: `id-${role}`, username: 'pengguna', role, is_active: true,
    unit_eselon1_code: null, unit_eselon1_name: null, unit_eselon2_code: null, unit_eselon2_name: null,
    ...extra,
  }
}

export function signIn(user: AuthUser | null): void {
  useAuth.setState(
    user
      ? { user, accessToken: 'a', refreshToken: 'r', isAuthenticated: true, sessionExpired: false }
      : { user: null, accessToken: null, refreshToken: null, isAuthenticated: false, sessionExpired: false },
  )
}

/** Tujuan navigasi yang tidak dipasang: menampilkan path agar tes bisa memeriksanya. */
function Lokasi() {
  return <p data-testid="lokasi">{useLocation().pathname}</p>
}

type Options = { route?: string | { pathname: string; hash?: string; state?: unknown }; path?: string; user?: AuthUser | null; year?: YearChoice | null }

/** Render di dalam QueryClient + router. `path` memasang `ui` pada pola route agar useParams bekerja. */
export function renderAt(ui: ReactElement, { route = '/', path, user = null, year = null }: Options = {}): RenderResult {
  signIn(user)
  // Tahun anggaran bilah atas: tiap tes mulai dari tahun terbaru kecuali diminta lain.
  useYearStore.setState({ year })
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  // Data router, seperti aplikasi: useBlocker hanya bekerja di sini.
  const router = createMemoryRouter(
    path ? [{ path, element: ui }, { path: '*', element: <Lokasi /> }] : [{ path: '*', element: ui }],
    { initialEntries: [route] },
  )
  return render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
}
