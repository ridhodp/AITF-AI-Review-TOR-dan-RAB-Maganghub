import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../../api/client'
import type { ReferenceDocument } from '../../api/referenceDocuments'
import { answerConfirm, renderAt, testUser } from '../../test-utils'
import ReferenceDocumentsPage from '../ReferenceDocumentsPage'

vi.mock('../../api/client')
// Panel tabel SBM/BAS diuji tersendiri (ReferenceTablesSection.test.tsx).
vi.mock('../ReferenceTablesSection', () => ({ default: () => <p>Bagian tabel SBM/BAS</p> }))

function doc(extra: Partial<ReferenceDocument> = {}): ReferenceDocument {
  return {
    id: 'd1', title: 'PMK 62 Tahun 2023', doc_type: 'pmk', number: '62/2023', effective_year: 2023, validity: 'berlaku',
    filename: 'pmk62.pdf', sha256: 'x', status: 'active', chunks_count: 412, error_message: null, needs_reingest: false,
    uploaded_by: 'id-rocan', uploaded_at: '2026-10-01T02:00:00Z', processed_at: '2026-10-01T02:10:00Z',
    ...extra,
  }
}

const docs = [
  doc(),
  doc({ id: 'd2', title: 'Kepmen 12', doc_type: 'kepmen', status: 'failed', chunks_count: 0, error_message: 'Docling kehabisan memori' }),
  doc({ id: 'd3', title: 'Renstra 2025', doc_type: 'renstra', status: 'processing', chunks_count: 0 }),
  doc({ id: 'd4', title: 'RKP 2024', doc_type: 'rkp', status: 'inactive' }),
  doc({ id: 'd5', title: 'Perpres 12 Tahun 2025', doc_type: 'perpres', needs_reingest: true }),
]

function open() {
  vi.mocked(apiClient.get).mockResolvedValue({ data: docs })
  return renderAt(<ReferenceDocumentsPage />, { user: testUser('rocan') })
}

const row = async (title: string) => (await screen.findByText(title)).closest('tr')!

async function fillUpload(user: ReturnType<typeof userEvent.setup>) {
  await screen.findByText('PMK 62 Tahun 2023')
  await user.click(screen.getByRole('button', { name: 'Tambah dokumen' }))
  await user.upload(screen.getByLabelText('Berkas'), new File(['%PDF-1.7'], 'pmk90.pdf', { type: 'application/pdf' }))
  await user.type(screen.getByLabelText('Judul'), 'PMK 90 Tahun 2024')
  await user.selectOptions(screen.getByLabelText('Jenis dokumen'), 'pmk')
}

