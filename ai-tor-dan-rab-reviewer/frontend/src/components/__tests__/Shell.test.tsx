import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import apiClient from '../../api/client'
import { renderAt, testUser } from '../../test-utils'
import Shell from '../Shell'

vi.mock('../../api/client')
const flag = vi.hoisted(() => ({ MOCK_ACTIVE: false }))
vi.mock('../../api/mockFlag', () => flag)

describe('Shell', () => {
  it('shows the Komdigi logo and the menu of the role', () => {
    renderAt(<Shell />, { user: testUser('rocan') })

    expect(screen.getByRole('img', { name: 'Komdigi' })).toHaveAttribute('src', expect.stringContaining('komdigi-logo-putih'))
    const link = screen.getByRole('link', { name: 'Checklist' })
    // Ikon hanya hiasan: nama tautan tetap teksnya.
    expect(link.querySelector('svg')).toHaveAttribute('aria-hidden', 'true')
  })

  it('gives Satuan Kerja the pages it may read: dashboard, requests, checklist, categories and reference documents', () => {
    renderAt(<Shell />, { user: testUser('satker') })

    const menu = within(screen.getByRole('navigation', { name: 'Menu utama' }))
    expect(menu.getAllByRole('link').map((link) => link.textContent)).toEqual(['Dashboard', 'Pengajuan', 'Checklist', 'Kategori', 'Dokumen acuan'])
  })

  it.each(['satker', 'rocan', 'super_admin'] as const)('offers every role (%s) a way to change the password', (role) => {
    renderAt(<Shell />, { user: testUser(role) })
    expect(screen.getByRole('link', { name: 'Ubah kata sandi' })).toHaveAttribute('href', '/kata-sandi')
  })

  it('shows the user and unit in the top bar, with the fiscal year for Satuan Kerja and ROCAN', async () => {
    vi.mocked(apiClient.get).mockResolvedValue({ data: [{ fiscal_year: 2027, active_row_count: 1 }, { fiscal_year: 2026, active_row_count: 1 }] })
    renderAt(<Shell />, { user: testUser('satker', { username: 'satker1', unit_eselon2_name: 'Direktorat Informasi Publik' }) })

    expect(screen.getByText('satker1')).toBeInTheDocument()
    expect(screen.getByText('Satuan Kerja · Direktorat Informasi Publik')).toBeInTheDocument()
    expect(await screen.findByLabelText('Tahun anggaran')).toHaveValue('2027')
  })

  it('shows no fiscal year to Super Admin', () => {
    renderAt(<Shell />, { user: testUser('super_admin') })
    expect(screen.queryByLabelText('Tahun anggaran')).not.toBeInTheDocument()
  })

  it('folds the menu to icons, keeps the link names, and remembers it', async () => {
    const user = userEvent.setup()
    const { container, unmount } = renderAt(<Shell />, { user: testUser('rocan') })
    const toggle = screen.getByRole('button', { name: 'Ringkas menu' })

    await user.click(toggle)
    expect(toggle).toHaveAttribute('aria-pressed', 'true')
    expect(container.querySelector('.shell')).toHaveClass('shell-ringkas')
    expect(screen.getByRole('link', { name: 'Checklist' })).toHaveAttribute('title', 'Checklist')
    unmount()

    const again = renderAt(<Shell />, { user: testUser('rocan') })
    expect(again.container.querySelector('.shell')).toHaveClass('shell-ringkas')
  })

  it('says when sample data is in use', () => {
    flag.MOCK_ACTIVE = true
    renderAt(<Shell />, { user: testUser('rocan') })
    expect(screen.getByRole('note')).toHaveTextContent('Mode data contoh')
    flag.MOCK_ACTIVE = false
  })

  it('shows no banner against the real backend only', () => {
    renderAt(<Shell />, { user: testUser('rocan') })
    expect(screen.queryByRole('note')).not.toBeInTheDocument()
  })
})
