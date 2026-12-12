import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../../api/client'
import type { ReviewRequest } from '../../api/reviewRequests'
import { request } from '../../test-fixtures'
import { answerConfirm, renderAt, testUser } from '../../test-utils'
import YearSelect from '../../components/YearSelect'
import RequestListPage from '../RequestListPage'

vi.mock('../../api/client')

type Params = Record<string, unknown>
const BASE = '/api/v1/review-requests'

/** Backend tiruan: daftar pengajuan dengan X-Total-Count dan dropdown Master RO. */
function backend(rows: ReviewRequest[] = [request(), request({ id: 'r2', title: 'Literasi digital', fiscal_year: 2027 })], totals: Record<string, number> = {}, listTotal?: number, drafts: unknown[] = []) {
  vi.mocked(apiClient.get).mockImplementation(async (url: string, config?: { params?: unknown }) => {
    const params = (config?.params ?? {}) as Params
    if (url === '/api/v1/review-request-drafts') return { data: drafts }
    if (url.endsWith('/fiscal-years')) return { data: [{ fiscal_year: 2027, active_row_count: 3 }, { fiscal_year: 2026, active_row_count: 5 }] }
    if (url.endsWith('/programs')) return { data: [{ code: '059.GH', name: 'Program Komunikasi Publik' }, { code: '059.GK', name: 'Program Ekosistem' }] }
    if (url.endsWith('/activities')) return { data: [{ code: '4511', name: 'Keterbukaan Informasi' }] }
    if (url.endsWith('/kros') || url.endsWith('/ros')) return { data: [] }
    const total = params.limit === 1 ? totals[String(params.status ?? '')] ?? 0 : listTotal ?? rows.length
    return { data: params.limit === 1 ? [] : rows, headers: { 'x-total-count': String(total) } }
  })
}

const listCalls = () => vi.mocked(apiClient.get).mock.calls.filter(([url, config]) => url === BASE && (config as { params?: Params })?.params?.limit !== 1)
const lastListParams = () => (listCalls().at(-1)?.[1] as { params: Params }).params

