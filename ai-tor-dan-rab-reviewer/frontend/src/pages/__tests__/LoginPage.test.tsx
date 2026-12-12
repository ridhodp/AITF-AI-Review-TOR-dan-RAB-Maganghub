import { act, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../../api/client'
import { useAuth } from '../../hooks/useAuth'
import { renderAt, testUser } from '../../test-utils'
import LoginPage from '../LoginPage'

vi.mock('../../api/client')

async function signInWith(username: string, password: string) {
  const user = userEvent.setup()
  await user.type(screen.getByLabelText('Username'), username)
  await user.type(screen.getByLabelText('Kata sandi'), password)
  await user.click(screen.getByRole('button', { name: 'Masuk' }))
}

describe('LoginPage', () => {
  beforeEach(() => vi.clearAllMocks())

  it('shows the backend message when the credentials are wrong', async () => {
    vi.mocked(apiClient.post).mockRejectedValue({ response: { status: 401, data: { detail: 'Username atau kata sandi salah' } } })
    renderAt(<LoginPage />, { route: '/masuk', path: '/masuk' })

    await signInWith('rani01', 'x')

    expect(await screen.findByText('Username atau kata sandi salah')).toBeInTheDocument()
  })

  it('says how long to wait after too many failed attempts', async () => {
    const detail = 'Terlalu banyak percobaan login yang gagal. Coba lagi dalam 15 menit.'
    vi.mocked(apiClient.post).mockRejectedValue({ response: { status: 429, headers: { 'retry-after': '900' }, data: { detail } } })
    renderAt(<LoginPage />, { route: '/masuk', path: '/masuk' })

    await signInWith('rani01', 'x')

    expect(await screen.findByRole('alert')).toHaveTextContent(detail)
  })

  it('stops accepting input at the same length limits as the backend', async () => {
    const user = userEvent.setup()
    renderAt(<LoginPage />, { route: '/masuk', path: '/masuk' })

    await user.type(screen.getByLabelText('Username'), 'u'.repeat(101))
    await user.type(screen.getByLabelText('Kata sandi'), 'k'.repeat(129))

    expect(screen.getByLabelText('Username')).toHaveValue('u'.repeat(100))
    expect(screen.getByLabelText('Kata sandi')).toHaveValue('k'.repeat(128))
  })

  it('goes to the first page of the role after signing in', async () => {
    vi.mocked(apiClient.post).mockResolvedValue({ data: { access_token: 'a', refresh_token: 'r' } })
    vi.mocked(apiClient.get).mockResolvedValue({ data: testUser('super_admin') })
    renderAt(<LoginPage />, { route: '/masuk', path: '/masuk' })

    await signInWith('rani01', 'rahasia123')

    expect(await screen.findByTestId('lokasi')).toHaveTextContent('/akun')
  })

  it('shows and hides the password on request', async () => {
    const user = userEvent.setup()
    renderAt(<LoginPage />, { route: '/masuk', path: '/masuk' })
    const password = screen.getByLabelText('Kata sandi')
    expect(password).toHaveAttribute('type', 'password')

    await user.click(screen.getByRole('button', { name: 'Tampilkan kata sandi' }))
    expect(password).toHaveAttribute('type', 'text')

    await user.click(screen.getByRole('button', { name: 'Sembunyikan kata sandi' }))
    expect(password).toHaveAttribute('type', 'password')
  })

  it('tells where to go when the password is forgotten', () => {
    renderAt(<LoginPage />, { route: '/masuk', path: '/masuk' })
    expect(screen.getByText('Lupa kata sandi? Hubungi Super Admin di unit Anda.')).toBeInTheDocument()
  })

  it('shows a decorative illustration that screen readers skip', () => {
    const { container } = renderAt(<LoginPage />, { route: '/masuk', path: '/masuk' })
    const art = container.querySelector('.masuk-ilustrasi svg')
    expect(art).not.toBeNull()
    expect(art).toHaveAttribute('aria-hidden', 'true')
  })

  it('shows the Komdigi logo', () => {
    renderAt(<LoginPage />, { route: '/masuk', path: '/masuk' })
    expect(screen.getByRole('img', { name: 'Komdigi' })).toHaveAttribute('src', expect.stringContaining('komdigi-logo'))
  })

  it('returns to the page that was open before signing in', async () => {
    vi.mocked(apiClient.post).mockResolvedValue({ data: { access_token: 'a', refresh_token: 'r' } })
    vi.mocked(apiClient.get).mockResolvedValue({ data: testUser('rocan') })
    renderAt(<LoginPage />, { route: { pathname: '/masuk', state: { from: '/pengajuan/r1/verifikasi' } }, path: '/masuk' })

    await signInWith('rani01', 'rahasia123')

    expect(await screen.findByTestId('lokasi')).toHaveTextContent('/pengajuan/r1/verifikasi')
  })

  it('ignores a return address outside the app', async () => {
    vi.mocked(apiClient.post).mockResolvedValue({ data: { access_token: 'a', refresh_token: 'r' } })
    vi.mocked(apiClient.get).mockResolvedValue({ data: testUser('rocan') })
    renderAt(<LoginPage />, { route: { pathname: '/masuk', state: { from: '//contoh.test/x' } }, path: '/masuk' })

    await signInWith('rani01', 'rahasia123')

    expect(await screen.findByTestId('lokasi')).toHaveTextContent('/dashboard')
  })

  it('shows no session notice on a normal visit', () => {
    renderAt(<LoginPage />, { route: '/masuk', path: '/masuk' })
    expect(screen.queryByText(/Sesi Anda telah berakhir/)).not.toBeInTheDocument()
  })

  it('shows the session-ended notice after an expired session', async () => {
    renderAt(<LoginPage />, { route: '/masuk', path: '/masuk' })
    act(() => useAuth.setState({ sessionExpired: true }))
    expect(await screen.findByRole('status')).toHaveTextContent('Sesi Anda telah berakhir. Masuk kembali untuk melanjutkan.')
  })

  it('redirects a user who is already signed in', () => {
    renderAt(<LoginPage />, { route: '/masuk', path: '/masuk', user: testUser('rocan') })
    expect(screen.getByTestId('lokasi')).toHaveTextContent('/dashboard')
  })
})
