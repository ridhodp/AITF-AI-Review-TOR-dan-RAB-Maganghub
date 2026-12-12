import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../../api/client'
import { request } from '../../test-fixtures'
import { answerConfirm, renderAt, testUser } from '../../test-utils'
import YearSelect from '../../components/YearSelect'
import { useYearStore } from '../../hooks/useFiscalYear'
import SubmitRequestPage from '../SubmitRequestPage'

vi.mock('../../api/client')

const satker = testUser('satker', {
  unit_eselon1_code: 'E1', unit_eselon1_name: 'Ditjen KPM', unit_eselon2_code: 'E2', unit_eselon2_name: 'Direktorat Informasi Publik',
})

const row = {
  id: 'row1', dataset_id: 'd1', fiscal_year: 2026,
  program: { code: '059.GH', name: 'Program Komunikasi Publik' },
  activity: { code: '4511', name: 'Pengelolaan informasi' },
  kro: { code: 'PBM', name: 'Kebijakan' },
  ro: { code: '001', name: 'Konten informasi' },
  unit_eselon1: { code: 'E1', name: 'Ditjen KPM' },
  unit_eselon2: { code: 'E2', name: 'Direktorat Informasi Publik' },
}

function masterDataAvailable() {
  vi.mocked(apiClient.get).mockImplementation(async (url: string) => {
    if (url.endsWith('/fiscal-years')) return { data: [{ fiscal_year: 2026 }, { fiscal_year: 2027 }] }
    if (url.endsWith('/programs')) return { data: [row.program] }
    if (url.endsWith('/activities')) return { data: [row.activity] }
    if (url.endsWith('/kros')) return { data: [row.kro] }
    if (url.endsWith('/ros')) return { data: [row] }
    throw new Error(`unexpected GET ${url}`)
  })
}

function withCategories() {
  const masterData = vi.mocked(apiClient.get).getMockImplementation()!
  vi.mocked(apiClient.get).mockImplementation(async (url: string, config) => {
    if (url === '/api/v1/categories') {
      return { data: [
        { code: 'K1', name: 'Program Wajib', description: '', criteria: [], is_active: true, updated_at: '' },
        { code: 'K2', name: 'RO Prioritas Strategis', description: '', criteria: [], is_active: true, updated_at: '' },
        { code: 'K3', name: 'RO Strategis/Diskresioner', description: '', criteria: [], is_active: false, updated_at: '' },
        { code: 'K4', name: 'RO Non-Strategis', description: '', criteria: [], is_active: true, updated_at: '' },
      ] }
    }
    return masterData(url, config)
  })
}

function pdf(name: string) {
  return new File(['%PDF-1.7'], name, { type: 'application/pdf' })
}

async function chooseHierarchy(user: ReturnType<typeof userEvent.setup>, year = '2026') {
  await screen.findByRole('option', { name: year })
  await user.selectOptions(screen.getByLabelText('Tahun anggaran'), year)
  await screen.findByRole('option', { name: /059\.GH/ })
  await user.selectOptions(screen.getByLabelText('Program'), '059.GH')
  await screen.findByRole('option', { name: /4511/ })
  await user.selectOptions(screen.getByLabelText('Kegiatan'), '4511')
  await screen.findByRole('option', { name: /PBM/ })
  await user.selectOptions(screen.getByLabelText('Klasifikasi Rincian Output (KRO)'), 'PBM')
  await screen.findByRole('option', { name: /001/ })
  await user.selectOptions(screen.getByLabelText('Rincian Output (RO)'), 'row1')
}

