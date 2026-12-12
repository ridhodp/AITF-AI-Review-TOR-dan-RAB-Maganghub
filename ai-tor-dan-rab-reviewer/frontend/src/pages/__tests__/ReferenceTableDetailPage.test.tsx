import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../../api/client'
import type { ReferenceTable, TableRow } from '../../api/referenceTables'
import { answerConfirm, renderAt, testUser } from '../../test-utils'
import ReferenceTableDetailPage from '../ReferenceTableDetailPage'

vi.mock('../../api/client')

function refTable(extra: Partial<ReferenceTable> = {}): ReferenceTable {
  return {
    id: 't2', table_type: 'sbm', fiscal_year: 2026, legal_basis: 'PMK 32/2025', status: 'draft', is_builtin: false,
    filename: 'pmk32.pdf', row_count: 1429, error_message: null, uploaded_at: '2026-12-03T02:00:00Z', activated_at: null,
    replacement: null,
    warnings: [
      { kode: 'judul_tanpa_tarif', judul: 'Judul tanpa tarif', penjelasan: 'Tarif per jabatan mungkin tidak terbaca. Cocokkan dengan PDF.',
        jumlah: 4, lokasi: ['31.1.a Menteri', '31.1.b Eselon I dan II', '31.1.c Eselon III', '32.1.a Menteri'], halaman: [20, 21, 22] },
      { kode: 'penomoran', judul: 'Penomoran butir tidak biasa', penjelasan: 'Pastikan letaknya benar.', jumlah: 1, lokasi: ['35.2.2.35'], halaman: [31] },
    ],
    ...extra,
  }
}

const builtin = refTable({ id: 'bawaan-sbm-2026', status: 'active', is_builtin: true, filename: null, uploaded_at: null, warnings: [] })
const ROWS: TableRow[] = [
  { values: { no: '9.1.b', uraian: 'Honorarium Narasumber › Eselon I', satuan: 'OJ', besaran: '1.400.000' }, source_page: 6 },
]

function open(table = refTable(), all = [table, builtin], role: 'rocan' | 'satker' = 'rocan') {
  vi.mocked(apiClient.get).mockImplementation(async (url: string) => {
    if (url.endsWith('/rows')) return { data: ROWS, headers: { 'x-total-count': '1' } }
    if (url === '/api/v1/reference-tables') return { data: all }
    return { data: all.find((item) => url.endsWith(`/${item.id}`)) }
  })
  return renderAt(<ReferenceTableDetailPage />, { route: `/dokumen-acuan/tabel/${table.id}`, path: '/dokumen-acuan/tabel/:id', user: testUser(role) })
}

