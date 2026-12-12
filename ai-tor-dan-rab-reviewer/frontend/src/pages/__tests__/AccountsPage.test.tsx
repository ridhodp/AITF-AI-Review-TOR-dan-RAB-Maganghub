import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../../api/client'
import { answerConfirm, renderAt, testUser } from '../../test-utils'
import AccountsPage from '../AccountsPage'

vi.mock('../../api/client')

const rani = testUser('rocan', { id: '1', username: 'rani' })
const budi = testUser('satker', {
  id: '2', username: 'budi',
  unit_eselon1_code: '01', unit_eselon1_name: 'Sekretariat Jenderal', unit_eselon2_code: '12', unit_eselon2_name: 'Sekretariat Dewan Pers',
})

const UNITS = [
  { id: 'u01', code: '01', name: 'Sekretariat Jenderal', eselon2: [{ id: 'u0112', eselon1_id: 'u01', code: '12', name: 'Sekretariat Dewan Pers' }] },
  { id: 'u11', code: '11', name: 'Ditjen Ekosistem Digital', eselon2: [{ id: 'u1112', eselon1_id: 'u11', code: '12', name: 'Direktorat Pos dan Penyiaran' }] },
]

function serve(units: unknown[] = UNITS) {
  vi.mocked(apiClient.get).mockImplementation(async (url: string) => {
    if (url === '/api/v1/users') return { data: [rani, budi] }
    if (url === '/api/v1/units') return { data: units }
    throw new Error(url)
  })
}

function open() {
  return renderAt(<AccountsPage />, { user: testUser('super_admin') })
}

const row = async (username: string) => (await screen.findByText(username)).closest('tr')!