describe('RequestListPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    backend()
  })

  it('shows each request with its RO code and status label, linked to its detail page', async () => {
    renderAt(<RequestListPage />, { user: testUser('rocan') })

    const row = (await screen.findByText('Diseminasi informasi publik')).closest('tr')!
    expect(within(row).getByText('059.GH.4511.PBM.001')).toBeInTheDocument()
    expect(within(row).getByText('Siap diverifikasi')).toBeInTheDocument()
    expect(within(row).getByRole('link', { name: 'Diseminasi informasi publik' })).toHaveAttribute('href', '/pengajuan/r1')
    expect(within(row).getByRole('link', { name: 'Lihat detail Diseminasi informasi publik' })).toHaveAttribute('href', '/pengajuan/r1')
  })

  it('shows the current number of a category, not its stored code', async () => {
    // Setelah kategori baru ditambah, kategori cadangan K4 tampil sebagai K5.
    const catalog = [
      { code: 'K4', display_code: 'K5', is_fallback: true, name: 'RO Non-Strategis' },
      { code: 'K5', display_code: 'K4', is_fallback: false, name: 'RO Layanan Lain' },
    ].map((row) => ({ ...row, description: '', criteria: [], is_active: true, updated_at: '' }))
    backend([request({ proposal_category: 'K4' })])
    const list = vi.mocked(apiClient.get).getMockImplementation()!
    vi.mocked(apiClient.get).mockImplementation(async (url: string, config?: Parameters<typeof list>[1]) =>
      url.endsWith('/categories') ? { data: catalog } : list(url, config))
    renderAt(<RequestListPage />, { user: testUser('rocan') })

    const row = (await screen.findByText('Diseminasi informasi publik')).closest('tr')!
    expect(await within(row).findByText('K5')).toBeInTheDocument()
    expect(within(row).getByText('RO Non-Strategis')).toBeInTheDocument()
  })

  it('opens the ROCAN queue on all requests and switches by tab', async () => {
    const user = userEvent.setup()
    renderAt(<RequestListPage />, { user: testUser('rocan') })
    await screen.findByText('Literasi digital')
    expect(lastListParams()).toEqual({ fiscal_year: 2027, limit: 50, offset: 0 })
    expect(screen.getByRole('tab', { name: /^Semua/ })).toHaveAttribute('aria-selected', 'true')

    await user.click(screen.getByRole('tab', { name: /^Gagal/ }))

    expect(lastListParams()).toEqual({ status: 'gagal', fiscal_year: 2027, limit: 50, offset: 0 })
  })

  it('restores the tab, filters and page from the URL when coming back to the list', async () => {
    renderAt(<RequestListPage />, { user: testUser('rocan'), route: '/?status=semua&program=059.GH&kategori=K2&mulai=50', year: 2026 })
    await screen.findByText('Literasi digital')

    expect(lastListParams()).toEqual({ fiscal_year: 2026, program_code: '059.GH', proposal_category: 'K2', limit: 50, offset: 50 })
    expect(screen.getByRole('tab', { name: /^Semua/ })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByText('Filter pencarian pengajuan').closest('details')).toHaveAttribute('open')
  })

  it('ignores an unknown status in the URL and falls back to all requests', async () => {
    renderAt(<RequestListPage />, { user: testUser('rocan'), route: '/?status=entah' })
    await screen.findByText('Literasi digital')
    expect(lastListParams()).toEqual({ fiscal_year: 2027, limit: 50, offset: 0 })
  })

  it('shows the unit and both documents to ROCAN, and opens a document', async () => {
    const open = vi.spyOn(window, 'open').mockReturnValue(null)
    const user = userEvent.setup()
    renderAt(<RequestListPage />, { user: testUser('rocan') })
    const row = (await screen.findByText('Literasi digital')).closest('tr')!

    expect(screen.getByRole('columnheader', { name: 'Satuan Kerja' })).toBeInTheDocument()
    await user.click(within(row).getAllByRole('button')[0])

    expect(open).toHaveBeenCalledWith('', '_blank')
    open.mockRestore()
  })

  it('does not show the unit column to Satuan Kerja', async () => {
    renderAt(<RequestListPage />, { user: testUser('satker') })
    await screen.findByText('Literasi digital')
    expect(screen.queryByRole('columnheader', { name: 'Satuan Kerja' })).not.toBeInTheDocument()
  })

  it('shows how many requests wait in each ROCAN tab from the total count', async () => {
    backend(undefined, { siap_diverifikasi: 2, gagal: 1, '': 9 })
    renderAt(<RequestListPage />, { user: testUser('rocan') })

    expect(await screen.findByRole('tab', { name: 'Siap diverifikasi, 2 pengajuan' })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Gagal, 1 pengajuan' })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Semua, 9 pengajuan' })).toBeInTheDocument()
  })

  it('lists every fiscal year when "Semua tahun" is chosen, and Satker only sees years that can be submitted', async () => {
    const user = userEvent.setup()
    renderAt(<><YearSelect /><RequestListPage /></>, { user: testUser('satker') })
    await screen.findByText('Literasi digital')
    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/master-data/fiscal-years', undefined)  // tanpa tahun tersembunyi

    await user.selectOptions(screen.getByLabelText('Tahun anggaran'), 'semua')

    expect(lastListParams()).toEqual({ limit: 50, offset: 0 })
    await user.click(screen.getByText('Filter pencarian pengajuan'))
    expect(screen.getByLabelText('Program')).toBeDisabled()  // hierarki butuh satu tahun
  })

  it('counts the tabs for the fiscal year in the top bar and the applied filters', async () => {
    const user = userEvent.setup()
    backend()
    const list = vi.mocked(apiClient.get).getMockImplementation()!
    // Jumlah per tahun: 2027 berisi 9 pengajuan, 2026 berisi 4; dengan kategori K2 tinggal 1.
    vi.mocked(apiClient.get).mockImplementation(async (url: string, config?: Parameters<typeof list>[1]) => {
      const params = (config?.params ?? {}) as Params
      if (url !== BASE || params.limit !== 1 || params.status) return list(url, config)
      const total = params.proposal_category === 'K2' ? 1 : params.fiscal_year === 2026 ? 4 : 9
      return { data: [], headers: { 'x-total-count': String(total) } }
    })
    renderAt(<><YearSelect /><RequestListPage /></>, { user: testUser('rocan') })
    expect(await screen.findByRole('tab', { name: 'Semua, 9 pengajuan' })).toBeInTheDocument()

    await user.selectOptions(screen.getByLabelText('Tahun anggaran'), '2026')
    expect(await screen.findByRole('tab', { name: 'Semua, 4 pengajuan' })).toBeInTheDocument()

    await user.click(screen.getByText('Filter pencarian pengajuan'))
    await user.selectOptions(screen.getByLabelText('Kategori'), 'K2')
    await user.click(screen.getByRole('button', { name: 'Terapkan' }))
    expect(await screen.findByRole('tab', { name: 'Semua, 1 pengajuan' })).toBeInTheDocument()
  })

  it('lists the fiscal year chosen in the top bar and starts again on the first page when it changes', async () => {
    const user = userEvent.setup()
    backend(Array.from({ length: 50 }, (_, index) => request({ id: `r${index}`, title: `Usulan ${index}` })), {}, 120)
    renderAt(<><YearSelect /><RequestListPage /></>, { user: testUser('satker') })
    await screen.findByText('Usulan 0')
    expect(lastListParams()).toEqual({ fiscal_year: 2027, limit: 50, offset: 0 })
    await user.click(screen.getByRole('button', { name: 'Berikutnya' }))
    expect(lastListParams()).toEqual({ fiscal_year: 2027, limit: 50, offset: 50 })

    await user.selectOptions(screen.getByLabelText('Tahun anggaran'), '2026')

    expect(lastListParams()).toEqual({ fiscal_year: 2026, limit: 50, offset: 0 })
  }, 20_000)  // 50 baris dua kali: lambat di mesin yang sibuk

  it('filters by program, category and submission date on the server, and clears the filters', async () => {
    const user = userEvent.setup()
    renderAt(<RequestListPage />, { user: testUser('satker') })
    await screen.findByText('Literasi digital')
    await user.click(screen.getByText('Filter pencarian pengajuan'))
    await screen.findByRole('option', { name: '059.GK – Program Ekosistem' })
    await user.selectOptions(screen.getByLabelText('Program'), '059.GK')
    await user.selectOptions(screen.getByLabelText('Kategori'), 'K2')
    await user.type(screen.getByLabelText('Diajukan sejak'), '2026-10-01')
    expect(lastListParams()).toEqual({ fiscal_year: 2027, limit: 50, offset: 0 })  // belum diterapkan
    await user.click(screen.getByRole('button', { name: 'Terapkan' }))

    expect(lastListParams()).toEqual({
      fiscal_year: 2027, program_code: '059.GK', proposal_category: 'K2', submitted_from: '2026-10-01', limit: 50, offset: 0,
    })

    await user.click(screen.getByRole('button', { name: 'Hapus filter' }))
    expect(lastListParams()).toEqual({ fiscal_year: 2027, limit: 50, offset: 0 })
  })

  it('searches the title or name, keeps it in the URL, and counts the tabs with it', async () => {
    const user = userEvent.setup()
    backend()
    renderAt(<RequestListPage />, { user: testUser('rocan') })
    await screen.findByText('Literasi digital')
    await user.click(screen.getByText('Filter pencarian pengajuan'))

    await user.type(screen.getByLabelText('Cari judul atau nama'), 'humas{Enter}')

    expect(lastListParams()).toEqual({ fiscal_year: 2027, q: 'humas', limit: 50, offset: 0 })
    const counts = vi.mocked(apiClient.get).mock.calls.filter(([url, config]) => url === BASE && (config as { params?: Params })?.params?.limit === 1)
    expect((counts.at(-1)![1] as { params: Params }).params).toMatchObject({ q: 'humas' })
  })

  it('restores the search from the URL', async () => {
    renderAt(<RequestListPage />, { user: testUser('rocan'), route: '/pengajuan?cari=humas' })
    await screen.findByText('Literasi digital')

    expect(lastListParams()).toEqual({ fiscal_year: 2027, q: 'humas', limit: 50, offset: 0 })
    expect(screen.getByLabelText('Cari judul atau nama')).toHaveValue('humas')
  })

  it('clears a filter that was chosen but not applied yet', async () => {
    const user = userEvent.setup()
    renderAt(<RequestListPage />, { user: testUser('satker') })
    await screen.findByText('Literasi digital')
    await user.click(screen.getByText('Filter pencarian pengajuan'))
    await user.selectOptions(screen.getByLabelText('Kategori'), 'K2')

    await user.click(screen.getByRole('button', { name: 'Hapus filter' }))

    expect(screen.getByLabelText('Kategori')).toHaveValue('')
    expect(screen.getByRole('button', { name: 'Terapkan' })).toBeDisabled()
  })

  it('clears the lower hierarchy filters when a parent changes', async () => {
    const user = userEvent.setup()
    renderAt(<RequestListPage />, { user: testUser('satker') })
    await screen.findByText('Literasi digital')
    await user.click(screen.getByText('Filter pencarian pengajuan'))
    await screen.findByRole('option', { name: '059.GH – Program Komunikasi Publik' })
    await user.selectOptions(screen.getByLabelText('Program'), '059.GH')
    await screen.findByRole('option', { name: '4511 – Keterbukaan Informasi' })
    await user.selectOptions(screen.getByLabelText('Kegiatan'), '4511')

    await user.selectOptions(screen.getByLabelText('Program'), '059.GK')
    await user.click(screen.getByRole('button', { name: 'Terapkan' }))

    expect(screen.getByLabelText('Kegiatan')).toHaveValue('')
    expect(lastListParams()).toEqual({ fiscal_year: 2027, program_code: '059.GK', limit: 50, offset: 0 })
  })

  it('offers the submit link to Satker only', async () => {
    const { unmount } = renderAt(<RequestListPage />, { user: testUser('satker') })
    expect(await screen.findByRole('link', { name: 'Ajukan reviu' })).toHaveAttribute('href', '/pengajuan/baru')
    unmount()

    renderAt(<RequestListPage />, { user: testUser('rocan') })
    await screen.findByText('Literasi digital')
    expect(screen.queryByRole('link', { name: 'Ajukan reviu' })).not.toBeInTheDocument()
  })

  it('tells a Satker with no requests what to do next', async () => {
    backend([])
    renderAt(<RequestListPage />, { user: testUser('satker') })
    expect(await screen.findByText('Belum ada pengajuan. Ajukan reviu TOR dan RAB pertama Anda.')).toBeInTheDocument()
  })

  it('survives a request without a hierarchy snapshot', async () => {
    backend([request({ hierarchy_snapshot: null })])
    renderAt(<RequestListPage />, { user: testUser('satker') })
    expect(await screen.findByText('Diseminasi informasi publik')).toBeInTheDocument()
  })

  it('shows the category number and name a request was sent with, not the current ones', async () => {
    backend([request({ proposal_category: 'K2', category_snapshot: { K2: { display_code: 'K2', name: 'RO Prioritas Lama' } } })])
    const list = vi.mocked(apiClient.get).getMockImplementation()!
    vi.mocked(apiClient.get).mockImplementation(async (url: string, config?: Parameters<typeof list>[1]) =>
      url === '/api/v1/categories'
        ? { data: [{ code: 'K2', display_code: 'K1', is_fallback: false, name: 'RO Prioritas Baru', description: '', criteria: [], is_active: true, updated_at: '' }] }
        : list(url, config))
    renderAt(<RequestListPage />, { user: testUser('rocan') })

    const row = (await screen.findByText('Diseminasi informasi publik')).closest('tr')!
    expect(within(row).getByText('K2')).toBeInTheDocument()
    expect(within(row).getByText('RO Prioritas Lama')).toBeInTheDocument()
  })

  describe('drafts', () => {
    const draft = (extra: object) => ({
      id: 'd1', parent_request_id: null, parent_version_number: null, parent_title: null, master_ro_row_id: null, fiscal_year: null,
      hierarchy: null, title: null, description: null, proposal_category: null,
      tor_filename: null, tor_size_bytes: null, rab_filename: null, rab_size_bytes: null,
      created_at: '2026-11-27T01:00:00Z', updated_at: '2026-11-27T01:00:00Z', ...extra,
    })

    it('lists new and revision drafts for the Satker with where to continue them', async () => {
      backend(undefined, {}, undefined, [
        draft({ title: 'Draf baru', hierarchy: { program_code: '059.GH', activity_code: '4511', kro_code: 'PBM', ro_code: '001', ro_name: 'Konten' } }),
        draft({ id: 'd2', parent_request_id: 'r1', parent_version_number: 1, parent_title: 'Diseminasi informasi publik' }),
      ])
      renderAt(<RequestListPage />, { user: testUser('satker') })

      const section = await screen.findByRole('region', { name: 'Draf (2)' })
      const fresh = within(section).getByText('Draf baru').closest('tr')!
      expect(within(fresh).getByText('Pengajuan baru')).toBeInTheDocument()
      expect(within(fresh).getByText('059.GH.4511.PBM.001')).toBeInTheDocument()
      expect(within(fresh).getByRole('link', { name: 'Lanjutkan draf Draf baru' })).toHaveAttribute('href', '/pengajuan/draf/d1')
      const revision = within(section).getByText('Revisi versi 1').closest('tr')!
      expect(within(revision).getByText('Diseminasi informasi publik')).toBeInTheDocument()
      expect(within(revision).getByRole('link', { name: /Lanjutkan/ })).toHaveAttribute('href', '/pengajuan/r1#kirim-revisi')
    })

    it('deletes a draft after confirmation', async () => {
      backend(undefined, {}, undefined, [draft({ title: 'Draf baru' })])
      vi.mocked(apiClient.delete).mockResolvedValue({ data: null })
      const user = userEvent.setup()
      renderAt(<RequestListPage />, { user: testUser('satker') })

      await user.click(await screen.findByRole('button', { name: 'Hapus draf Draf baru' }))
      await answerConfirm(user, 'Hapus draf')

      await vi.waitFor(() => expect(apiClient.delete).toHaveBeenCalledWith('/api/v1/review-request-drafts/d1'))
    })

    it('shows no draft section when there are none', async () => {
      renderAt(<RequestListPage />, { user: testUser('satker') })
      await screen.findByText('Diseminasi informasi publik')
      expect(screen.queryByRole('region', { name: /Draf/ })).not.toBeInTheDocument()
      expect(apiClient.get).toHaveBeenCalledWith('/api/v1/review-request-drafts', { params: undefined })
    })

    it('is not asked for by ROCAN', async () => {
      renderAt(<RequestListPage />, { user: testUser('rocan') })
      await screen.findByText('Diseminasi informasi publik')
      expect(apiClient.get).not.toHaveBeenCalledWith('/api/v1/review-request-drafts', expect.anything())
    })
  })
})