describe('SubmitRequestPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    useYearStore.setState({ year: null })
  })

  it('explains that master data is missing and blocks sending', async () => {
    vi.mocked(apiClient.get).mockRejectedValue({ response: { status: 404, data: { detail: 'Not Found' } } })
    renderAt(<><YearSelect /><SubmitRequestPage /></>, { user: satker })

    expect(await screen.findByText(/Data Master RO belum tersedia/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Kirim pengajuan' })).toBeDisabled()
  })

  it('blocks sending when no fiscal year has an active dataset', async () => {
    vi.mocked(apiClient.get).mockResolvedValue({ data: [] })
    renderAt(<><YearSelect /><SubmitRequestPage /></>, { user: satker })

    expect(await screen.findByText(/Data Master RO belum tersedia/)).toBeInTheDocument()
  })

  it('asks each level with all of its parent codes', async () => {
    masterDataAvailable()
    const user = userEvent.setup()
    renderAt(<><YearSelect /><SubmitRequestPage /></>, { user: satker })

    await chooseHierarchy(user)

    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/master-data/programs', { params: { fiscal_year: 2026 } })
    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/master-data/activities', { params: { fiscal_year: 2026, program_code: '059.GH' } })
    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/master-data/ros', {
      params: { fiscal_year: 2026, program_code: '059.GH', activity_code: '4511', kro_code: 'PBM' },
    })
    expect(screen.getByText('Direktorat Informasi Publik')).toBeInTheDocument()
  })

  it('takes the fiscal year from the top bar instead of asking for it again', async () => {
    masterDataAvailable()
    renderAt(<><YearSelect /><SubmitRequestPage /></>, { user: satker })

    // Hanya satu pemilih tahun (di bilah atas); tahun terbaru terpilih dan program tahun itu langsung bisa dipilih.
    expect(await screen.findByRole('option', { name: /059\.GH/ })).toBeInTheDocument()
    expect(screen.getAllByLabelText('Tahun anggaran')).toHaveLength(1)
    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/master-data/programs', { params: { fiscal_year: 2027 } })
  })

  it('asks for one fiscal year when "Semua tahun" is chosen in the top bar', async () => {
    masterDataAvailable()
    const user = userEvent.setup()
    renderAt(<><YearSelect /><SubmitRequestPage /></>, { user: satker })
    await screen.findByRole('option', { name: /059\.GH/ })

    await user.selectOptions(screen.getByLabelText('Tahun anggaran'), 'semua')

    expect(screen.getByText('Pengajuan dibuat untuk satu tahun anggaran. Pilih tahunnya di bilah atas.')).toBeInTheDocument()
    expect(screen.getByLabelText('Program')).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Kirim pengajuan' })).toBeDisabled()
  })

  it('clears the lower levels when a parent changes', async () => {
    masterDataAvailable()
    const user = userEvent.setup()
    renderAt(<><YearSelect /><SubmitRequestPage /></>, { user: satker })
    await chooseHierarchy(user)

    await user.selectOptions(screen.getByLabelText('Tahun anggaran'), '2027')

    expect(screen.getByLabelText('Program')).toHaveValue('')
    expect(screen.getByLabelText('Rincian Output (RO)')).toHaveValue('')
  })

  it('sends the chosen RO row and both files once, then opens the new request', async () => {
    masterDataAvailable()
    vi.mocked(apiClient.post).mockResolvedValue({ data: request({ id: 'baru1' }) })
    const user = userEvent.setup()
    renderAt(<><YearSelect /><SubmitRequestPage /></>, { user: satker, route: '/pengajuan/baru', path: '/pengajuan/baru' })
    await chooseHierarchy(user, '2027')
    await user.type(screen.getByLabelText('Judul usulan'), 'Diseminasi informasi publik')
    await user.type(screen.getByLabelText('Deskripsi'), 'Uraian singkat')
    await user.selectOptions(screen.getByLabelText('Kategori usulan'), 'K2')
    await user.upload(screen.getByLabelText('PDF TOR'), pdf('tor.pdf'))
    await user.upload(screen.getByLabelText('PDF RAB'), pdf('rab.pdf'))

    await user.dblClick(screen.getByRole('button', { name: 'Kirim pengajuan' }))

    expect(await screen.findByTestId('lokasi')).toHaveTextContent('/pengajuan/baru1')
    expect(apiClient.post).toHaveBeenCalledTimes(1)
    const [url, form, config] = vi.mocked(apiClient.post).mock.calls[0] as [string, FormData, { timeout: number }]
    expect(url).toBe('/api/v1/review-requests')
    // Dua PDF 20 MB tidak selesai dalam batas 30 detik bawaan klien pada jaringan lambat.
    expect(config.timeout).toBe(0)
    expect(Object.fromEntries([...form.entries()].filter(([, value]) => typeof value === 'string'))).toEqual({
      master_ro_row_id: 'row1', fiscal_year: '2027', title: 'Diseminasi informasi publik', description: 'Uraian singkat', proposal_category: 'K2',
    })
    expect((form.get('tor_file') as File).name).toBe('tor.pdf')
    expect((form.get('rab_file') as File).name).toBe('rab.pdf')
  })

  it('does not send without both files', async () => {
    masterDataAvailable()
    const user = userEvent.setup()
    renderAt(<><YearSelect /><SubmitRequestPage /></>, { user: satker })
    await chooseHierarchy(user)
    await user.type(screen.getByLabelText('Judul usulan'), 'Judul')
    await user.type(screen.getByLabelText('Deskripsi'), 'Uraian')
    await user.selectOptions(screen.getByLabelText('Kategori usulan'), 'K1')
    await user.upload(screen.getByLabelText('PDF TOR'), pdf('tor.pdf'))

    await user.click(screen.getByRole('button', { name: 'Kirim pengajuan' }))

    expect(await screen.findByText('Lampirkan PDF TOR dan PDF RAB sebelum mengirim.')).toBeInTheDocument()
    expect(apiClient.post).not.toHaveBeenCalled()
  })

  it('shows the backend message when the request is rejected', async () => {
    masterDataAvailable()
    vi.mocked(apiClient.post).mockRejectedValue({ response: { status: 422, data: { detail: 'RO tidak sesuai dengan unit akun' } } })
    const user = userEvent.setup()
    renderAt(<><YearSelect /><SubmitRequestPage /></>, { user: satker })
    await chooseHierarchy(user)
    await user.type(screen.getByLabelText('Judul usulan'), 'Judul')
    await user.type(screen.getByLabelText('Deskripsi'), 'Uraian')
    await user.selectOptions(screen.getByLabelText('Kategori usulan'), 'K1')
    await user.upload(screen.getByLabelText('PDF TOR'), pdf('tor.pdf'))
    await user.upload(screen.getByLabelText('PDF RAB'), pdf('rab.pdf'))
    await user.click(screen.getByRole('button', { name: 'Kirim pengajuan' }))

    expect(await screen.findByText('RO tidak sesuai dengan unit akun')).toBeInTheDocument()
  })

  it('offers only active categories with their current names', async () => {
    masterDataAvailable()
    withCategories()
    renderAt(<><YearSelect /><SubmitRequestPage /></>, { user: satker })

    const select = screen.getByLabelText('Kategori usulan')
    expect(await within(select).findByRole('option', { name: 'K1 – Program Wajib' })).toBeInTheDocument()
    expect(within(select).queryByRole('option', { name: /K3/ })).not.toBeInTheDocument()
    expect(within(select).getByRole('option', { name: 'K4 – RO Non-Strategis' })).toBeInTheDocument()
  })

  it('shows the chosen category description', async () => {
    masterDataAvailable()
    withCategories()
    const masterData = vi.mocked(apiClient.get).getMockImplementation()!
    vi.mocked(apiClient.get).mockImplementation(async (url: string, config) => {
      if (url === '/api/v1/categories') {
        const { data } = await masterData(url, config) as { data: { code: string }[] }
        return { data: data.map((row) => (row.code === 'K2' ? { ...row, description: 'RO prioritas yang ditetapkan Menteri.' } : row)) }
      }
      return masterData(url, config)
    })
    const user = userEvent.setup()
    renderAt(<><YearSelect /><SubmitRequestPage /></>, { user: satker })

    expect(screen.getByText('Deskripsi kategori tampil setelah kategori dipilih.')).toBeInTheDocument()
    await within(screen.getByLabelText('Kategori usulan')).findByRole('option', { name: /K2/ })
    await user.selectOptions(screen.getByLabelText('Kategori usulan'), 'K2')

    expect(screen.getByText('RO prioritas yang ditetapkan Menteri.')).toBeInTheDocument()
  })

  it('clears the hierarchy, category and files with Kosongkan', async () => {
    masterDataAvailable()
    const user = userEvent.setup()
    renderAt(<><YearSelect /><SubmitRequestPage /></>, { user: satker })
    await chooseHierarchy(user)
    await user.selectOptions(screen.getByLabelText('Kategori usulan'), 'K1')
    await user.upload(screen.getByLabelText('PDF TOR'), pdf('tor.pdf'))
    expect(screen.getByText(/tor\.pdf/)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Kosongkan' }))

    expect(screen.getByLabelText('Tahun anggaran')).toHaveValue('2026')  // tahun di bilah atas tidak ikut dikosongkan
    expect(screen.getByLabelText('Program')).toHaveValue('')
    expect(screen.getByLabelText('Kategori usulan')).toHaveValue('')
    expect(screen.queryByText(/tor\.pdf/)).not.toBeInTheDocument()
  })
})

