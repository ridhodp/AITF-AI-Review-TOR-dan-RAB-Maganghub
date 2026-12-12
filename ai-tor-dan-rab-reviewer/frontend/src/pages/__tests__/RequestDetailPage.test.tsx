import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../../api/client'
import type { ReviewRequest } from '../../api/reviewRequests'
import type { AuthUser } from '../../hooks/useAuth'
import { request, reviewResult } from '../../test-fixtures'
import { answerConfirm, renderAt, testUser } from '../../test-utils'
import RequestDetailPage from '../RequestDetailPage'

vi.mock('../../api/client')

const MISSING = { response: { status: 404, data: { detail: 'Not Found' } } }
const NOT_FOUND = { response: { status: 404, data: { detail: 'Hasil review belum tersedia' } } }

type Setup = { current?: Partial<ReviewRequest>; live?: () => Partial<ReviewRequest>; versions?: ReviewRequest[]; result?: unknown; user?: AuthUser; state?: unknown; progress?: unknown; categories?: unknown[]; drafts?: unknown[]; hash?: string }

function open({ current = {}, live, versions, result = NOT_FOUND, user = testUser('satker'), state, progress = MISSING, categories, drafts = [], hash = '' }: Setup = {}) {
  const item = request({ status: 'selesai_revisi', ...current })
  vi.mocked(apiClient.get).mockImplementation(async (url: string) => {
    if (url === '/api/v1/categories' && categories) return { data: categories }
    if (url === '/api/v1/review-request-drafts') return { data: drafts }
    if (url.endsWith('/versions')) return { data: versions ?? [{ ...item, ...live?.() }] }
    if (url.endsWith('/progress')) {
      if (progress === MISSING) throw MISSING
      return { data: typeof progress === 'function' ? progress() : progress }
    }
    if (url.endsWith('/result')) {
      if (result === NOT_FOUND) throw NOT_FOUND
      return { data: result }
    }
    if (url.includes('/documents/')) return { data: new Blob(['%PDF-']) }
    return { data: { ...item, ...live?.() } }
  })
  return renderAt(<RequestDetailPage />, { user, route: { pathname: `/pengajuan/${item.id}`, hash, state }, path: '/pengajuan/:id' })
}

/** Satker membuka formulir revisi (panel) lewat tombol Revisi baru. */
async function revise(user = userEvent.setup()) {
  await user.click(await screen.findByRole('button', { name: 'Revisi baru' }))
  return within(screen.getByRole('dialog', { name: 'Kirim revisi' }))
}

function pdf(name: string) {
  return new File(['%PDF-1.7'], name, { type: 'application/pdf' })
}