describe('AccountsPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    serve()
    vi.mocked(apiClient.post).mockResolvedValue({ data: rani })
    vi.mocked(apiClient.put).mockResolvedValue({ data: rani })
    vi.mocked(apiClient.delete).mockResolvedValue({ data: null })
  })

  it('lists accounts with their satuan kerja and filters by role', async () => {
    const user = userEvent.setup()
    open()
    expect(within(await row('budi')).getByText('Sekretariat Dewan Pers')).toBeInTheDocument()
    expect(screen.queryByRole('columnheader', { name: 'Nama' })).not.toBeInTheDocument()

    await user.selectOptions(screen.getByLabelText('Saring peran'), 'rocan')
    expect(apiClient.get).toHaveBeenLastCalledWith('/api/v1/users', { params: { role: undefined, limit: 50, offset: 0 } })  // belum diterapkan
    await user.click(screen.getByRole('button', { name: 'Terapkan' }))

    expect(apiClient.get).toHaveBeenLastCalledWith('/api/v1/users', { params: { role: 'rocan', limit: 50, offset: 0 } })
  })

  it('pages through the accounts with the total from the backend', async () => {
    vi.mocked(apiClient.get).mockResolvedValue({ data: [rani, budi], headers: { 'x-total-count': '75' } })
    const user = userEvent.setup()
    open()
    expect(await screen.findByText('1–2 dari 75')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Berikutnya' }))

    expect(apiClient.get).toHaveBeenLastCalledWith('/api/v1/users', { params: { limit: 50, offset: 50 } })
  })

  it('asks only for username, password, role and, for Satker, unit kerja and satuan kerja', async () => {
    const user = userEvent.setup()
    open()
    await user.click(await screen.findByRole('button', { name: 'Tambah akun' }))

    expect(screen.queryByLabelText('Nama')).not.toBeInTheDocument()
    expect(screen.queryByLabelText('Email')).not.toBeInTheDocument()
    expect(screen.getByLabelText('Unit kerja (Eselon I)')).toBeInTheDocument()

    await user.selectOptions(screen.getByLabelText('Peran'), 'rocan')
    expect(screen.queryByLabelText('Unit kerja (Eselon I)')).not.toBeInTheDocument()
    expect(screen.queryByLabelText('Satuan kerja (Eselon II)')).not.toBeInTheDocument()
  })

  it('creates a ROCAN account once, keeping the username as typed and sending no unit', async () => {
    const user = userEvent.setup()
    open()
    await user.click(await screen.findByRole('button', { name: 'Tambah akun' }))
    await user.type(screen.getByLabelText('Username'), 'Budi01')
    await user.type(screen.getByLabelText('Kata sandi'), 'rahasia123')
    await user.selectOptions(screen.getByLabelText('Peran'), 'rocan')
    await user.dblClick(screen.getByRole('button', { name: 'Buat akun' }))

    expect(apiClient.post).toHaveBeenCalledTimes(1)
    expect(apiClient.post).toHaveBeenCalledWith('/api/v1/users', {
      username: 'Budi01', password: 'rahasia123', role: 'rocan',
      unit_eselon1_code: null, unit_eselon1_name: null, unit_eselon2_code: null, unit_eselon2_name: null,
    })
  })

  it('creates a Satker account with the satuan kerja chosen under its unit kerja', async () => {
    const user = userEvent.setup()
    open()
    await user.click(await screen.findByRole('button', { name: 'Tambah akun' }))
    await user.type(screen.getByLabelText('Username'), 'Budi01')
    await user.type(screen.getByLabelText('Kata sandi'), 'rahasia123')
    const eselon2 = screen.getByLabelText('Satuan kerja (Eselon II)')
    expect(eselon2).toBeDisabled()

    await user.selectOptions(await screen.findByLabelText('Unit kerja (Eselon I)'), await screen.findByRole('option', { name: '11 — Ditjen Ekosistem Digital' }))
    // Hanya satuan kerja di bawah unit kerja yang dipilih.
    expect(within(eselon2).queryByRole('option', { name: 'Sekretariat Dewan Pers' })).not.toBeInTheDocument()
    await user.selectOptions(eselon2, '11.12 — Direktorat Pos dan Penyiaran')
    await user.click(screen.getByRole('button', { name: 'Buat akun' }))

    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/units')
    expect(apiClient.post).toHaveBeenCalledWith('/api/v1/users', expect.objectContaining({
      role: 'satker', unit_eselon1_code: '11', unit_eselon2_code: '12',
    }))
  })

  it('says so when no satuan kerja exists yet', async () => {
    serve([])
    const user = userEvent.setup()
    open()
    await user.click(await screen.findByRole('button', { name: 'Tambah akun' }))

    expect(await screen.findByText(/Belum ada satuan kerja/)).toBeInTheDocument()
  })

  it('shows the backend message when the username is taken', async () => {
    vi.mocked(apiClient.post).mockRejectedValue({ response: { status: 409, data: { detail: 'Username sudah dipakai' } } })
    const user = userEvent.setup()
    open()
    await user.click(await screen.findByRole('button', { name: 'Tambah akun' }))
    await user.type(screen.getByLabelText('Username'), 'rani')
    await user.type(screen.getByLabelText('Kata sandi'), 'rahasia123')
    await user.selectOptions(screen.getByLabelText('Peran'), 'rocan')
    await user.click(screen.getByRole('button', { name: 'Buat akun' }))

    expect(await screen.findByText('Username sudah dipakai')).toBeInTheDocument()
  })

  it('keeps the current unit of a Satker when editing and sends only the changed fields', async () => {
    const user = userEvent.setup()
    open()
    await user.click(within(await row('budi')).getByRole('button', { name: 'Ubah' }))
    await screen.findByRole('option', { name: '01.12 — Sekretariat Dewan Pers' })
    expect((screen.getByLabelText('Unit kerja (Eselon I)') as HTMLSelectElement).value).toBe('01')
    expect((screen.getByLabelText('Satuan kerja (Eselon II)') as HTMLSelectElement).value).toBe('12')
    const username = screen.getByLabelText('Username')
    await user.clear(username)
    await user.type(username, 'budi2')
    await user.click(screen.getByRole('button', { name: 'Simpan perubahan' }))

    expect(apiClient.put).toHaveBeenCalledWith('/api/v1/users/2', { username: 'budi2' })
  })

  it('changes the password only when a new one is typed', async () => {
    const user = userEvent.setup()
    open()
    await user.click(within(await row('rani')).getByRole('button', { name: 'Ubah' }))
    expect(screen.getByLabelText('Kata sandi baru')).not.toBeRequired()
    await user.type(screen.getByLabelText('Kata sandi baru'), 'sandibaru123')
    await user.click(screen.getByRole('button', { name: 'Simpan perubahan' }))

    expect(apiClient.put).toHaveBeenCalledWith('/api/v1/users/1', { password: 'sandibaru123' })
  })

  it('sends the new unit codes when a Satker moves to another satuan kerja', async () => {
    const user = userEvent.setup()
    open()
    await user.click(within(await row('budi')).getByRole('button', { name: 'Ubah' }))
    await user.selectOptions(await screen.findByLabelText('Unit kerja (Eselon I)'), await screen.findByRole('option', { name: '11 — Ditjen Ekosistem Digital' }))
    await user.selectOptions(screen.getByLabelText('Satuan kerja (Eselon II)'), '11.12 — Direktorat Pos dan Penyiaran')
    await user.click(screen.getByRole('button', { name: 'Simpan perubahan' }))

    expect(apiClient.put).toHaveBeenCalledWith('/api/v1/users/2', {
      unit_eselon1_code: '11', unit_eselon1_name: null, unit_eselon2_code: '12', unit_eselon2_name: null,
    })
  })

  it('clears the units when a Satker account becomes another role', async () => {
    const user = userEvent.setup()
    open()
    await user.click(within(await row('budi')).getByRole('button', { name: 'Ubah' }))
    await user.selectOptions(screen.getByLabelText('Peran'), 'rocan')
    await user.click(screen.getByRole('button', { name: 'Simpan perubahan' }))

    expect(apiClient.put).toHaveBeenCalledWith('/api/v1/users/2', {
      role: 'rocan', unit_eselon1_code: null, unit_eselon1_name: null, unit_eselon2_code: null, unit_eselon2_name: null,
    })
  })

  it('deactivates an account after confirmation', async () => {
    const user = userEvent.setup()
    open()
    await user.click(within(await row('rani')).getByRole('switch', { name: 'Aktif: rani' }))

    const dialog = await screen.findByRole('alertdialog', { name: 'Nonaktifkan akun?' })
    expect(dialog).toHaveTextContent('rani tidak bisa masuk sampai akunnya diaktifkan lagi. Sesi aktifnya dicabut.')
    expect(apiClient.delete).not.toHaveBeenCalled()
    await answerConfirm(user, 'Nonaktifkan')
    expect(apiClient.delete).toHaveBeenCalledWith('/api/v1/users/1')
  })

  it('keeps the account active when the confirmation is cancelled', async () => {
    const user = userEvent.setup()
    open()
    await user.click(within(await row('rani')).getByRole('switch', { name: 'Aktif: rani' }))
    await answerConfirm(user, 'Batal')

    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
    expect(apiClient.delete).not.toHaveBeenCalled()
  })

  it('deletes an account for good after confirmation, and offers it for every row', async () => {
    const user = userEvent.setup()
    open()
    expect(within(await row('rani')).getByRole('button', { name: 'Hapus' })).toBeEnabled()
    await user.click(within(await row('budi')).getByRole('button', { name: 'Hapus' }))

    const dialog = await screen.findByRole('alertdialog', { name: 'Hapus akun?' })
    expect(dialog).toHaveTextContent('budi dihapus permanen')
    expect(apiClient.delete).not.toHaveBeenCalled()
    await answerConfirm(user, 'Hapus')

    expect(apiClient.delete).toHaveBeenCalledWith('/api/v1/users/2', { params: { permanent: true } })
  })

  it('shows the backend message when an account cannot be deleted', async () => {
    vi.mocked(apiClient.delete).mockRejectedValue({ response: { status: 409, data: { detail: 'Akun ini sudah punya pengajuan atau riwayat lain, sehingga tidak bisa dihapus; nonaktifkan saja' } } })
    const user = userEvent.setup()
    open()
    await user.click(within(await row('budi')).getByRole('button', { name: 'Hapus' }))
    await answerConfirm(user, 'Hapus')

    expect(await screen.findByText(/sudah punya pengajuan/)).toBeInTheDocument()
  })

  it('opens the form as a modal dialog and closes it again', async () => {
    const user = userEvent.setup()
    open()
    await user.click(await screen.findByRole('button', { name: 'Tambah akun' }))
    const dialog = screen.getByRole('dialog', { name: 'Tambah akun' })
    expect(dialog.tagName).toBe('DIALOG')
    expect(dialog).toHaveAttribute('open')

    await user.click(within(dialog).getByRole('button', { name: 'Tutup' }))

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })
})
