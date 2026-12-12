import { fireEvent, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../../api/client'
import type { CategoryRow } from '../../api/categories'
import { answerConfirm, renderAt, testUser } from '../../test-utils'
import CategoriesPage from '../CategoriesPage'

vi.mock('../../api/client')

function category(code: CategoryRow['code'], extra: Partial<CategoryRow> = {}): CategoryRow {
  const names: Partial<Record<CategoryRow['code'], string>> = { K1: 'RO Wajib', K2: 'RO Prioritas Strategis', K3: 'RO Strategis/Diskresioner', K4: 'RO Non-Strategis' }
  return { code, name: names[code] ?? code, description: '', traits: [], example: '', is_active: true, updated_at: '2026-11-20T00:00:00Z', ...extra }
}

const K1 = category('K1', {
  description: 'RO yang bersifat wajib.',
  traits: ['RO wajib dan mengikat'], example: 'pemeliharaan rutin server', reference_types: ['pkpn'],
})
const ROWS = [K1, category('K2'), category('K3'), category('K4')]

const TYPES = [{ key: 'pkpn', label: 'PKPN', documents: 2 }]

function open(rows: CategoryRow[] = ROWS, role: 'rocan' | 'satker' = 'rocan') {
  vi.mocked(apiClient.get).mockImplementation(async (url: string) => {
    if (url.endsWith('/reference-types')) return { data: TYPES }
    return { data: rows }
  })
  return renderAt(<CategoriesPage />, { user: testUser(role) })
}

const row = async (code: string) => (await screen.findByRole('cell', { name: code })).closest('tr')!

describe('CategoriesPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('lets Satuan Kerja read the categories and their traits without changing them', async () => {
    const user = userEvent.setup()
    open(ROWS, 'satker')
    const k1 = within(await row('K1'))

    expect(k1.queryByRole('button', { name: 'Ubah K1' })).not.toBeInTheDocument()
    expect(k1.queryByRole('switch')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Tambah kategori' })).not.toBeInTheDocument()
    await user.click(k1.getByRole('button', { name: 'Lihat K1' }))
    expect(await screen.findByText('RO wajib dan mengikat')).toBeInTheDocument()
  })

  it('lists K1–K4 with the explanation, number of traits and status', async () => {
    open()
    const k1 = within(await row('K1'))

    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/categories')
    expect(k1.getByText('RO Wajib')).toBeInTheDocument()
    expect(k1.getByText('RO yang bersifat wajib.')).toBeInTheDocument()
    expect(k1.getByText('1 ciri')).toBeInTheDocument()
    expect(within(await row('K2')).getByText('Belum ada')).toBeInTheDocument()
    expect(within(await row('K4')).getByText('Tidak diperiksa AI')).toBeInTheDocument()
    expect(screen.getAllByRole('columnheader').map((header) => header.textContent)).toEqual(
      ['Kode', 'Kategori', 'Penjelasan', 'Ciri', 'Status', 'Aksi'])
    expect(screen.getByRole('button', { name: 'Tambah kategori' })).toBeEnabled()
  })

  it('shows what the AI reads for a category: traits, example and reference documents', async () => {
    const user = userEvent.setup()
    open()
    await user.click(await screen.findByRole('button', { name: 'Lihat K1' }))

    const panel = within(screen.getByRole('dialog', { name: 'K1 – RO Wajib' }))
    expect(panel.getByText('Penjelasan untuk Satuan Kerja').nextElementSibling).toHaveTextContent('RO yang bersifat wajib.')
    expect(panel.getByText('Contoh RO').nextElementSibling).toHaveTextContent('pemeliharaan rutin server')
    expect(await panel.findByText('PKPN')).toBeInTheDocument()
    expect(panel.getByRole('heading', { name: 'Ciri kategori' })).toBeInTheDocument()
    expect(panel.getByText('RO wajib dan mengikat')).toBeInTheDocument()
    expect(panel.queryByText(/Pertanyaan untuk AI|Bagian TOR/)).not.toBeInTheDocument()
  })

  it('keeps K4 switched on because it is the fallback', async () => {
    open()
    expect(within(await row('K4')).getByRole('switch', { name: 'Aktif: K4' })).toBeDisabled()
    expect(within(await row('K3')).getByRole('switch', { name: 'Aktif: K3' })).toBeEnabled()
    expect(screen.getByText(/RO Non-Strategis selalu berada di urutan terakhir/)).toBeInTheDocument()
  })

  it('asks before switching a category off', async () => {
    vi.mocked(apiClient.patch).mockResolvedValue({ data: category('K3', { is_active: false }) })
    const user = userEvent.setup()
    open([K1, category('K2'), category('K3'), category('K4')])
    await user.click(within(await row('K2')).getByRole('switch', { name: 'Aktif: K2' }))

    const dialog = await screen.findByRole('alertdialog', { name: 'Nonaktifkan K2?' })
    expect(dialog).toHaveTextContent('Reviu baru hanya memeriksa kategori aktif')
    await answerConfirm(user, 'Batal')
    expect(apiClient.patch).not.toHaveBeenCalled()

    await user.click(within(await row('K3')).getByRole('switch', { name: 'Aktif: K3' }))
    await answerConfirm(user, 'Nonaktifkan')
    expect(apiClient.patch).toHaveBeenCalledWith('/api/v1/categories/K3/status', { is_active: false })
    expect(await within(await row('K3')).findByText('Nonaktif')).toBeInTheDocument()
  })

  it('deletes a category after confirmation, but not the fallback', async () => {
    vi.mocked(apiClient.delete).mockResolvedValue({ data: null })
    const user = userEvent.setup()
    open()
    expect(within(await row('K4')).getByRole('button', { name: 'Hapus K4' })).toBeDisabled()

    await user.click(within(await row('K3')).getByRole('button', { name: 'Hapus K3' }))
    expect(await screen.findByRole('alertdialog', { name: 'Hapus K3?' })).toHaveTextContent('RO Strategis/Diskresioner')
    expect(apiClient.delete).not.toHaveBeenCalled()
    await answerConfirm(user, 'Hapus')

    expect(apiClient.delete).toHaveBeenCalledWith('/api/v1/categories/K3')
  })

  it('shows the backend message when a category is already used', async () => {
    vi.mocked(apiClient.delete).mockRejectedValue({ response: { status: 409, data: { detail: 'Kategori ini sudah dipakai pengajuan, sehingga tidak bisa dihapus; nonaktifkan saja' } } })
    const user = userEvent.setup()
    open()
    await user.click(within(await row('K2')).getByRole('button', { name: 'Hapus K2' }))
    await answerConfirm(user, 'Hapus')

    expect(await screen.findByText(/sudah dipakai pengajuan/)).toBeInTheDocument()
  })

  it('offers no delete to Satuan Kerja', async () => {
    open(ROWS, 'satker')
    await row('K1')
    expect(screen.queryByRole('button', { name: /^Hapus/ })).not.toBeInTheDocument()
  })

  it('shows RO Non-Strategis last after a new category is added', async () => {
    const user = userEvent.setup()
    open()
    const strategic = category('K5', { name: 'RO Layanan Lain', display_code: 'K4', is_fallback: false })
    const fallback = category('K4', { display_code: 'K5', is_fallback: true })
    vi.mocked(apiClient.post).mockImplementation(async () => {
      vi.mocked(apiClient.get).mockResolvedValue({ data: [...ROWS.slice(0, 3), strategic, fallback] })
      return { data: strategic }
    })
    await user.click(await screen.findByRole('button', { name: 'Tambah kategori' }))
    const form = within(await screen.findByRole('dialog', { name: 'Tambah kategori' }))
    await user.type(form.getByLabelText('Nama kategori'), 'RO Layanan Lain')
    await user.click(form.getByRole('button', { name: 'Tambah ciri' }))
    await user.type(form.getByLabelText('Ciri 1'), 'RO layanan publik lain yang disebut di Latar Belakang')
    await user.click(form.getByRole('button', { name: 'Simpan' }))
    expect(await screen.findByText('RO Layanan Lain')).toBeInTheDocument()
    expect(within(await row('K5')).getByRole('switch', { name: 'Aktif: K5' })).toBeDisabled()
  })

  it('switches a category back on without asking', async () => {
    vi.mocked(apiClient.patch).mockResolvedValue({ data: category('K3') })
    const user = userEvent.setup()
    open([K1, category('K2'), category('K3', { is_active: false }), category('K4')])
    await user.click(within(await row('K3')).getByRole('switch', { name: 'Aktif: K3' }))

    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
    expect(apiClient.patch).toHaveBeenCalledWith('/api/v1/categories/K3/status', { is_active: true })
  })

  it('edits the name, the traits, the example, and keeps the reference documents and explanation', async () => {
    vi.mocked(apiClient.put).mockImplementation(async (_url: string, body: unknown) => ({ data: { ...K1, ...(body as object) } }))
    const user = userEvent.setup()
    open()
    await user.click(await screen.findByRole('button', { name: 'Ubah K1' }))
    const panel = within(screen.getByRole('dialog', { name: 'Ubah K1' }))
    expect(panel.getByLabelText('Ciri 1')).toHaveValue('RO wajib dan mengikat')
    expect(panel.getByRole('group', { name: 'Ciri kategori' })).toBeInTheDocument()
    expect(panel.queryByLabelText(/Pertanyaan untuk AI|Bagian TOR|Keterangan|Referensi/)).not.toBeInTheDocument()

    await user.clear(panel.getByLabelText('Nama kategori'))
    await user.type(panel.getByLabelText('Nama kategori'), 'Program Wajib')
    await user.click(panel.getByRole('button', { name: 'Tambah ciri' }))
    await user.type(panel.getByLabelText('Ciri 2'), ' RO belanja operasional rutin perkantoran ')
    await user.clear(panel.getByLabelText('Contoh RO (opsional)'))
    await user.type(panel.getByLabelText('Contoh RO (opsional)'), 'gaji dan tunjangan')
    await user.click(panel.getByRole('button', { name: 'Simpan' }))

    expect(apiClient.put).toHaveBeenCalledWith('/api/v1/categories/K1', {
      name: 'Program Wajib', description: 'RO yang bersifat wajib.', example: 'gaji dan tunjangan', reference_types: ['pkpn'],
      traits: ['RO wajib dan mengikat', 'RO belanja operasional rutin perkantoran'],
    })
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(within(await row('K1')).getByText('Program Wajib')).toBeInTheDocument()
  })

  it('asks for a name, text for every trait, and at least one trait', async () => {
    const user = userEvent.setup()
    open()
    await user.click(await screen.findByRole('button', { name: 'Ubah K1' }))
    const panel = within(screen.getByRole('dialog', { name: 'Ubah K1' }))
    await user.clear(panel.getByLabelText('Nama kategori'))
    await user.click(panel.getByRole('button', { name: 'Tambah ciri' }))
    await user.click(panel.getByRole('button', { name: 'Simpan' }))

    expect(await panel.findByText('Nama kategori wajib diisi.')).toBeInTheDocument()
    expect(panel.getByText('Ciri wajib diisi.')).toBeInTheDocument()
    expect(apiClient.put).not.toHaveBeenCalled()

    await user.click(panel.getByRole('button', { name: 'Hapus ciri 2' }))
    await user.click(panel.getByRole('button', { name: 'Hapus ciri 1' }))
    expect(panel.queryByLabelText(/^Ciri \d/)).not.toBeInTheDocument()
    await user.type(panel.getByLabelText('Nama kategori'), 'RO Wajib')
    await user.click(panel.getByRole('button', { name: 'Simpan' }))
    expect(await panel.findByText('Tambahkan minimal satu ciri: AI memeriksa kategori dari cirinya.')).toBeInTheDocument()
    expect(apiClient.put).not.toHaveBeenCalled()
  })

  it('does not ask how the AI checks the fallback category', async () => {
    vi.mocked(apiClient.put).mockImplementation(async (_url: string, body: unknown) => ({ data: { ...category('K4'), ...(body as object) } }))
    const user = userEvent.setup()
    open()
    await user.click(await screen.findByRole('button', { name: 'Ubah K4' }))
    const panel = within(screen.getByRole('dialog', { name: 'Ubah K4' }))

    expect(panel.getByText(/Kategori cadangan tidak diperiksa AI/)).toBeInTheDocument()
    expect(panel.queryByRole('group', { name: 'Ciri kategori' })).not.toBeInTheDocument()
    expect(panel.queryByLabelText('Contoh RO (opsional)')).not.toBeInTheDocument()
    await user.click(panel.getByRole('button', { name: 'Simpan' }))
    expect(apiClient.put).toHaveBeenCalledWith('/api/v1/categories/K4', expect.objectContaining({ traits: [], example: '' }))
  })

  it('shows the backend message when a change is refused', async () => {
    vi.mocked(apiClient.patch).mockRejectedValue({ response: { status: 409, data: { detail: 'K4 adalah kategori cadangan' } } })
    const user = userEvent.setup()
    open()
    await user.click(within(await row('K3')).getByRole('switch', { name: 'Aktif: K3' }))
    await answerConfirm(user, 'Nonaktifkan')

    expect(await screen.findByRole('alert')).toHaveTextContent('K4 adalah kategori cadangan')
  })

  describe('order', () => {
    // Teks tiap baris tanpa ikon pegangan seret.
    const items = () => within(screen.getByRole('list')).getAllByRole('listitem').map((item) => item.textContent?.replace('⠿', ''))

    it('moves contents between the fixed numbers and saves after confirmation', async () => {
      const reordered = [category('K2', { display_code: 'K1' }), category('K1', { display_code: 'K2' }), category('K3'), category('K4')]
      vi.mocked(apiClient.put).mockResolvedValue({ data: reordered })
      const user = userEvent.setup()
      open()
      await row('K1')

      await user.click(screen.getByRole('button', { name: 'Atur urutan' }))
      expect(screen.getByRole('button', { name: 'Simpan urutan' })).toBeDisabled()
      await user.click(screen.getByRole('button', { name: 'Naikkan RO Prioritas Strategis' }))

      expect(items()[0]).toMatch(/^K1RO Prioritas Strategissebelumnya K2/)
      expect(items()[1]).toMatch(/^K2RO Wajibsebelumnya K1/)
      expect(items()[3]).toMatch(/K4RO Non-Strategisselalu terakhir/)
      expect(screen.queryByRole('button', { name: /RO Non-Strategis/ })).not.toBeInTheDocument()

      await user.click(screen.getByRole('button', { name: 'Simpan urutan' }))
      const dialog = await screen.findByRole('alertdialog', { name: 'Ubah urutan kategori?' })
      expect(dialog).toHaveTextContent('K1 – RO Prioritas Strategis (sebelumnya K2)')
      expect(dialog).toHaveTextContent('Pengajuan yang sudah dikirim tetap menampilkan nomor dan nama kategori saat diajukan')
      expect(apiClient.put).not.toHaveBeenCalled()
      await answerConfirm(user, 'Ubah urutan')

      expect(apiClient.put).toHaveBeenCalledWith('/api/v1/categories/order', { codes: ['K2', 'K1', 'K3'] })
      expect(await within(await row('K1')).findByText('RO Prioritas Strategis')).toBeInTheDocument()
      expect(screen.queryByRole('button', { name: 'Simpan urutan' })).not.toBeInTheDocument()
    })

    it('does not save when the confirmation is cancelled, and Batal leaves the order as it was', async () => {
      const user = userEvent.setup()
      open()
      await row('K1')
      await user.click(screen.getByRole('button', { name: 'Atur urutan' }))
      await user.click(screen.getByRole('button', { name: 'Turunkan RO Wajib' }))
      await user.click(screen.getByRole('button', { name: 'Simpan urutan' }))
      await answerConfirm(user, 'Batal')
      expect(apiClient.put).not.toHaveBeenCalled()

      await user.click(screen.getByRole('button', { name: 'Batal' }))
      expect(within(await row('K1')).getByText('RO Wajib')).toBeInTheDocument()
    })

    it('reorders by dragging a row onto another', async () => {
      const user = userEvent.setup()
      open()
      await row('K1')
      await user.click(screen.getByRole('button', { name: 'Atur urutan' }))
      const [first, , third] = within(screen.getByRole('list')).getAllByRole('listitem')
      const dataTransfer = { setData: vi.fn(), effectAllowed: '' }

      fireEvent.dragStart(third, { dataTransfer })
      fireEvent.dragOver(first, { dataTransfer })
      fireEvent.drop(first, { dataTransfer })
      fireEvent.dragEnd(first, { dataTransfer })

      expect(items().map((text) => text?.slice(0, 2))).toEqual(['K1', 'K2', 'K3', 'K4'])
      expect(items()[0]).toContain('RO Strategis/Diskresioner')
      expect(items()[1]).toContain('RO Wajib')
    })

    it('is not offered to Satuan Kerja', async () => {
      open(ROWS, 'satker')
      await row('K1')
      expect(screen.queryByRole('button', { name: 'Atur urutan' })).not.toBeInTheDocument()
    })
  })
})
