import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../../api/client'
import { answerConfirm, renderAt, testUser } from '../../test-utils'
import UnitsPage from '../UnitsPage'

vi.mock('../../api/client')

const UNITS = [
  {
    id: 'u01', code: '01', name: 'Sekretariat Jenderal',
    eselon2: [
      { id: 'u0112', eselon1_id: 'u01', code: '12', name: 'Sekretariat Dewan Pers' },
      { id: 'u0103', eselon1_id: 'u01', code: '01.03', name: 'Biro Umum' },
    ],
  },
  { id: 'u11', code: '11', name: 'Ditjen Ekosistem Digital', eselon2: [] },
]

function open(units: unknown[] = UNITS) {
  vi.mocked(apiClient.get).mockResolvedValue({ data: units })
  return renderAt(<UnitsPage />, { user: testUser('rocan') })
}

const line = async (name: string) => (await screen.findByText(name)).closest('tr')!
const parentButton = '01 — Satuan kerja di Sekretariat Jenderal'
const expand = async (user: ReturnType<typeof userEvent.setup>) =>
  user.click(await screen.findByRole('button', { name: parentButton }))

describe('UnitsPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(apiClient.post).mockResolvedValue({ data: {} })
    vi.mocked(apiClient.put).mockResolvedValue({ data: {} })
    vi.mocked(apiClient.delete).mockResolvedValue({ data: null })
  })

  it('shows the parent actions once and reveals child actions on demand', async () => {
    const user = userEvent.setup()
    open()
    expect(screen.queryByText('Sekretariat Dewan Pers')).not.toBeInTheDocument()
    await expand(user)
    expect(screen.getByRole('button', { name: parentButton })).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByRole('button', { name: parentButton })).toHaveTextContent('01')
    expect(screen.getByText('01.12', { exact: true })).toBeVisible()
    expect(screen.getByText('01.03', { exact: true })).toBeVisible()
    expect(screen.getByRole('button', { name: 'Ubah Sekretariat Dewan Pers' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Ubah Biro Umum' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Ubah unit kerja Sekretariat Jenderal' })).toHaveAttribute('data-tooltip', 'Ubah Eselon I')
    expect(within(await line('Ditjen Ekosistem Digital')).getByText('Belum ada satuan kerja')).toBeInTheDocument()
    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/units')
  })

  it('finds a unit by code or name', async () => {
    const user = userEvent.setup()
    open()
    await expand(user)
    await user.click(screen.getByText('Filter pencarian satuan kerja'))
    await user.type(screen.getByLabelText('Cari kode atau nama'), '01.12')
    expect(screen.getByText('Biro Umum')).toBeInTheDocument()  // belum diterapkan
    await user.keyboard('{Enter}')

    expect(screen.getByText('Sekretariat Jenderal')).toBeInTheDocument()
    expect(screen.getByText('Sekretariat Dewan Pers')).toBeInTheDocument()
    expect(screen.queryByText('Biro Umum')).not.toBeInTheDocument()
  })

  it('adds a unit kerja once', async () => {
    const user = userEvent.setup()
    open()
    await user.click(await screen.findByRole('button', { name: 'Tambah unit kerja' }))
    const dialog = screen.getByRole('dialog', { name: 'Tambah unit kerja' })
    await user.type(within(dialog).getByLabelText('Kode'), 'A2')
    await user.type(within(dialog).getByLabelText('Nama'), 'Inspektorat Jenderal')
    await user.click(within(dialog).getByRole('button', { name: 'Simpan' }))
    expect(within(dialog).getByRole('alert')).toHaveTextContent('Gunakan dua digit')
    expect(apiClient.post).not.toHaveBeenCalled()
    await user.clear(within(dialog).getByLabelText('Kode'))
    await user.type(within(dialog).getByLabelText('Kode'), ' 02 ')
    await user.dblClick(within(dialog).getByRole('button', { name: 'Simpan' }))

    expect(apiClient.post).toHaveBeenCalledTimes(1)
    expect(apiClient.post).toHaveBeenCalledWith('/api/v1/units/eselon1', { code: '02', name: 'Inspektorat Jenderal' })
  })

  it('adds a satuan kerja under the unit kerja whose row it was started from', async () => {
    const user = userEvent.setup()
    open()
    await user.click(within(await line('Ditjen Ekosistem Digital')).getByRole('button', { name: 'Tambah satuan kerja di Ditjen Ekosistem Digital' }))
    const dialog = screen.getByRole('dialog', { name: 'Tambah satuan kerja' })
    expect(within(dialog).getByLabelText('Unit kerja (Eselon I)')).toHaveValue('u11')
    await user.type(within(dialog).getByLabelText('Kode'), '11.12')
    await user.type(within(dialog).getByLabelText('Nama'), 'Direktorat Pos dan Penyiaran')
    await user.click(within(dialog).getByRole('button', { name: 'Simpan' }))

    expect(apiClient.post).toHaveBeenCalledWith('/api/v1/units/eselon2', { eselon1_id: 'u11', code: '11.12', name: 'Direktorat Pos dan Penyiaran' })
  })

  it('edits a satuan kerja, can move it to another unit kerja, and says linked data follows', async () => {
    const user = userEvent.setup()
    open()
    await expand(user)
    await user.click(screen.getByRole('button', { name: 'Ubah Sekretariat Dewan Pers' }))
    const dialog = screen.getByRole('dialog', { name: 'Ubah satuan kerja' })
    expect(within(dialog).getByText(/ikut diperbarui/)).toBeInTheDocument()
    expect(within(dialog).getByText('01.12', { exact: true })).toBeVisible()
    await user.selectOptions(within(dialog).getByLabelText('Unit kerja (Eselon I)'), '11 — Ditjen Ekosistem Digital')
    expect(within(dialog).getByText('11.12', { exact: true })).toBeVisible()
    await user.clear(within(dialog).getByLabelText('Nama'))
    await user.type(within(dialog).getByLabelText('Nama'), 'Dewan Pers')
    await user.click(within(dialog).getByRole('button', { name: 'Simpan' }))

    expect(apiClient.put).toHaveBeenCalledWith('/api/v1/units/eselon2/u0112', { eselon1_id: 'u11', code: '12', name: 'Dewan Pers' })
  })

  it('shows the backend message for a code already in use', async () => {
    vi.mocked(apiClient.put).mockRejectedValue({ response: { status: 409, data: { detail: 'Kode unit kerja (Eselon I) ini sudah dipakai' } } })
    const user = userEvent.setup()
    open()
    await user.click(within(await line('Sekretariat Jenderal')).getByRole('button', { name: 'Ubah unit kerja Sekretariat Jenderal' }))
    const dialog = screen.getByRole('dialog', { name: 'Ubah unit kerja' })
    await user.clear(within(dialog).getByLabelText('Kode'))
    await user.type(within(dialog).getByLabelText('Kode'), '11')
    await user.click(within(dialog).getByRole('button', { name: 'Simpan' }))

    expect(await within(dialog).findByText('Kode unit kerja (Eselon I) ini sudah dipakai')).toBeInTheDocument()
  })

  it('deletes a satuan kerja after confirmation', async () => {
    const user = userEvent.setup()
    open()
    await expand(user)
    await user.click(screen.getByRole('button', { name: 'Hapus Sekretariat Dewan Pers' }))

    expect(await screen.findByRole('alertdialog', { name: 'Hapus satuan kerja?' })).toHaveTextContent('01.12 – Sekretariat Dewan Pers')
    expect(apiClient.delete).not.toHaveBeenCalled()
    await answerConfirm(user, 'Hapus')

    expect(apiClient.delete).toHaveBeenCalledWith('/api/v1/units/eselon2/u0112')
  })

  it('deletes only a unit kerja that has no satuan kerja left', async () => {
    const user = userEvent.setup()
    open()
    expect(within(await line('Sekretariat Jenderal')).getByRole('button', { name: 'Hapus unit kerja Sekretariat Jenderal' })).toBeDisabled()

    await user.click(within(await line('Ditjen Ekosistem Digital')).getByRole('button', { name: 'Hapus unit kerja Ditjen Ekosistem Digital' }))
    expect(await screen.findByRole('alertdialog', { name: 'Hapus unit kerja?' })).toBeInTheDocument()
    await answerConfirm(user, 'Hapus')

    expect(apiClient.delete).toHaveBeenCalledWith('/api/v1/units/eselon1/u11')
  })

  it('shows the backend message when a unit is still in use', async () => {
    vi.mocked(apiClient.delete).mockRejectedValue({ response: { status: 409, data: { detail: 'Satuan kerja ini dipakai akun atau Master RO, sehingga tidak bisa dihapus' } } })
    const user = userEvent.setup()
    open()
    await expand(user)
    await user.click(screen.getByRole('button', { name: 'Hapus Sekretariat Dewan Pers' }))
    await answerConfirm(user, 'Hapus')

    expect(await screen.findByText(/dipakai akun atau Master RO/)).toBeInTheDocument()
  })

  it('starts with unit kerja when the list is empty', async () => {
    open([])
    expect(await screen.findByText(/Belum ada unit kerja/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Tambah satuan kerja' })).toBeDisabled()
  })
})