describe('ReferenceDocumentsPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(apiClient.post).mockResolvedValue({ data: doc() })
  })

  it('shows each document with its type and ingestion status, without the chunk count', async () => {
    open()
    const active = await row('PMK 62 Tahun 2023')
    expect(within(active).getByText('Peraturan Menteri Keuangan')).toBeInTheDocument()
    expect(within(active).getByText('Aktif')).toBeInTheDocument()
    expect(within(active).queryByText('412')).not.toBeInTheDocument()
    expect(screen.queryByRole('columnheader', { name: /Potongan/ })).not.toBeInTheDocument()
    expect(within(await row('Renstra 2025')).getByText('Sedang diproses')).toBeInTheDocument()
    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/reference-documents', { params: { limit: 50, offset: 0 } })
  })

  it('shows the retry note of a document still being processed, under its status', async () => {
    const note = 'Percobaan 1 dari 4 gagal, mencoba lagi dalam 60 detik. DoclingoError: Doclingo 503: sibuk'
    vi.mocked(apiClient.get).mockResolvedValue({ data: [doc({ id: 'd9', title: 'PMK 41 Tahun 2026', status: 'processing', chunks_count: 0, error_message: note })] })
    renderAt(<ReferenceDocumentsPage />, { user: testUser('rocan') })

    const processing = await row('PMK 41 Tahun 2026')
    expect(within(processing).getByText('Sedang diproses')).toBeInTheDocument()
    expect(within(processing).getByText(note)).toBeInTheDocument()
    expect(within(processing).queryByText('Gagal')).not.toBeInTheDocument()
  })

  it('shows why ingestion failed and lets ROCAN run it again', async () => {
    const user = userEvent.setup()
    open()
    const failed = await row('Kepmen 12')
    expect(within(failed).getByText('Docling kehabisan memori')).toBeInTheDocument()

    await user.click(within(failed).getByRole('button', { name: 'Proses ulang Kepmen 12' }))
    expect(apiClient.post).not.toHaveBeenCalled()
    await user.click(within(screen.getByRole('alertdialog', { name: 'Proses ulang dokumen acuan?' })).getByRole('button', { name: 'Proses ulang' }))

    expect(apiClient.post).toHaveBeenCalledWith('/api/v1/reference-documents/d2/reingest')
  })

  it('opens a PDF in a new tab, fetched with the session token', async () => {
    vi.mocked(apiClient.get).mockImplementation(async (url: string) => (url.endsWith('/file') ? { data: new Blob(['%PDF-']) } : { data: docs }))
    URL.createObjectURL = vi.fn(() => 'blob:acuan')
    const tab = { location: { href: '' }, close: vi.fn() }
    vi.spyOn(window, 'open').mockReturnValue(tab as unknown as Window)
    renderAt(<ReferenceDocumentsPage />, { user: testUser('rocan') })

    await userEvent.setup().click(within(await row('PMK 62 Tahun 2023')).getByRole('button', { name: 'Lihat PDF PMK 62 Tahun 2023' }))

    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/reference-documents/d1/file', { responseType: 'blob', timeout: 0 })
    await waitFor(() => expect(tab.location.href).toBe('blob:acuan'))
  })

  it('deletes a document after confirmation, and offers delete unless it is being processed', async () => {
    vi.mocked(apiClient.delete).mockResolvedValue({ data: null })
    const user = userEvent.setup()
    open()
    expect(within(await row('PMK 62 Tahun 2023')).getByRole('button', { name: 'Hapus PMK 62 Tahun 2023' })).toBeEnabled()
    expect(within(await row('RKP 2024')).getByRole('button', { name: 'Hapus RKP 2024' })).toBeEnabled()
    expect(within(await row('Renstra 2025')).queryByRole('button', { name: /^Hapus/ })).not.toBeInTheDocument()

    await user.click(within(await row('Kepmen 12')).getByRole('button', { name: 'Hapus Kepmen 12' }))

    expect(await answerConfirm(user, 'Hapus')).toHaveTextContent('Kepmen 12')
    expect(apiClient.delete).toHaveBeenCalledWith('/api/v1/reference-documents/d2')
  })

  it('toggles an active document off and an inactive one on, and shows no switch while not ingested', async () => {
    const user = userEvent.setup()
    open()
    const active = within(await row('PMK 62 Tahun 2023')).getByRole('switch', { name: 'Aktif: PMK 62 Tahun 2023' })
    const inactive = within(await row('RKP 2024')).getByRole('switch', { name: 'Aktif: RKP 2024' })
    expect(active).toBeChecked()
    expect(inactive).not.toBeChecked()
    expect(within(await row('Kepmen 12')).queryByRole('switch')).not.toBeInTheDocument()
    expect(within(await row('Renstra 2025')).queryByRole('switch')).not.toBeInTheDocument()

    await user.click(active)
    expect(apiClient.post).toHaveBeenCalledWith('/api/v1/reference-documents/d1/deactivate')

    await user.click(inactive)
    expect(apiClient.post).toHaveBeenCalledWith('/api/v1/reference-documents/d4/activate')
  })

  it('moves the switch before the server answers, ignores a second click meanwhile, and does not reload the list', async () => {
    let answer!: (value: unknown) => void
    vi.mocked(apiClient.post).mockReturnValue(new Promise((resolve) => { answer = resolve }))
    const user = userEvent.setup()
    open()
    const active = within(await row('PMK 62 Tahun 2023')).getByRole('switch', { name: 'Aktif: PMK 62 Tahun 2023' })

    await user.click(active)
    await waitFor(() => expect(active).not.toBeChecked())
    await user.click(active)
    expect(active).not.toBeChecked()
    expect(apiClient.post).toHaveBeenCalledTimes(1)

    answer({ data: doc({ status: 'inactive', filename: 'pmk62-baru.pdf' }) })
    expect(await within(await row('PMK 62 Tahun 2023')).findByText(/pmk62-baru\.pdf/)).toBeInTheDocument()
    expect(active).not.toBeChecked()
    expect(apiClient.get).toHaveBeenCalledTimes(1)
  })

  it('puts the switch back and says why when the server refuses', async () => {
    vi.mocked(apiClient.post).mockRejectedValue({ response: { status: 503, data: { detail: 'Qdrant tidak dapat dihubungi; status dokumen tidak diubah' } } })
    const user = userEvent.setup()
    open()
    const active = within(await row('PMK 62 Tahun 2023')).getByRole('switch', { name: 'Aktif: PMK 62 Tahun 2023' })

    await user.click(active)

    expect(await screen.findByText('Qdrant tidak dapat dihubungi; status dokumen tidak diubah')).toBeInTheDocument()
    expect(active).toBeChecked()
  })

  it('edits the metadata of a document in a panel and closes it after saving', async () => {
    vi.mocked(apiClient.put).mockResolvedValue({ data: doc({ effective_year: 2024 }) })
    const user = userEvent.setup()
    open()
    await user.click(within(await row('PMK 62 Tahun 2023')).getByRole('button', { name: 'Ubah PMK 62 Tahun 2023' }))

    const dialog = screen.getByRole('dialog', { name: 'Ubah dokumen acuan' })
    expect(within(dialog).getByLabelText('Judul')).toHaveValue('PMK 62 Tahun 2023')
    expect(within(dialog).getByLabelText('Jenis dokumen')).toHaveValue('pmk')
    expect(within(dialog).queryByLabelText('Berkas')).not.toBeInTheDocument()
    await user.clear(within(dialog).getByLabelText('Tahun berlaku'))
    await user.type(within(dialog).getByLabelText('Tahun berlaku'), '2024')
    await user.clear(within(dialog).getByLabelText('Nomor'))
    await user.selectOptions(within(dialog).getByLabelText('Status keberlakuan'), 'historis')
    await user.click(within(dialog).getByRole('button', { name: 'Simpan perubahan' }))

    expect(apiClient.put).toHaveBeenCalledWith('/api/v1/reference-documents/d1', {
      title: 'PMK 62 Tahun 2023', doc_type: 'pmk', validity: 'historis', number: null, effective_year: 2024,
    })
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  })

  it('offers no edit while a document is being processed', async () => {
    open()
    expect(within(await row('Renstra 2025')).queryByRole('button', { name: /^Ubah/ })).not.toBeInTheDocument()
    expect(within(await row('RKP 2024')).getByRole('button', { name: 'Ubah RKP 2024' })).toBeInTheDocument()
  })

  it('offers Proses ulang on a waiting document, whose task can be lost when the worker restarts, but not on one being processed', async () => {
    const user = userEvent.setup()
    vi.mocked(apiClient.get).mockResolvedValue({ data: [...docs, doc({ id: 'd6', title: 'PMPPN 4 Tahun 2026', status: 'pending', chunks_count: 0 })] })
    renderAt(<ReferenceDocumentsPage />, { user: testUser('rocan') })

    const waiting = within(await row('PMPPN 4 Tahun 2026')).getByRole('button', { name: 'Proses ulang PMPPN 4 Tahun 2026' })
    expect(waiting).toHaveAttribute('title', 'Masih menunggu antrean. Proses ulang bila tertahan terlalu lama.')
    expect(waiting).not.toHaveClass('tombol-aksi-mendesak')
    expect(within(await row('Renstra 2025')).queryByRole('button', { name: /^Proses ulang/ })).not.toBeInTheDocument()

    await user.click(waiting)
    await user.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Proses ulang' }))
    expect(apiClient.post).toHaveBeenCalledWith('/api/v1/reference-documents/d6/reingest')
  })

  it('offers Proses ulang on every active or failed document, and marks the ones that need it', async () => {
    vi.mocked(apiClient.post).mockResolvedValue({ data: doc({ id: 'd5', status: 'pending' }) })
    const user = userEvent.setup()
    open()
    expect(within(await row('PMK 62 Tahun 2023')).getByRole('button', { name: 'Proses ulang PMK 62 Tahun 2023' })).not.toHaveClass('tombol-aksi-mendesak')
    expect(within(await row('RKP 2024')).queryByRole('button', { name: /^Proses ulang/ })).not.toBeInTheDocument()
    expect(within(await row('Renstra 2025')).queryByRole('button', { name: /^Proses ulang/ })).not.toBeInTheDocument()
    const outdated = await row('Perpres 12 Tahun 2025')
    expect(within(outdated).getByText(/judul atau tahun berubah/i)).toBeInTheDocument()
    const again = within(outdated).getByRole('button', { name: 'Proses ulang Perpres 12 Tahun 2025' })
    expect(again).toHaveClass('tombol-aksi-mendesak')

    await user.click(again)
    await user.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Proses ulang' }))

    expect(apiClient.post).toHaveBeenCalledWith('/api/v1/reference-documents/d5/reingest')
  })

  it('shows the upload form only after "Tambah dokumen" and closes it once the upload succeeds', async () => {
    const user = userEvent.setup()
    open()
    await screen.findByText('PMK 62 Tahun 2023')
    expect(screen.queryByLabelText('Berkas')).not.toBeInTheDocument()

    await fillUpload(user)
    expect(screen.getByRole('dialog', { name: 'Tambah dokumen acuan' })).toHaveAttribute('open')
    await user.click(screen.getByRole('button', { name: 'Unggah dokumen' }))

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(apiClient.post).toHaveBeenCalledTimes(1)
  })

  it('uploads a document once and leaves blank optional fields out', async () => {
    vi.mocked(apiClient.post).mockReturnValue(new Promise(() => {}))
    const user = userEvent.setup()
    open()
    await fillUpload(user)

    await user.dblClick(screen.getByRole('button', { name: 'Unggah dokumen' }))

    expect(apiClient.post).toHaveBeenCalledTimes(1)
    const [url, form] = vi.mocked(apiClient.post).mock.calls[0] as [string, FormData]
    expect(url).toBe('/api/v1/reference-documents')
    expect(Object.fromEntries([...form.entries()].filter(([, value]) => typeof value === 'string'))).toEqual({
      title: 'PMK 90 Tahun 2024', doc_type: 'pmk', validity: 'berlaku',
    })
    expect((form.get('file') as File).name).toBe('pmk90.pdf')
  })

  it('points to the existing document when the same file was uploaded before', async () => {
    vi.mocked(apiClient.post).mockRejectedValue({ response: { status: 409, data: { detail: 'Dokumen dengan isi yang sama sudah diunggah', id: 'd1' } } })
    const user = userEvent.setup()
    open()
    await fillUpload(user)
    await user.click(screen.getByRole('button', { name: 'Unggah dokumen' }))

    expect(await screen.findByText('Dokumen ini sudah pernah diunggah.')).toBeInTheDocument()
    expect(await row('PMK 62 Tahun 2023')).toHaveClass('dipilih')
  })

  it('does not upload without a file', async () => {
    const user = userEvent.setup()
    open()
    await screen.findByText('PMK 62 Tahun 2023')
    await user.click(screen.getByRole('button', { name: 'Tambah dokumen' }))
    await user.type(screen.getByLabelText('Judul'), 'PMK 90')
    await user.selectOptions(screen.getByLabelText('Jenis dokumen'), 'pmk')
    await user.click(screen.getByRole('button', { name: 'Unggah dokumen' }))

    expect(await screen.findByText('Pilih berkas yang akan diunggah.')).toBeInTheDocument()
    expect(apiClient.post).not.toHaveBeenCalled()
  })
})