const savedDraft = {
  id: 'd1', parent_request_id: null, parent_version_number: null, parent_title: null,
  master_ro_row_id: 'row1', fiscal_year: 2026,
  hierarchy: { program_code: '059.GH', activity_code: '4511', kro_code: 'PBM', ro_code: '001', ro_name: 'Konten informasi' },
  title: 'Diseminasi', description: 'Uraian draf', proposal_category: 'K1',
  tor_filename: 'tor-draf.pdf', tor_size_bytes: 1048576, rab_filename: 'rab-draf.pdf', rab_size_bytes: 2097152,
  created_at: '2026-11-27T01:00:00Z', updated_at: '2026-11-27T01:00:00Z',
}

function withDraft(draft: object = savedDraft) {
  const masterData = vi.mocked(apiClient.get).getMockImplementation()!
  vi.mocked(apiClient.get).mockImplementation(async (url: string, config) => {
    if (url === '/api/v1/review-request-drafts/d1') return { data: draft }
    return masterData(url, config)
  })
}

const strings = (form: FormData) => Object.fromEntries([...form.entries()].filter(([, value]) => typeof value === 'string'))

describe('SubmitRequestPage drafts', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    useYearStore.setState({ year: null })
  })

  it('saves an incomplete form as a draft without the empty fields and opens its own address', async () => {
    masterDataAvailable()
    vi.mocked(apiClient.post).mockResolvedValue({ data: { ...savedDraft, master_ro_row_id: null, hierarchy: null, description: null } })
    const user = userEvent.setup()
    renderAt(<><YearSelect /><SubmitRequestPage /></>, { user: satker, route: '/pengajuan/baru', path: '/pengajuan/baru' })
    await screen.findByRole('option', { name: /059\.GH/ })
    await user.type(screen.getByLabelText('Judul usulan'), '  Diseminasi  ')
    await user.upload(screen.getByLabelText('PDF TOR'), pdf('tor.pdf'))

    await user.click(screen.getByRole('button', { name: 'Simpan draf' }))

    expect(await screen.findByTestId('lokasi')).toHaveTextContent('/pengajuan/draf/d1')
    const [url, form] = vi.mocked(apiClient.post).mock.calls[0] as [string, FormData]
    expect(url).toBe('/api/v1/review-request-drafts')
    expect(strings(form)).toEqual({ fiscal_year: '2027', title: 'Diseminasi' })
    expect((form.get('tor_file') as File).name).toBe('tor.pdf')
    expect(form.has('rab_file')).toBe(false)
  })

  it('opens a draft on its fiscal year with its values and stored PDFs', async () => {
    masterDataAvailable()
    withDraft()
    renderAt(<SubmitRequestPage />, { user: satker, route: '/pengajuan/draf/d1', path: '/pengajuan/draf/:id' })

    expect(await screen.findByLabelText('Judul usulan')).toHaveValue('Diseminasi')
    expect(useYearStore.getState().year).toBe(2026)
    expect(screen.getByLabelText('Deskripsi')).toHaveValue('Uraian draf')
    expect(await screen.findByRole('option', { name: /001 – Konten informasi/ })).toBeInTheDocument()
    expect(screen.getByLabelText('Rincian Output (RO)')).toHaveValue('row1')
    expect(screen.getByLabelText('Kategori usulan')).toHaveValue('K1')
    expect(screen.getByText(/Tersimpan di draf: tor-draf\.pdf \(1\.00 MB\)/)).toBeInTheDocument()
    expect(screen.getByText(/Tersimpan di draf: rab-draf\.pdf/)).toBeInTheDocument()
  })

  it('sends a draft by saving the latest changes first, without re-uploading stored PDFs', async () => {
    masterDataAvailable()
    withDraft()
    vi.mocked(apiClient.put).mockResolvedValue({ data: { ...savedDraft, title: 'Judul baru' } })
    vi.mocked(apiClient.post).mockResolvedValue({ data: request({ id: 'baru1' }) })
    const user = userEvent.setup()
    renderAt(<SubmitRequestPage />, { user: satker, route: '/pengajuan/draf/d1', path: '/pengajuan/draf/:id' })
    await screen.findByRole('option', { name: /001 – Konten informasi/ })
    await user.clear(screen.getByLabelText('Judul usulan'))
    await user.type(screen.getByLabelText('Judul usulan'), 'Judul baru')

    await user.dblClick(screen.getByRole('button', { name: 'Kirim pengajuan' }))

    expect(await screen.findByTestId('lokasi')).toHaveTextContent('/pengajuan/baru1')
    const [putUrl, form] = vi.mocked(apiClient.put).mock.calls[0] as [string, FormData]
    expect(putUrl).toBe('/api/v1/review-request-drafts/d1')
    expect(strings(form)).toEqual({
      master_ro_row_id: 'row1', fiscal_year: '2026', title: 'Judul baru', description: 'Uraian draf', proposal_category: 'K1',
    })
    expect(apiClient.post).toHaveBeenCalledTimes(1)
    expect(apiClient.post).toHaveBeenCalledWith('/api/v1/review-request-drafts/d1/submit')
  })

  it('replaces a stored PDF with a newly chosen one and keeps the other', async () => {
    masterDataAvailable()
    withDraft()
    vi.mocked(apiClient.put).mockResolvedValue({ data: { ...savedDraft, rab_filename: 'rab-baru.pdf' } })
    const user = userEvent.setup()
    renderAt(<SubmitRequestPage />, { user: satker, route: '/pengajuan/draf/d1', path: '/pengajuan/draf/:id' })
    await screen.findByRole('option', { name: /001 – Konten informasi/ })
    expect(screen.queryByRole('button', { name: /Lepas/ })).not.toBeInTheDocument()

    await user.upload(screen.getByLabelText('PDF RAB'), pdf('rab-baru.pdf'))
    expect(screen.queryByText(/rab-draf\.pdf/)).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Simpan draf' }))

    expect(await screen.findByText(/Draf tersimpan/)).toBeInTheDocument()
    const [, form] = vi.mocked(apiClient.put).mock.calls[0] as [string, FormData]
    expect((form.get('rab_file') as File).name).toBe('rab-baru.pdf')
    expect(form.has('tor_file')).toBe(false)
    expect(form.has('remove_tor')).toBe(false)
    expect(form.has('remove_rab')).toBe(false)
    expect(screen.getByText(/Tersimpan di draf: rab-baru\.pdf/)).toBeInTheDocument()
  })

  it('drops the stored PDFs of a draft with Kosongkan', async () => {
    masterDataAvailable()
    withDraft()
    vi.mocked(apiClient.put).mockResolvedValue({ data: { ...savedDraft, tor_filename: null, rab_filename: null } })
    const user = userEvent.setup()
    renderAt(<SubmitRequestPage />, { user: satker, route: '/pengajuan/draf/d1', path: '/pengajuan/draf/:id' })
    await screen.findByRole('option', { name: /001 – Konten informasi/ })

    await user.click(screen.getByRole('button', { name: 'Kosongkan' }))
    expect(screen.queryByText(/Tersimpan di draf/)).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Simpan draf' }))

    expect(await screen.findByText(/Draf tersimpan/)).toBeInTheDocument()
    const [, form] = vi.mocked(apiClient.put).mock.calls[0] as [string, FormData]
    expect(form.get('remove_tor')).toBe('true')
    expect(form.get('remove_rab')).toBe('true')
  })

  it('clears an RO that is no longer available and says so', async () => {
    masterDataAvailable()
    withDraft({ ...savedDraft, master_ro_row_id: 'row-lama' })
    renderAt(<SubmitRequestPage />, { user: satker, route: '/pengajuan/draf/d1', path: '/pengajuan/draf/:id' })

    expect(await screen.findByText('Rincian Output di draf ini sudah tidak tersedia. Pilih ulang RO.')).toBeInTheDocument()
    expect(screen.getByLabelText('Rincian Output (RO)')).toHaveValue('')
  })

  it('deletes the draft after confirmation', async () => {
    masterDataAvailable()
    withDraft()
    vi.mocked(apiClient.delete).mockResolvedValue({ data: null })
    const user = userEvent.setup()
    renderAt(<SubmitRequestPage />, { user: satker, route: '/pengajuan/draf/d1', path: '/pengajuan/draf/:id' })
    await screen.findByLabelText('Judul usulan')

    await user.click(screen.getByRole('button', { name: 'Hapus draf' }))
    await answerConfirm(user, 'Hapus draf')

    expect(await screen.findByTestId('lokasi')).toHaveTextContent('/pengajuan')
    expect(apiClient.delete).toHaveBeenCalledWith('/api/v1/review-request-drafts/d1')
  })
})