describe('RequestDetailPage', () => {
  beforeEach(() => vi.clearAllMocks())

  it('shows the request, its hierarchy and both files', async () => {
    open()
    expect(await screen.findByRole('heading', { name: 'Diseminasi informasi publik' })).toBeInTheDocument()
    expect(screen.getByText('059.GH.4511.PBM.001')).toBeInTheDocument()
    expect(screen.getAllByText('Perlu revisi').length).toBeGreaterThan(0)
    expect(screen.getAllByText(/tor\.pdf/).length).toBeGreaterThan(0)
    expect(screen.getAllByText(/rab\.pdf/).length).toBeGreaterThan(0)
  })

  it('fetches a document with the session token when it is opened', async () => {
    URL.createObjectURL = vi.fn(() => 'blob:x')
    const tab = { location: { href: '' }, close: vi.fn() }
    vi.spyOn(window, 'open').mockReturnValue(tab as unknown as Window)
    open()

    await userEvent.setup().click(await screen.findByRole('button', { name: 'Buka TOR' }))

    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/review-requests/r1/documents/tor', { responseType: 'blob', timeout: 0 })
    await vi.waitFor(() => expect(tab.location.href).toBe('blob:x'))
  })

  it('lists every stage with its documents and links to the others', async () => {
    const v1 = request({ id: 'r0', status: 'selesai_revisi', resubmission_count: 1 })
    const v2 = request({ id: 'r1', version_number: 2, parent_request_id: 'r0', status: 'menunggu_review' })
    open({ current: v2, versions: [v1, v2] })

    // Satu tombol per tahap: tahap yang sudah punya hasil hanya menampilkan Hasil reviu.
    const first = (await screen.findByText('Pengajuan awal')).closest('tr')!
    expect(within(first).getByRole('link', { name: 'Hasil reviu Pengajuan awal' })).toHaveAttribute('href', '/pengajuan/r0/hasil')
    expect(within(first).queryByRole('link', { name: 'Buka Pengajuan awal' })).not.toBeInTheDocument()
    const current = screen.getByText('Perbaikan 1').closest('tr')!
    expect(within(current).getByText('Versi 2 (ini)')).toBeInTheDocument()
    expect(within(current).getByText('Menunggu reviu')).toBeInTheDocument()
    expect(within(current).getAllByRole('button')).toHaveLength(2)
  })

  it('links to an earlier stage that has no result yet', async () => {
    const v1 = request({ id: 'r0', status: 'dalam_proses' })
    const v2 = request({ id: 'r1', version_number: 2, parent_request_id: 'r0', status: 'menunggu_review' })
    open({ current: v2, versions: [v1, v2] })

    expect(await screen.findByRole('link', { name: 'Buka Pengajuan awal' })).toHaveAttribute('href', '/pengajuan/r0')
    expect(screen.queryByRole('button', { name: /^Hasil reviu/ })).not.toBeInTheDocument()
  })

  it('numbers the versions of the resubmission chain', async () => {
    const v1 = request({ id: 'r0', status: 'selesai_revisi', resubmission_count: 1 })
    const v2 = request({ id: 'r1', version_number: 2, parent_request_id: 'r0', status: 'menunggu_review' })
    open({ current: v2, versions: [v1, v2] })

    const current = (await screen.findByText('Perbaikan 1')).closest('tr')!
    expect(within(current).getByText('Versi 2 (ini)')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Pengajuan' }).parentElement).toHaveTextContent(/^Pengajuan \/ Versi 2$/)
  })

  it('links ROCAN to the review result of each decided stage', async () => {
    const v1 = request({ id: 'r0', status: 'selesai_revisi', resubmission_count: 1 })
    const v2 = request({ id: 'r1', version_number: 2, parent_request_id: 'r0', status: 'menunggu_review' })
    open({ current: v2, versions: [v1, v2], user: testUser('rocan') })

    expect(await screen.findByRole('link', { name: 'Hasil reviu Pengajuan awal' })).toHaveAttribute('href', '/pengajuan/r0/verifikasi')
    expect(screen.queryByRole('link', { name: 'Hasil reviu Perbaikan 1' })).not.toBeInTheDocument()
  })

  it('has no separate result card, and no result button while the review is still running', async () => {
    open({ current: { status: 'dalam_proses' } })
    await screen.findByText('Versi 1 (ini)')
    expect(screen.queryByRole('heading', { name: 'Hasil reviu' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Hasil reviu/ })).not.toBeInTheDocument()
  })

  it('links Satker from the status notice to the result page of this version', async () => {
    const first = open({ current: { id: 'r1', status: 'siap_diverifikasi' } })
    expect(await screen.findByRole('link', { name: 'Lihat hasil reviu' })).toHaveAttribute('href', '/pengajuan/r1/hasil')
    first.unmount()

    open({ current: { id: 'r1', status: 'selesai_disetujui' } })
    expect(await screen.findByRole('link', { name: 'Lihat hasil reviu' })).toHaveAttribute('href', '/pengajuan/r1/hasil')
  })

  it('labels a request that ROCAN verified without AI, and only that one', async () => {
    const first = open({ current: { status: 'siap_diverifikasi', verified_without_ai: true }, user: testUser('rocan') })
    const label = await screen.findAllByText('Tanpa AI')
    expect(label[0]).toHaveAttribute('title', 'Review AI gagal; seluruh item dinilai ROCAN tanpa AI')
    first.unmount()

    open({ current: { status: 'siap_diverifikasi' }, user: testUser('rocan') })
    await screen.findByRole('link', { name: 'Hasil reviu Pengajuan awal' })
    expect(screen.queryByText('Tanpa AI')).not.toBeInTheDocument()
  })

  it('offers the verification editor to ROCAN when the request is ready', async () => {
    open({ current: { status: 'siap_diverifikasi' }, user: testUser('rocan') })
    const link = await screen.findByRole('link', { name: 'Hasil reviu Pengajuan awal' })
    expect(link).toHaveAttribute('href', '/pengajuan/r1/verifikasi')
    expect(link).toHaveTextContent('Verifikasi')
  })

  it('stamps the decision on a finalised request', async () => {
    open({ current: { status: 'selesai_disetujui' } })
    const stamp = await screen.findByRole('img', { name: 'Keputusan: Disetujui' })
    expect(stamp).toHaveClass('cap')
    expect(stamp).not.toHaveClass('cap-jatuh')
  })

  it('lets the stamp land when arriving straight from finalising', async () => {
    open({ current: { status: 'selesai_revisi' }, state: { stamped: true } })
    expect(await screen.findByRole('img', { name: 'Keputusan: Perlu revisi' })).toHaveClass('cap-jatuh')
  })

  it('shows no stamp before a decision', async () => {
    open({ current: { status: 'siap_diverifikasi' } })
    await screen.findByRole('heading', { name: 'Diseminasi informasi publik' })
    expect(screen.queryByRole('img', { name: /Keputusan/ })).not.toBeInTheDocument()
  })

  describe('next step for Satker', () => {
    it('offers the owner a new revision, in a pop-up', async () => {
      open({ current: { satker_id: 'id-satker' } })
      const hint = (await screen.findByText(/Perlu revisi\. Periksa hasil reviu/)).closest('[role="status"]') as HTMLElement
      expect(hint).not.toHaveTextContent(/sisa|kesempatan/)
      expect(screen.queryByLabelText('PDF TOR revisi')).not.toBeInTheDocument()

      await userEvent.setup().click(within(hint).getByRole('button', { name: 'Revisi baru' }))

      const panel = screen.getByRole('dialog', { name: 'Kirim revisi' })
      expect(within(panel).getByLabelText('PDF TOR revisi')).toBeInTheDocument()
    })

    it('opens the revision pop-up straight away from a draft link', async () => {
      open({ hash: '#kirim-revisi' })
      expect(await screen.findByRole('dialog', { name: 'Kirim revisi' })).toBeInTheDocument()
    })

    it('sends an older version to the latest one', async () => {
      open({ current: { id: 'r0' }, versions: [request({ id: 'r0', status: 'selesai_revisi' }), request({ id: 'r1', version_number: 2 })] })
      const hint = await screen.findByText(/Versi ini sudah direvisi/)
      expect(within(hint).getByRole('link', { name: 'Lihat versi terbaru' })).toHaveAttribute('href', '/pengajuan/r1')
    })

    it.each([
      ['dalam_proses', 'Reviu otomatis sedang berjalan'],
      ['siap_diverifikasi', 'belum diverifikasi ROCAN dan dapat berubah'],
      ['gagal', 'Anda tidak perlu mengirim ulang'],
    ] as const)('explains the %s status', async (status, text) => {
      open({ current: { status } })
      expect(await screen.findByText(new RegExp(text))).toBeInTheDocument()
    })

    it('is not shown to ROCAN', async () => {
      open({ user: testUser('rocan'), current: { status: 'dalam_proses' } })
      await screen.findByText('Versi 1 (ini)')
      expect(screen.queryByText(/Reviu otomatis sedang berjalan/)).not.toBeInTheDocument()
    })
  })

  it('shows the claimed category as it was numbered and named when the request was sent', async () => {
    const rows = [{ code: 'K2', display_code: 'K1', is_fallback: false, name: 'Nama baru', description: '', criteria: [], is_active: true, updated_at: '' }]
    open({ current: { proposal_category: 'K2', category_snapshot: { K2: { display_code: 'K2', name: 'Nama saat diajukan' } } }, categories: rows })

    const claimed = (await screen.findByText('Kategori usulan', { selector: 'dt' })).nextElementSibling!
    expect(claimed).toHaveTextContent(/^K2 – Nama saat diajukan/)
  })

  describe('resubmission', () => {
    it('is offered to the owner on the latest version that needs revision', async () => {
      const v1 = request({ id: 'r0', status: 'selesai_revisi', resubmission_count: 1 })
      const v2 = request({ id: 'r1', version_number: 2, parent_request_id: 'r0', status: 'selesai_revisi' })
      open({ current: v2, versions: [v1, v2] })

      await revise()
      expect(screen.queryByText(/Sisa kesempatan/)).not.toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'Kirim revisi' })).toBeInTheDocument()
    })

    it('keeps the old category of the request even when it is now inactive, but offers no other inactive one', async () => {
      const rows = [['K1', true], ['K2', false], ['K3', false], ['K4', true]].map(([code, active]) => (
        { code, name: `Nama ${code}`, description: '', criteria: [], is_active: active, updated_at: '' }))
      open({ categories: rows })  // klaim lama K2
      await revise()

      const select = await screen.findByLabelText('Kategori usulan')
      expect(await within(select).findByRole('option', { name: 'K2 – Nama K2 (nonaktif)' })).toBeInTheDocument()
      expect(select).toHaveValue('K2')
      expect(within(select).queryByRole('option', { name: /K3/ })).not.toBeInTheDocument()
    })

    it('stays open however many revisions were already used (no limit)', async () => {
      open({ current: { resubmission_count: 12 } })
      expect(await screen.findByText(/Perlu revisi\. Periksa hasil reviu/)).toBeInTheDocument()
      expect(screen.queryByText(/batas \d+ kali revisi/)).not.toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'Revisi baru' })).toBeInTheDocument()
    })

    it.each([
      ['another status', { current: { status: 'siap_diverifikasi' as const } }],
      ['ROCAN', { user: testUser('rocan') }],
      ['an older version', { current: { id: 'r0' }, versions: [request({ id: 'r0', status: 'selesai_revisi' }), request({ id: 'r1', version_number: 2 })] }],
    ])('is not offered for %s', async (_name, setup) => {
      open(setup)
      await screen.findByRole('heading', { name: 'Diseminasi informasi publik' })
      await screen.findByText('Versi 1 (ini)')
      expect(screen.queryByRole('button', { name: 'Revisi baru' })).not.toBeInTheDocument()
    })

    it('sends the revised files once and opens the new version', async () => {
      vi.mocked(apiClient.post).mockResolvedValue({ data: request({ id: 'r2', version_number: 2 }) })
      const user = userEvent.setup()
      open()
      await revise(user)
      await user.upload(await screen.findByLabelText('PDF TOR revisi'), pdf('tor2.pdf'))
      await user.upload(screen.getByLabelText('PDF RAB revisi'), pdf('rab2.pdf'))

      await user.dblClick(screen.getByRole('button', { name: 'Kirim revisi' }))

      // Halaman yang sama memuat versi baru: route /pengajuan/:id juga cocok untuk r2.
      await vi.waitFor(() => expect(apiClient.get).toHaveBeenCalledWith('/api/v1/review-requests/r2'))
      expect(apiClient.post).toHaveBeenCalledTimes(1)
      const [url, form] = vi.mocked(apiClient.post).mock.calls[0] as [string, FormData]
      expect(url).toBe('/api/v1/review-requests/r1/resubmit')
      expect((form.get('tor_file') as File).name).toBe('tor2.pdf')
      expect(form.get('title')).toBe('Diseminasi informasi publik')
    })

    const revisionDraft = {
      id: 'd9', parent_request_id: 'r1', parent_version_number: 1, parent_title: 'Diseminasi informasi publik',
      master_ro_row_id: null, fiscal_year: null, hierarchy: null,
      title: 'Judul di draf', description: null, proposal_category: null,
      tor_filename: 'tor-draf.pdf', tor_size_bytes: 1024, rab_filename: 'rab-draf.pdf', rab_size_bytes: 1024,
      created_at: '2026-11-27T01:00:00Z', updated_at: '2026-11-27T01:00:00Z',
    }

    it('saves the revision as a draft of this version', async () => {
      vi.mocked(apiClient.post).mockResolvedValue({ data: { ...revisionDraft, rab_filename: null } })
      const user = userEvent.setup()
      open()
      await revise(user)
      await user.upload(await screen.findByLabelText('PDF TOR revisi'), pdf('tor2.pdf'))

      await user.click(screen.getByRole('button', { name: 'Simpan draf' }))

      expect(await screen.findByText(/Draf revisi tersimpan/)).toBeInTheDocument()
      const [url, form] = vi.mocked(apiClient.post).mock.calls[0] as [string, FormData]
      expect(url).toBe('/api/v1/review-request-drafts')
      expect(form.get('parent_request_id')).toBe('r1')
      expect(form.get('title')).toBe('Diseminasi informasi publik')
      expect((form.get('tor_file') as File).name).toBe('tor2.pdf')
      // PDF yang baru diunggah kini tampil sebagai berkas draf (nama dari jawaban backend).
      expect(screen.getByText(/Tersimpan di draf: tor-draf\.pdf/)).toBeInTheDocument()
    })

    it('continues a saved revision draft and sends it through the draft', async () => {
      vi.mocked(apiClient.put).mockResolvedValue({ data: revisionDraft })
      vi.mocked(apiClient.post).mockResolvedValue({ data: request({ id: 'r2', version_number: 2 }) })
      const user = userEvent.setup()
      open({ drafts: [revisionDraft] })
      await revise(user)

      expect(await screen.findByLabelText('Judul usulan')).toHaveValue('Judul di draf')
      expect(screen.getByLabelText('Deskripsi')).toHaveValue('Uraian')
      expect(screen.getByText(/Tersimpan di draf: tor-draf\.pdf/)).toBeInTheDocument()

      await user.dblClick(screen.getByRole('button', { name: 'Kirim revisi' }))

      await vi.waitFor(() => expect(apiClient.post).toHaveBeenCalledWith('/api/v1/review-request-drafts/d9/submit'))
      expect(apiClient.put).toHaveBeenCalledTimes(1)
      const [url, form] = vi.mocked(apiClient.put).mock.calls[0] as [string, FormData]
      expect(url).toBe('/api/v1/review-request-drafts/d9')
      expect(form.has('tor_file')).toBe(false)
      expect(form.has('parent_request_id')).toBe(false)
      expect(apiClient.post).toHaveBeenCalledTimes(1)
    })

    it('deletes the revision draft after confirmation', async () => {
      vi.mocked(apiClient.delete).mockResolvedValue({ data: null })
      const user = userEvent.setup()
      open({ drafts: [revisionDraft] })
      await revise(user)

      await user.click(await screen.findByRole('button', { name: 'Hapus draf' }))
      await answerConfirm(user, 'Hapus draf')

      await vi.waitFor(() => expect(apiClient.delete).toHaveBeenCalledWith('/api/v1/review-request-drafts/d9'))
    })

    it('does not send again after a revision went through, even if the reply was instant', async () => {
      // Balasan dengan id yang sama: halaman tidak berpindah, jadi formulir yang sama menerima klik kedua.
      vi.mocked(apiClient.post).mockResolvedValue({ data: request({ id: 'r1' }) })
      const user = userEvent.setup()
      open()
      await revise(user)
      await user.upload(await screen.findByLabelText('PDF TOR revisi'), pdf('tor2.pdf'))
      await user.upload(screen.getByLabelText('PDF RAB revisi'), pdf('rab2.pdf'))
      const button = screen.getByRole('button', { name: 'Kirim revisi' })
      await user.click(button)
      await vi.waitFor(() => expect(apiClient.post).toHaveBeenCalledTimes(1))
      await new Promise((resolve) => setTimeout(resolve, 50))

      expect(button).toBeDisabled()
      await user.click(button)

      expect(apiClient.post).toHaveBeenCalledTimes(1)
    })
  })

  describe('pipeline progress', () => {
    const stages = (statuses: string[], message: string | null = null) => ['extraction', 'format_check', 'sectioning', 'reference_table_check', 'retrieval', 'substance_assessment', 'categorization', 'aggregation']
      .map((stage, index) => ({ stage, status: statuses[index] ?? 'menunggu', started_at: null, finished_at: null, message: statuses[index] === 'gagal' ? message : null }))
    const progress = (request_status: string, statuses: string[], message?: string) => ({ review_request_id: 'r1', run_id: 'run1', request_status, extraction_path: 'team1', stages: stages(statuses, message), started_at: null, updated_at: '2026-11-10T03:00:00Z' })

    it('shows each stage with its status', async () => {
      open({ current: { status: 'dalam_proses' }, progress: progress('dalam_proses', ['selesai', 'berjalan']) })
      const ekstraksi = (await screen.findByText('Ekstraksi TOR dan RAB')).closest('li')!
      expect(within(ekstraksi).getByText('Selesai')).toBeInTheDocument()
      expect(within(screen.getByText('Pemeriksaan format').closest('li')!).getByText('Berjalan')).toBeInTheDocument()
      expect(within(screen.getByText('Penggabungan hasil').closest('li')!).getByText('Menunggu')).toBeInTheDocument()
      expect(within(screen.getByText('Pengecekan kategori').closest('li')!).getByText('Menunggu')).toBeInTheDocument()
      expect(screen.queryByText('Screening 2')).not.toBeInTheDocument()
    })

    it('shows why a stage failed and lets ROCAN retry once', async () => {
      vi.mocked(apiClient.post).mockReturnValue(new Promise(() => {}))
      const user = userEvent.setup()
      open({ current: { status: 'gagal' }, user: testUser('rocan'), progress: progress('gagal', ['selesai', 'selesai', 'selesai', 'selesai', 'selesai', 'gagal'], 'Model penilai tidak merespons.') })

      expect(await screen.findByText('Model penilai tidak merespons.')).toBeInTheDocument()
      await user.dblClick(screen.getByRole('button', { name: 'Coba ulang reviu' }))

      expect(apiClient.post).toHaveBeenCalledTimes(1)
      expect(apiClient.post).toHaveBeenCalledWith('/api/v1/review-requests/r1/retry-review')
    })

    it('does not send a second retry when the first one went through instantly', async () => {
      vi.mocked(apiClient.post).mockResolvedValue({ data: { review_request_id: 'r1', run_id: 'run2', status: 'dalam_proses', started_at: '2026-11-10T03:00:00Z' } })
      const user = userEvent.setup()
      open({ current: { status: 'gagal' }, user: testUser('rocan'), progress: progress('gagal', ['gagal'], 'x') })
      const button = await screen.findByRole('button', { name: 'Coba ulang reviu' })
      await user.click(button)
      await vi.waitFor(() => expect(apiClient.post).toHaveBeenCalledTimes(1))
      await new Promise((resolve) => setTimeout(resolve, 50))

      expect(button).toBeDisabled()
    })

    it('does not call a failed or skipped stage finished', async () => {
      const done = '2026-11-21T03:18:00Z'
      const data = progress('gagal', ['gagal', 'dilewati'], 'x')
      data.stages = data.stages.map((stage, index) => (index < 2 ? { ...stage, finished_at: done } : stage)) as typeof data.stages
      open({ current: { status: 'gagal' }, progress: data })

      const ekstraksi = (await screen.findByText('Ekstraksi TOR dan RAB')).closest('li')!
      expect(within(ekstraksi).getByText(/^Gagal \d/)).toBeInTheDocument()
      expect(within(ekstraksi).queryByText(/^Selesai/)).not.toBeInTheDocument()
      const format = screen.getByText('Pemeriksaan format').closest('li')!
      expect(within(format).queryByText(/^Selesai/)).not.toBeInTheDocument()
      expect(within(format).getByText('Dilewati')).toBeInTheDocument()
    })

    it('does not offer a retry or a verification without AI to Satker', async () => {
      open({ current: { status: 'gagal' }, progress: progress('gagal', ['gagal'], 'x') })
      await screen.findByText('Ekstraksi TOR dan RAB')
      expect(screen.queryByRole('button', { name: 'Coba ulang reviu' })).not.toBeInTheDocument()
      expect(screen.queryByRole('button', { name: 'Verifikasi tanpa AI' })).not.toBeInTheDocument()
    })

    it('lets ROCAN verify without AI after confirming, then opens the verification page', async () => {
      vi.mocked(apiClient.post).mockResolvedValue({ data: reviewResult() })
      const user = userEvent.setup()
      open({ current: { status: 'gagal' }, user: testUser('rocan'), progress: progress('gagal', ['gagal'], 'Tahap ini belum tersedia') })

      await user.click(await screen.findByRole('button', { name: 'Verifikasi tanpa AI' }))
      const ask = await answerConfirm(user, 'Batal')
      expect(ask).toHaveTextContent('Semua item dinilai sendiri oleh ROCAN')
      expect(apiClient.post).not.toHaveBeenCalled()

      await user.click(screen.getByRole('button', { name: 'Verifikasi tanpa AI' }))
      await answerConfirm(user, 'Mulai verifikasi')

      expect(await screen.findByTestId('lokasi')).toHaveTextContent('/pengajuan/r1/verifikasi')
      expect(apiClient.post).toHaveBeenCalledTimes(1)
      expect(apiClient.post).toHaveBeenCalledWith('/api/v1/review-requests/r1/verification-without-ai')
    })

    it('keeps both choices locked while verification without AI is starting, and shows why it failed', async () => {
      vi.mocked(apiClient.post).mockRejectedValue({ response: { status: 409, data: { detail: 'Verifikasi tanpa AI hanya untuk pengajuan berstatus gagal' } } })
      const user = userEvent.setup()
      open({ current: { status: 'gagal' }, user: testUser('rocan'), progress: progress('gagal', ['gagal'], 'x') })
      await user.click(await screen.findByRole('button', { name: 'Verifikasi tanpa AI' }))
      await answerConfirm(user, 'Mulai verifikasi')

      expect(await screen.findByText('Verifikasi tanpa AI hanya untuk pengajuan berstatus gagal')).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'Coba ulang reviu' })).toBeEnabled()
    })

    it('locks the retry while verification without AI is starting', async () => {
      vi.mocked(apiClient.post).mockReturnValue(new Promise(() => {}))
      const user = userEvent.setup()
      open({ current: { status: 'gagal' }, user: testUser('rocan'), progress: progress('gagal', ['gagal'], 'x') })
      await user.click(await screen.findByRole('button', { name: 'Verifikasi tanpa AI' }))
      await answerConfirm(user, 'Mulai verifikasi')

      expect(screen.getByRole('button', { name: 'Coba ulang reviu' })).toBeDisabled()
      expect(screen.getByRole('button', { name: 'Verifikasi tanpa AI' })).toBeDisabled()
    })

    it('locks verification without AI once a retry is on its way', async () => {
      vi.mocked(apiClient.post).mockReturnValue(new Promise(() => {}))
      const user = userEvent.setup()
      open({ current: { status: 'gagal' }, user: testUser('rocan'), progress: progress('gagal', ['gagal'], 'x') })
      await user.click(await screen.findByRole('button', { name: 'Coba ulang reviu' }))

      expect(screen.getByRole('button', { name: 'Verifikasi tanpa AI' })).toBeDisabled()
    })

    it('waits for the backend when progress is not available, without asking again', async () => {
      vi.useFakeTimers({ shouldAdvanceTime: true })
      open({ current: { status: 'menunggu_review' } })
      expect(await screen.findByText(/progres reviu akan tampil/)).toBeInTheDocument()
      const progressCalls = () => vi.mocked(apiClient.get).mock.calls.filter(([url]) => String(url).endsWith('/progress')).length
      expect(progressCalls()).toBe(1)

      await vi.advanceTimersByTimeAsync(15000)

      expect(progressCalls()).toBe(1)
      vi.useRealTimers()
    })

    it('checks again every 5 seconds while the review runs and stops when it is done', async () => {
      vi.useFakeTimers({ shouldAdvanceTime: true })
      let calls = 0
      open({
        current: { status: 'dalam_proses' },
        progress: () => (++calls === 1 ? progress('dalam_proses', ['berjalan']) : progress('siap_diverifikasi', Array(8).fill('selesai'))),
      })
      await screen.findByText('Ekstraksi TOR dan RAB')
      expect(calls).toBe(1)

      await vi.advanceTimersByTimeAsync(5000)
      await vi.waitFor(() => expect(calls).toBe(2))
      await vi.advanceTimersByTimeAsync(15000)
      expect(calls).toBe(2)
      vi.useRealTimers()
    })

    it('shows ROCAN the verification button in the history as soon as the review finishes, without reloading', async () => {
      vi.useFakeTimers({ shouldAdvanceTime: true })
      let status = 'dalam_proses'
      open({
        current: { status: 'dalam_proses' }, live: () => ({ status: status as ReviewRequest['status'] }), user: testUser('rocan'),
        progress: () => progress(status, status === 'dalam_proses' ? ['berjalan'] : Array(8).fill('selesai')),
      })
      await screen.findByText('Pengajuan awal')
      expect(screen.queryByRole('link', { name: 'Hasil reviu Pengajuan awal' })).not.toBeInTheDocument()

      status = 'siap_diverifikasi'
      await vi.advanceTimersByTimeAsync(5000)

      const link = await screen.findByRole('link', { name: 'Hasil reviu Pengajuan awal' })
      expect(link).toHaveAttribute('href', '/pengajuan/r1/verifikasi')
      expect(link).toHaveTextContent('Verifikasi')
      vi.useRealTimers()
    })
  })

})
