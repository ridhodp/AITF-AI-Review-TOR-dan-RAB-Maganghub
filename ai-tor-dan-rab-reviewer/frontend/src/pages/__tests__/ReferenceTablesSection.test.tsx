import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../../api/client'
import type { ReferenceTable } from '../../api/referenceTables'
import { answerConfirm, renderAt, testUser } from '../../test-utils'
import ReferenceTablesSection from '../ReferenceTablesSection'

vi.mock('../../api/client')

function refTable(extra: Partial<ReferenceTable> = {}): ReferenceTable {
  return {
    id: 't1', table_type: 'sbm', fiscal_year: 2027, legal_basis: 'KMK 296/2026', status: 'active', is_builtin: false,
    filename: 'kmk296.pdf', row_count: 1429, warnings: [], error_message: null, uploaded_at: '2026-12-03T02:00:00Z',
    activated_at: '2026-12-03T03:00:00Z', replacement: 'SBM 2027 (KMK 296/2026, bawaan sistem)', ...extra,
  }
}

const WARNING = { kode: 'judul_tanpa_tarif', judul: 'Judul tanpa tarif', penjelasan: 'Cocokkan dengan PDF.', jumlah: 3, lokasi: ['31.1.a Menteri'], halaman: [20] }
const builtin2026 = refTable({ id: 'bawaan-sbm-2026', fiscal_year: 2026, legal_basis: 'PMK 32/2025', is_builtin: true, filename: null, uploaded_at: null, replacement: null })
const builtinBas = refTable({ id: 'bawaan-bas', table_type: 'bas', fiscal_year: null, legal_basis: 'KEP-331/PB/2021', is_builtin: true, filename: null, uploaded_at: null, replacement: null })
const tables = [
  // Tabel aktif tahun lain lebih dulu: "akan menggantikan" hanya menyebut tabel dengan jenis dan tahun yang sama.
  builtin2026,
  refTable({ id: 't2', legal_basis: 'KMK 300/2026', status: 'draft', warnings: [WARNING, { ...WARNING, kode: 'penomoran' }], filename: 'kmk300.pdf', replacement: null }),
  refTable(),
  refTable({ id: 't3', table_type: 'bas', fiscal_year: null, legal_basis: 'KEP 9/2026', status: 'failed', row_count: 0, error_message: 'Tidak ada kode akun 6 digit yang terbaca.', replacement: null }),
  builtinBas,
]

function open(list = tables, role: 'rocan' | 'satker' = 'rocan') {
  vi.mocked(apiClient.get).mockResolvedValue({ data: list })
  return renderAt(<ReferenceTablesSection />, { user: testUser(role) })
}

const row = async (name: string) => (await screen.findByRole('link', { name })).closest('tr')!