describe('ReferenceDocumentsPage for Satuan Kerja (read only)', () => {
  const publicDoc = (extra = {}) => ({
    id: 'p1', title: 'PMK 62 Tahun 2023', doc_type: 'pmk', number: '62/2023', effective_year: 2023, validity: 'berlaku',
    uploaded_at: '2026-10-01T02:00:00Z', ...extra,
  })

  function openAsSatker(rows = [publicDoc(), publicDoc({ id: 'p2', title: 'Renstra 2025', doc_type: 'renstra', number: null })]) {
    vi.mocked(apiClient.get).mockResolvedValue({ data: rows, headers: { 'x-total-count': String(rows.length) } })
    return renderAt(<ReferenceDocumentsPage />, { user: testUser('satker') })
  }

  beforeEach(() => vi.clearAllMocks())

  it('lists the active documents from the read-only endpoint, with no management controls', async () => {
    openAsSatker()

    expect(await screen.findByText('PMK 62 Tahun 2023')).toBeInTheDocument()
    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/reference-documents/active', { params: { limit: expect.any(Number), offset: 0 } })
    expect(screen.getByText('Renstra 2025')).toBeInTheDocument()
    expect(screen.getByText(/hanya untuk dibaca/)).toBeInTheDocument()
    for (const name of ['Tambah dokumen', /^Ubah /, /^Hapus /, /^Proses ulang/]) expect(screen.queryByRole('button', { name })).not.toBeInTheDocument()
    expect(screen.queryByRole('switch')).not.toBeInTheDocument()
    expect(screen.queryByText('Pemrosesan')).not.toBeInTheDocument()
    expect(screen.queryByText('Potongan')).not.toBeInTheDocument()
  })

  it('filters the page by document type', async () => {
    const user = userEvent.setup()
    openAsSatker()
    await screen.findByText('PMK 62 Tahun 2023')

    await user.selectOptions(screen.getByLabelText('Jenis dokumen'), 'renstra')
    expect(screen.getByText('PMK 62 Tahun 2023')).toBeInTheDocument()  // belum diterapkan
    await user.click(screen.getByRole('button', { name: 'Terapkan' }))

    expect(screen.queryByText('PMK 62 Tahun 2023')).not.toBeInTheDocument()
    expect(screen.getByText('Renstra 2025')).toBeInTheDocument()
  })

  it('shows the SBM/BAS tables in use above the documents, like the ROCAN page but read only', async () => {
    openAsSatker()

    const documents = await screen.findByRole('region', { name: 'Dokumen untuk penilaian substansi' })
    // Bagian tabel (isinya diuji di ReferenceTablesSection.test) ada di atas daftar dokumen, seperti halaman ROCAN.
    const tables = screen.getByText('Bagian tabel SBM/BAS')
    expect(tables.compareDocumentPosition(documents) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('says so when no document is in use', async () => {
    openAsSatker([])

    expect(await screen.findByText('Belum ada dokumen acuan yang dipakai.')).toBeInTheDocument()
  })
})
