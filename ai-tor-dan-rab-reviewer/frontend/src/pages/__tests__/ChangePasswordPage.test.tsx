import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient, { setAuthTokens } from '../../api/client'
import { useAuth } from '../../hooks/useAuth'
import { renderAt, testUser } from '../../test-utils'
import ChangePasswordPage from '../ChangePasswordPage'

vi.mock('../../api/client')

async function fill(current: string, next: string, again = next) {
  const user = userEvent.setup()
  await user.type(screen.getByLabelText('Kata sandi saat ini'), current)
  await user.type(screen.getByLabelText('Kata sandi baru'), next)
  await user.type(screen.getByLabelText('Ulangi kata sandi baru'), again)
  await user.click(screen.getByRole('button', { name: 'Simpan kata sandi' }))
}

describe('ChangePasswordPage', () => {
  beforeEach(() => vi.clearAllMocks())

  it('sends both passwords, keeps the session on the new tokens, and confirms', async () => {
    vi.mocked(apiClient.post).mockResolvedValue({ data: { access_token: 'a2', refresh_token: 'r2' } })
    renderAt(<ChangePasswordPage />, { user: testUser('satker') })

    await fill('lama-123', 'baru-12345')

    expect(await screen.findByRole('status')).toHaveTextContent('Kata sandi berhasil diubah')
    expect(apiClient.post).toHaveBeenCalledWith('/api/v1/auth/change-password', { current_password: 'lama-123', new_password: 'baru-12345' })
    expect(setAuthTokens).toHaveBeenCalledWith({ access_token: 'a2', refresh_token: 'r2' })
    expect(useAuth.getState()).toMatchObject({ accessToken: 'a2', refreshToken: 'r2', user: { role: 'satker' } })
    expect(screen.getByLabelText('Kata sandi saat ini')).toHaveValue('')
  })

  it('shows the backend message when the current password is wrong', async () => {
    vi.mocked(apiClient.post).mockRejectedValue({ response: { status: 400, data: { detail: 'Kata sandi saat ini salah' } } })
    renderAt(<ChangePasswordPage />, { user: testUser('rocan') })

    await fill('salah-123', 'baru-12345')

    expect(await screen.findByRole('alert')).toHaveTextContent('Kata sandi saat ini salah')
  })

  it.each([
    ['too short', 'lama-123', 'pendek', 'pendek', 'Kata sandi baru harus 8–128 karakter.'],
    ['not repeated', 'lama-123', 'baru-12345', 'baru-99999', 'Ulangi kata sandi baru dengan tepat.'],
    ['unchanged', 'sama-12345', 'sama-12345', 'sama-12345', 'Kata sandi baru harus berbeda dari kata sandi saat ini.'],
  ])('does not send a new password that is %s', async (_, current, next, again, message) => {
    renderAt(<ChangePasswordPage />, { user: testUser('super_admin') })

    await fill(current, next, again)

    expect(screen.getByRole('alert')).toHaveTextContent(message)
    expect(apiClient.post).not.toHaveBeenCalled()
  })

  it('names each show-password button after its field', () => {
    renderAt(<ChangePasswordPage />, { user: testUser('satker') })
    expect(screen.getByRole('button', { name: 'Tampilkan kata sandi baru' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Tampilkan ulangi kata sandi baru' })).toBeInTheDocument()
  })

  it('sets the tab title', () => {
    renderAt(<ChangePasswordPage />, { user: testUser('satker') })
    expect(document.title).toBe('Ubah kata sandi · Reviu TOR dan RAB')
  })
})