describe('ReferenceTablesSection', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(apiClient.post).mockResolvedValue({ data: refTable() })
  })

  it('lists the table in use for each type and year, the draft that will replace it, and what it still needs', async () => {
    open()

    const draft = await row('Lihat tabel SBM 2027 (KMK 300/2026)')
    expect(within(draft).getByText('Draf')).toBeInTheDocument()
    expect(within(draft).getByText('2 hal perlu Anda periksa sebelum diaktifkan.')).toBeInTheDocument()
    expect(within(draft).getByText('Akan menggantikan SBM 2027 (KMK 296/2026).')).toBeInTheDocument()
    expect(within(draft).getByRole('link', { name: 'Lihat tabel SBM 2027 (KMK 300/2026)' })).toHaveAttribute('href', '/dokumen-acuan/tabel/t2')
    const active = await row('Lihat tabel SBM 2027 (KMK 296/2026)')
    expect(within(active).getByText('Aktif')).toBeInTheDocument()
    expect(within(active).queryByText(/Akan menggantikan/)).not.toBeInTheDocument()
    const builtin = await row('Lihat tabel SBM 2026 (PMK 32/2025, bawaan sistem)')
    expect(within(builtin).getByText('Bawaan sistem')).toBeInTheDocument()
    expect(within(builtin).queryByRole('button', { name: /Hapus/ })).not.toBeInTheDocument()
    expect(within(builtin).queryByRole('button', { name: /Lihat PDF/ })).not.toBeInTheDocument() // tabel bawaan tanpa PDF
    const failed = screen.getByText('Tidak ada kode akun 6 digit yang terbaca.').closest('tr')!
    expect(within(failed).getByText('Gagal')).toBeInTheDocument()
    expect(within(failed).getByText('Akan menggantikan BAS (KEP-331/PB/2021, bawaan sistem).')).toBeInTheDocument()
    expect(within(failed).queryByRole('link')).not.toBeInTheDocument()
    expect(within(failed).getByRole('button', { name: 'Lihat PDF BAS (KEP 9/2026)' })).toBeInTheDocument()
    expect(within(failed).getByText('–')).toBeInTheDocument() // jumlah baris tabel yang gagal tidak berarti
    expect(screen.queryByRole('switch')).not.toBeInTheDocument() // tidak ada lagi aktif/nonaktif di daftar
    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/reference-tables')
  })

  it('the eye icon opens the source pdf in a new tab; the table itself is behind "Lihat tabel"', async () => {
    const tab = { location: { href: '' }, close: vi.fn() }
    const newTab = vi.spyOn(window, 'open').mockReturnValue(tab as unknown as Window)
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:pdf')
    const user = userEvent.setup()
    open()

    const active = await row('Lihat tabel SBM 2027 (KMK 296/2026)')
    expect(within(active).getByRole('link', { name: 'Lihat tabel SBM 2027 (KMK 296/2026)' })).toHaveTextContent('Lihat tabel')
    expect(within(active).getByRole('link', { name: /Lihat tabel/ })).toHaveAttribute('href', '/dokumen-acuan/tabel/t1')
    vi.mocked(apiClient.get).mockResolvedValueOnce({ data: new Blob(['%PDF-1.7']) })
    await user.click(within(active).getByRole('button', { name: 'Lihat PDF SBM 2027 (KMK 296/2026)' }))

    expect(newTab).toHaveBeenCalledWith('', '_blank')
    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/reference-tables/t1/file', { responseType: 'blob', timeout: 0 })
    await vi.waitFor(() => expect(tab.location.href).toBe('blob:pdf'))
    newTab.mockRestore()
  })

  it('deleting the table in use says which table checks use instead', async () => {
    vi.mocked(apiClient.delete).mockResolvedValue({})
    const user = userEvent.setup()
    open()

    await user.click(await screen.findByRole('button', { name: 'Hapus SBM 2027 (KMK 296/2026)' }))
    const dialog = await screen.findByRole('alertdialog', { name: 'Hapus SBM 2027 (KMK 296/2026)?' })
    expect(dialog).toHaveTextContent('Pemeriksaan IV.C berikutnya akan memakai: SBM 2027 (KMK 296/2026, bawaan sistem).')
    expect(dialog).toHaveTextContent('Hasil reviu yang sudah selesai tidak berubah.')
    expect(apiClient.delete).not.toHaveBeenCalled()
    await answerConfirm(user, 'Hapus')

    expect(apiClient.delete).toHaveBeenCalledWith('/api/v1/reference-tables/t1')
  })

  it('deletes a failed table after confirmation', async () => {
    vi.mocked(apiClient.delete).mockResolvedValue({})
    const user = userEvent.setup()
    open()

    await user.click(await screen.findByRole('button', { name: 'Hapus BAS (KEP 9/2026)' }))
    const dialog = await screen.findByRole('alertdialog', { name: 'Hapus tabel yang gagal diproses?' })
    expect(dialog).not.toHaveTextContent('akan memakai')
    await answerConfirm(user, 'Hapus')

    expect(apiClient.delete).toHaveBeenCalledWith('/api/v1/reference-tables/t3')
  })

  it('warns in red which table a new upload will replace, following the chosen year', async () => {
    const user = userEvent.setup()
    open()

    await user.click(await screen.findByRole('button', { name: 'Tambah dokumen SBM/BAS' }))
    const year = screen.getByLabelText('Tahun anggaran')
    await user.clear(year)
    await user.type(year, '2027')
    const notice = screen.getByRole('status')
    expect(notice).toHaveClass('kotak-ganti')
    expect(notice).toHaveTextContent('SBM 2027 sudah ada: KMK 296/2026. Dokumen ini akan menggantikannya untuk pemeriksaan IV.C TA 2027 setelah Anda memeriksa dan mengaktifkannya. Dokumen lama lalu dihapus.')
    expect(notice).toHaveTextContent('Draf SBM 2027 (KMK 300/2026) yang belum diaktifkan akan dihapus.')

    await user.clear(year)
    await user.type(year, '2026')
    expect(screen.getByRole('status')).toHaveTextContent('SBM 2026 sudah ada: PMK 32/2025, bawaan sistem.')
    expect(screen.getByRole('status')).not.toHaveTextContent(/dihapus/) // tabel bawaan tidak dihapus

    await user.clear(year)
    await user.type(year, '2028')
    expect(screen.queryByRole('status')).not.toBeInTheDocument()

    await user.selectOptions(screen.getByLabelText('Jenis tabel'), 'bas')
    expect(screen.getByRole('status')).toHaveTextContent('BAS sudah ada: KEP-331/PB/2021, bawaan sistem. Dokumen ini akan menggantikannya untuk pemeriksaan IV.B setelah')
    expect(screen.getByRole('status')).toHaveTextContent('Unggahan BAS (KEP 9/2026) yang gagal diproses akan dihapus.')
  })

  it('a year without a table in use still warns that its unactivated draft is deleted', async () => {
    const user = userEvent.setup()
    open([builtin2026, refTable({ id: 't5', fiscal_year: 2029, legal_basis: 'PMK 7/2028', status: 'draft', replacement: null })])

    await user.click(await screen.findByRole('button', { name: 'Tambah dokumen SBM/BAS' }))
    await user.clear(screen.getByLabelText('Tahun anggaran'))
    await user.type(screen.getByLabelText('Tahun anggaran'), '2029')

    expect(screen.getByRole('status')).toHaveTextContent('Draf SBM 2029 (PMK 7/2028) yang belum diaktifkan akan dihapus.')
    expect(screen.getByRole('status')).not.toHaveTextContent('sudah ada')
  })

  it('a new upload waits while the previous one for that year is still being extracted', async () => {
    const user = userEvent.setup()
    open([builtin2026, refTable({ id: 't4', fiscal_year: 2026, legal_basis: 'PMK 5/2026', status: 'processing', replacement: null })])

    await user.click(await screen.findByRole('button', { name: 'Tambah dokumen SBM/BAS' }))
    await user.clear(screen.getByLabelText('Tahun anggaran'))
    await user.type(screen.getByLabelText('Tahun anggaran'), '2026')

    expect(screen.getByRole('status')).toHaveTextContent('SBM 2026 (PMK 5/2026) masih diproses. Tunggu sampai selesai sebelum mengunggah dokumen SBM 2026 lagi.')
    expect(within(screen.getByRole('dialog')).getByRole('button', { name: 'Unggah dokumen' })).toBeDisabled()
  })

  it('uploads an SBM pdf with its year and legal basis', async () => {
    const user = userEvent.setup()
    open()

    await user.click(await screen.findByRole('button', { name: 'Tambah dokumen SBM/BAS' }))
    await user.clear(screen.getByLabelText('Tahun anggaran'))
    await user.type(screen.getByLabelText('Tahun anggaran'), '2028')
    await user.type(screen.getByLabelText('Dasar hukum'), ' PMK 12/2027 ')
    await user.upload(screen.getByLabelText('Berkas PDF'), new File(['%PDF-1.7'], 'pmk12.pdf', { type: 'application/pdf' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Unggah dokumen' }))

    const [url, body] = vi.mocked(apiClient.post).mock.calls[0] as [string, FormData]
    expect(url).toBe('/api/v1/reference-tables')
    expect(Object.fromEntries([...body.entries()].filter(([key]) => key !== 'file')))
      .toEqual({ table_type: 'sbm', legal_basis: 'PMK 12/2027', fiscal_year: '2028' })
    expect((body.get('file') as File).name).toBe('pmk12.pdf')
  })

  it('a BAS upload has no year', async () => {
    const user = userEvent.setup()
    open()

    await user.click(await screen.findByRole('button', { name: 'Tambah dokumen SBM/BAS' }))
    await user.selectOptions(screen.getByLabelText('Jenis tabel'), 'bas')
    expect(screen.queryByLabelText('Tahun anggaran')).not.toBeInTheDocument()
    expect(screen.getByText(/Penjelasan Uraian Segmen Akun Belanja/)).toBeInTheDocument()
    await user.type(screen.getByLabelText('Dasar hukum'), 'KEP-331/PB/2021')
    await user.upload(screen.getByLabelText('Berkas PDF'), new File(['%PDF-1.7'], 'kep331.pdf', { type: 'application/pdf' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Unggah dokumen' }))

    const body = vi.mocked(apiClient.post).mock.calls[0][1] as FormData
    expect(body.get('table_type')).toBe('bas')
    expect(body.has('fiscal_year')).toBe(false)
  })

  it('Satuan Kerja sees the tables in use with their rows and pdf, but cannot add or delete', async () => {
    open([refTable(), builtinBas], 'satker')

    const active = await row('Lihat tabel SBM 2027 (KMK 296/2026)')
    expect(within(active).getByText('Aktif')).toBeInTheDocument()
    expect(within(active).getByRole('button', { name: 'Lihat PDF SBM 2027 (KMK 296/2026)' })).toBeInTheDocument()
    expect(within(active).queryByRole('button', { name: /Hapus/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Tambah dokumen SBM/BAS' })).not.toBeInTheDocument()
    expect(screen.getByText(/Daftar ini hanya untuk dibaca/)).toBeInTheDocument()
  })

  it('a pdf uploaded before is reported and its row highlighted', async () => {
    vi.mocked(apiClient.post).mockRejectedValue({ response: { status: 409, data: { id: 't2', detail: 'sama' } } })
    const user = userEvent.setup()
    open()

    await user.click(await screen.findByRole('button', { name: 'Tambah dokumen SBM/BAS' }))
    await user.type(screen.getByLabelText('Dasar hukum'), 'KMK 300/2026')
    await user.upload(screen.getByLabelText('Berkas PDF'), new File(['%PDF-1.7'], 'kmk300.pdf', { type: 'application/pdf' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Unggah dokumen' }))

    expect(await screen.findByText('PDF ini sudah pernah diunggah untuk tabel yang sama.')).toBeInTheDocument()
    expect(await row('Lihat tabel SBM 2027 (KMK 300/2026)')).toHaveClass('dipilih')
  })
})