describe('ReferenceTableDetailPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(apiClient.post).mockResolvedValue({ data: refTable({ status: 'active' }) })
  })

  it('explains each extraction warning with where to look in the pdf', async () => {
    open()

    expect(await screen.findByRole('heading', { name: 'SBM 2026 · PMK 32/2025' })).toBeInTheDocument()
    expect(screen.getByText('Diekstrak dari pmk32.pdf · 1.429 tarif · dipakai pemeriksaan IV.C')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Perlu Anda periksa (2)' })).toBeInTheDocument()
    const heading = screen.getByRole('heading', { name: 'Judul tanpa tarif (4)' }).closest('li')!
    expect(within(heading).getByText('31.1.a Menteri; 31.1.b Eselon I dan II; 31.1.c Eselon III; dan 1 lainnya · halaman 20, 21, 22')).toBeInTheDocument()
    expect(within(heading).getByText('Tarif per jabatan mungkin tidak terbaca. Cocokkan dengan PDF.')).toBeInTheDocument()
    expect(within(heading).getByText('Lihat semua (4)')).toBeInTheDocument()
    const numbering = screen.getByRole('heading', { name: 'Penomoran butir tidak biasa' }).closest('li')!
    expect(within(numbering).getByText('35.2.2.35 · halaman 31')).toBeInTheDocument()
    expect(within(numbering).queryByText(/Lihat semua/)).not.toBeInTheDocument()
  })

  it('shows the rows with their page and searches all columns', async () => {
    const user = userEvent.setup()
    open()

    const cell = await screen.findByText('Honorarium Narasumber › Eselon I')
    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/reference-tables/t2/rows', { params: { search: undefined, limit: 50, offset: 0 } })
    expect(within(cell.closest('tr')!).getByText('9.1.b')).toBeInTheDocument()
    expect(within(cell.closest('tr')!).getByText('6')).toBeInTheDocument()
    await user.type(screen.getByLabelText('Cari nomor, uraian, atau besaran'), ' narasumber ')
    await user.click(screen.getByRole('button', { name: 'Cari' }))

    expect(apiClient.get).toHaveBeenLastCalledWith('/api/v1/reference-tables/t2/rows', { params: { search: 'narasumber', limit: 50, offset: 0 } })
  })

  it('activating a draft with open warnings asks again and names the table it replaces', async () => {
    const user = userEvent.setup()
    open()

    await user.click(await screen.findByRole('button', { name: 'Aktifkan tabel ini' }))
    const dialog = await screen.findByRole('alertdialog', { name: 'Aktifkan SBM 2026 (PMK 32/2025)?' })
    expect(dialog).toHaveTextContent('Pemeriksaan IV.C berikutnya akan memakai tabel ini, menggantikan SBM 2026 (PMK 32/2025, bawaan sistem).')
    expect(dialog).toHaveTextContent('Masih ada 2 hal yang perlu diperiksa. Tetap aktifkan?')
    expect(dialog).not.toHaveTextContent('dihapus') // tabel bawaan hanya tersembunyi
    await answerConfirm(user, 'Aktifkan')

    expect(apiClient.post).toHaveBeenCalledWith('/api/v1/reference-tables/t2/activate')
  })

  it('activating says the uploaded table it replaces is deleted', async () => {
    const user = userEvent.setup()
    const old = refTable({ id: 't1', legal_basis: 'PMK 1/2025', status: 'active', warnings: [] })
    open(refTable({ warnings: [] }), [refTable({ warnings: [] }), old])

    await user.click(await screen.findByRole('button', { name: 'Aktifkan tabel ini' }))
    const dialog = await screen.findByRole('alertdialog')
    expect(dialog).toHaveTextContent('menggantikan SBM 2026 (PMK 1/2025).')
    expect(dialog).toHaveTextContent('SBM 2026 (PMK 1/2025) lalu dihapus beserta PDF-nya.')
    expect(dialog).not.toHaveTextContent('Tetap aktifkan')
  })

  it('the table in use can be deleted but not activated again', async () => {
    open(refTable({ status: 'active', warnings: [], replacement: 'SBM 2026 (PMK 32/2025, bawaan sistem)' }))

    expect(await screen.findByRole('button', { name: 'Hapus' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Aktifkan|Nonaktifkan/ })).not.toBeInTheDocument()
  })

  it('a draft without warnings says so and still asks to spot-check the pdf', async () => {
    open(refTable({ warnings: [] }))

    expect(await screen.findByText(/Tidak ada masalah yang terdeteksi/)).toHaveTextContent('cocokkan beberapa tarif secara acak dengan PDF')
  })

  it('deleting a draft returns to the list', async () => {
    vi.mocked(apiClient.delete).mockResolvedValue({})
    const user = userEvent.setup()
    open()

    await user.click(await screen.findByRole('button', { name: 'Hapus draf' }))
    await answerConfirm(user, 'Hapus')

    expect(apiClient.delete).toHaveBeenCalledWith('/api/v1/reference-tables/t2')
    expect(await screen.findByTestId('lokasi')).toHaveTextContent('/dokumen-acuan')
  })

  it('a builtin table only shows its rows', async () => {
    open(builtin)

    expect(await screen.findByText('Tabel bawaan sistem · 1.429 tarif · dipakai pemeriksaan IV.C')).toBeInTheDocument()
    expect(await screen.findByText('Honorarium Narasumber › Eselon I')).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: /Perlu Anda periksa/ })).not.toBeInTheDocument()
    for (const name of ['Lihat PDF', 'Hapus draf', 'Hapus', 'Aktifkan tabel ini']) {
      expect(screen.queryByRole('button', { name })).not.toBeInTheDocument()
    }
  })

  it('Satuan Kerja reads the rows and the pdf of the table in use, without warnings or management buttons', async () => {
    const inUse = refTable({ status: 'active' })
    open(inUse, [inUse], 'satker')

    expect(await screen.findByText('Honorarium Narasumber › Eselon I')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Lihat PDF' })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: /Perlu Anda periksa/ })).not.toBeInTheDocument()
    for (const name of ['Hapus draf', 'Hapus', 'Aktifkan tabel ini']) {
      expect(screen.queryByRole('button', { name })).not.toBeInTheDocument()
    }
    expect(apiClient.get).not.toHaveBeenCalledWith('/api/v1/reference-tables')
  })

  it('a BAS table is read by IV.B and lists account codes', async () => {
    const bas = refTable({ id: 'bawaan-bas', table_type: 'bas', fiscal_year: null, legal_basis: 'KEP-331/PB/2021', status: 'active',
      is_builtin: true, filename: null, uploaded_at: null, warnings: [], row_count: 849 })
    open(bas, [bas])

    expect(await screen.findByText('Tabel bawaan sistem · 849 kode akun · dipakai pemeriksaan IV.B')).toBeInTheDocument()
    expect(await screen.findByRole('columnheader', { name: /Kode akun/ })).toBeInTheDocument()
    expect(screen.getByLabelText('Cari kode atau uraian')).toBeInTheDocument()
  })

  it('a failed extraction shows why, without rows', async () => {
    open(refTable({ status: 'failed', error_message: 'Tidak ada tarif yang terbaca dari PDF ini.', warnings: [] }))

    expect(await screen.findByText('Tidak ada tarif yang terbaca dari PDF ini.')).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Isi tabel' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Hapus' })).toBeInTheDocument()
  })
})
