import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../../api/client'
import type { ReviewRequest } from '../../api/reviewRequests'
import { request, reviewResult } from '../../test-fixtures'
import { renderAt, testUser } from '../../test-utils'
import RequestResultPage from '../RequestResultPage'

vi.mock('../../api/client')
// pdf.js tidak berjalan di jsdom: penampil diganti iframe yang menampilkan halaman dan kutipan yang diminta.
vi.mock('../../components/PdfViewer', () => ({
  default: ({ url, name, page, quote }: { url: string; name: string; page?: number; quote?: string | null }) => (
    <iframe title={`Dokumen ${name}`} src={page ? `${url}#page=${page}` : url} data-kutipan={quote ?? ''} />
  ),
}))

const NOT_AVAILABLE = { response: { status: 404, data: { detail: 'Hasil review belum tersedia' } } }

function open({ current = {}, versions, result }: { current?: Partial<ReviewRequest>; versions?: ReviewRequest[]; result?: unknown } = {}) {
  const item = request({ id: 'r1', status: 'selesai_revisi', ...current })
  vi.mocked(apiClient.get).mockImplementation(async (url: string) => {
    if (url.endsWith('/versions')) return { data: versions ?? [item] }
    if (url.endsWith('/result')) {
      if (result === undefined) throw NOT_AVAILABLE
      return { data: result }
    }
    if (url.includes('/documents/')) return { data: new Blob(['%PDF-']) }
    if (url.startsWith('/api/v1/reference-documents/')) return { data: new Blob(['%PDF-']), headers: { 'content-type': 'application/pdf' } }
    return { data: item }
  })
  return renderAt(<RequestResultPage />, { user: testUser('satker'), route: '/pengajuan/r1/hasil', path: '/pengajuan/:id/hasil' })
}

describe('RequestResultPage', () => {
  beforeEach(() => {
    localStorage.clear()
    URL.createObjectURL = vi.fn(() => 'blob:dokumen')
    URL.revokeObjectURL = vi.fn()
  })

  it('is its own page with a trail back to the request and the stage of this version', async () => {
    const v1 = request({ id: 'r0', status: 'selesai_revisi' })
    const v2 = request({ id: 'r1', version_number: 2, parent_request_id: 'r0', status: 'selesai_disetujui' })
    open({ current: v2, versions: [v1, v2], result: { review_request_id: 'r1', hasil_final: reviewResult().hasil_final, decision: 'selesai_disetujui', finalized_at: '2026-11-06T02:00:00Z' } })

    expect(await screen.findByRole('heading', { level: 1, name: 'Hasil reviu' })).toBeInTheDocument()
    expect(await screen.findByText('Perbaikan 1 · Versi 2')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Pengajuan' })).toHaveAttribute('href', '/pengajuan')
    expect(await screen.findByRole('link', { name: v2.title })).toHaveAttribute('href', '/pengajuan/r1')
  })

  it('shows the category below the table: the AI recommendation with its note, the final category, and the verifier note', async () => {
    const hasil_final = { ...reviewResult().hasil_final, category_note: 'Ciri K3 terbukti di Latar Belakang' }
    const ai_category = { claimed_category: 'K2', recommended_category: 'K3', status: 'Tidak Sesuai atau perlu revisi',
                          explanation: 'Ciri K3 ada di Latar Belakang.', evidence: [{ source: 'tor', page: 1, quote: 'Mendukung prioritas nasional' }] }
    open({ result: { review_request_id: 'r1', hasil_final, ai_category, decision: 'selesai_disetujui', finalized_at: '2026-11-06T02:00:00Z' } })

    const region = await screen.findByRole('region', { name: 'Kategori' })
    const section = within(region)
    expect(section.getAllByRole('columnheader').map((cell) => cell.textContent)).toEqual(['Kategori Pengajuan', 'AI', 'Catatan AI', 'Kategori Final', 'Catatan Verifikator'])
    const [claimed, ai, note, verifier, verifierNote] = section.getAllByRole('cell')
    expect(claimed).toHaveTextContent('K2')
    expect(ai).toHaveTextContent('K3')
    expect(note).toHaveTextContent('Ciri K3 ada di Latar Belakang.')
    expect(within(note).getByText('Mendukung prioritas nasional')).toBeInTheDocument()  // bukti dan rujukan
    expect(verifier).toHaveTextContent('K2 – RO Prioritas Strategis')
    expect(verifierNote).toHaveTextContent('Ciri K3 terbukti di Latar Belakang')
    // Dua kotak: Checklist (tabel butir) lalu Kategori di bawahnya.
    const checklist = screen.getByRole('region', { name: 'Checklist' })
    expect(within(checklist).getByRole('cell', { name: 'B.5' })).toBeInTheDocument()
    expect(checklist.compareDocumentPosition(region) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('shows the finalisation note to Satker', async () => {
    open({ result: { review_request_id: 'r1', hasil_final: reviewResult().hasil_final, decision: 'selesai_revisi', finalized_at: '2026-11-06T02:00:00Z', finalization_note: 'Perbaiki rincian biaya.' } })

    expect((await screen.findByText('Catatan finalisasi')).nextElementSibling).toHaveTextContent('Perbaiki rincian biaya.')
  })

  it('shows the final result to Satker as a table with the checklist question and the verifier note', async () => {
    const hasil_final = reviewResult().hasil_final
    hasil_final.items = hasil_final.items.map((item) => item.display_code === 'B.4' ? { ...item, criterion: 'Apakah keluaran terukur?' } : item)
    open({ result: { review_request_id: 'r1', hasil_final, decision: 'selesai_revisi', finalized_at: '2026-11-06T02:00:00Z' } })

    const b5 = (await screen.findByRole('cell', { name: 'B.5' })).closest('tr')!
    expect(within(b5).getByText('Rasio melebihi batas.')).toBeInTheDocument()
    expect(within(b5).getByText('Tidak sesuai')).toBeInTheDocument()
    expect([...screen.getAllByRole('table')[0].querySelectorAll('thead th')].map((cell) => cell.textContent)).toEqual(['Kode', 'Checklist', 'Status', 'Catatan AI', 'Catatan Verifikator'])
    // Pertanyaan checklist dan catatan ROCAN di kolomnya sendiri, terpisah dari penjelasan AI.
    const cells = within(screen.getByRole('cell', { name: 'B.4' }).closest('tr')!).getAllByRole('cell')
    expect(cells[1]).toHaveTextContent('Apakah keluaran terukur?')
    expect(cells[3]).toHaveTextContent('Keluaran tidak memiliki satuan.')
    expect(cells[4]).toHaveTextContent(/^Satuan tercantum di lampiran\.$/)
    // Nama kelompok checklist menjadi baris judul, tidak diulang di setiap item.
    expect([...document.querySelectorAll('tr.baris-bagian')].map((tr) => tr.textContent)).toContain('Keluaran terukur')
    expect(cells[1]).not.toHaveTextContent('Keluaran terukur')
  })

  it('shows the unverified AI result to Satker with a notice, no decision, and empty verifier notes', async () => {
    const hasil_final = { ...reviewResult().hasil_final, final_category: null }
    hasil_final.items = hasil_final.items.map((item) => ({ ...item, rocan_note: 'draf ROCAN yang tidak boleh tampil' }))
    open({
      current: { status: 'siap_diverifikasi' },
      result: { review_request_id: 'r1', verified: false, hasil_final, decision: null, finalized_at: null,
                ai_category: { claimed_category: 'K2', recommended_category: 'K2', status: 'Sesuai', explanation: 'Ciri K2 terbukti.' } },
    })

    expect(await screen.findByText('Rasio melebihi batas.')).toBeInTheDocument()
    expect(screen.getByText(/Hasil AI, belum diverifikasi/)).toBeInTheDocument()
    expect(screen.queryByText('Keputusan')).not.toBeInTheDocument()
    // Kolom catatan verifikator tetap ada, kosong.
    const cells = within(screen.getByRole('cell', { name: 'B.5' }).closest('tr')!).getAllByRole('cell')
    expect(cells[4]).toHaveTextContent(/^–$/)
    expect(screen.queryByText('draf ROCAN yang tidak boleh tampil')).not.toBeInTheDocument()
    // Kategori: rekomendasi AI sudah ada, verifikator menunggu, catatan verifikator kosong.
    const [, ai, note, verifier, verifierNote] = within(screen.getByRole('region', { name: 'Kategori' })).getAllByRole('cell')
    expect(ai).toHaveTextContent('K2')
    expect(note).toHaveTextContent('Ciri K2 terbukti.')
    expect(verifier).toHaveTextContent(/^Menunggu verifikasi$/)
    expect(verifierNote).toHaveTextContent(/^–$/)
  })

  describe('list with the documents', () => {
    const finished = (hasil_final = reviewResult().hasil_final, extra = {}) =>
      ({ review_request_id: 'r1', hasil_final, decision: 'selesai_revisi', finalized_at: '2026-11-06T02:00:00Z', ...extra })
    const card = async (code: string) => (await screen.findByText(code, { selector: 'li.butir .kode' })).closest('li')!

    it('keeps the layout choice in the page head that sticks while scrolling, below the trail', async () => {
      open({ result: finished() })

      const choice = await screen.findByRole('group', { name: 'Tampilan' })
      const head = choice.closest('.kepala-menempel')!
      expect(head).not.toBeNull()
      expect(within(head as HTMLElement).getByRole('heading', { level: 1, name: 'Hasil reviu' })).toBeInTheDocument()
      expect(head.contains(screen.getByRole('link', { name: 'Pengajuan' }))).toBe(false)  // jejak ikut tergulir
      expect(head.parentElement).toHaveClass('halaman-verifikasi')
      expect((head.parentElement as HTMLElement).style.getPropertyValue('--tinggi-kepala')).toMatch(/px$/)
    })

    it('opens a quote from the table beside the list, at its page, and remembers the choice', async () => {
      const user = userEvent.setup()
      open({ result: finished() })

      const b3 = (await screen.findByRole('cell', { name: 'B.3' })).closest('tr')!
      await user.click(within(b3).getByRole('button', { name: /hal\. 2/ }))

      const viewer = await screen.findByTitle('Dokumen TOR')
      expect(viewer).toHaveAttribute('src', 'blob:dokumen#page=2')
      expect(viewer).toHaveAttribute('data-kutipan', 'Berdasarkan Peraturan Menteri')
      expect(screen.getByRole('button', { name: 'Daftar + dokumen' })).toHaveAttribute('aria-pressed', 'true')
      expect(await card('B.3')).toBeInTheDocument()
      expect(screen.queryByRole('columnheader', { name: 'Catatan Verifikator' })).not.toBeInTheDocument()
      expect(localStorage.getItem('hasil-tampilan')).toBe('daftar')

      await user.click(screen.getByRole('button', { name: 'RAB' }))
      expect(await screen.findByTitle('Dokumen RAB')).toBeInTheDocument()
      await user.click(screen.getByRole('button', { name: 'Tabel' }))
      expect(screen.queryByTitle('Dokumen RAB')).not.toBeInTheDocument()
      expect(await screen.findByRole('cell', { name: 'B.3' })).toBeInTheDocument()
    })

    it('opens an active reference document a quote comes from as a third tab', async () => {
      const user = userEvent.setup()
      localStorage.setItem('hasil-tampilan', 'daftar')
      const hasil_final = reviewResult().hasil_final
      hasil_final.items = hasil_final.items.map((item) => item.item_id === 'i3' ? { ...item, evidence: [{
        source: 'reference_document' as const, document_id: 'doc-renstra', section: 'Renstra 2025-2029 — 6. Penyiaran', page: 43, quote: 'Disrupsi digital.' }] } : item)
      open({ result: finished(hasil_final) })

      expect(await screen.findByTitle('Dokumen TOR')).toBeInTheDocument()  // tampilan tersimpan dipakai
      await user.click(within(await card('B.3')).getByRole('button', { name: 'Renstra 2025-2029, hal. 43' }))

      const viewer = await screen.findByTitle('Dokumen Renstra 2025-2029')
      expect(viewer).toHaveAttribute('src', 'blob:dokumen#page=43')
      expect(viewer).toHaveAttribute('data-kutipan', 'Disrupsi digital.')
      expect(apiClient.get).toHaveBeenCalledWith('/api/v1/reference-documents/doc-renstra/file', expect.anything())
      expect(screen.getByRole('button', { name: 'Renstra 2025-2029' })).toHaveAttribute('aria-pressed', 'true')
    })

    it('shows each item read-only with the verifier note, and the category as a list whose quote opens too', async () => {
      const user = userEvent.setup()
      localStorage.setItem('hasil-tampilan', 'daftar')
      const ai_category = { claimed_category: 'K2', recommended_category: 'K3', status: 'Tidak Sesuai atau perlu revisi',
                            explanation: 'Ciri K3 ada di Latar Belakang.', evidence: [{ source: 'rab' as const, page: 3, quote: 'Belanja jasa' }] }
      open({ result: finished(undefined, { ai_category }) })

      const b4 = await card('B.4')
      expect(within(b4).getByText('Keluaran tidak memiliki satuan.')).toBeInTheDocument()
      expect(within(b4).getByText('Satuan tercantum di lampiran.')).toBeInTheDocument()
      expect(within(b4).queryByRole('radio')).not.toBeInTheDocument()
      expect(within(b4).queryByRole('textbox')).not.toBeInTheDocument()

      const kategori = within(screen.getByRole('region', { name: 'Kategori' }))
      expect(kategori.queryByRole('table')).not.toBeInTheDocument()
      expect(kategori.getByText('Catatan AI').nextElementSibling).toHaveTextContent('Ciri K3 ada di Latar Belakang.')
      await user.click(kategori.getByRole('button', { name: /hal\. 3/ }))
      expect(await screen.findByTitle('Dokumen RAB')).toHaveAttribute('src', 'blob:dokumen#page=3')
    })

    it('says the verifier has not assessed an item yet before finalisation', async () => {
      localStorage.setItem('hasil-tampilan', 'daftar')
      const hasil_final = reviewResult().hasil_final
      hasil_final.items = hasil_final.items.map((item) => ({ ...item, rocan_note: 'draf ROCAN yang tidak boleh tampil' }))
      open({ current: { status: 'siap_diverifikasi' }, result: { review_request_id: 'r1', verified: false, hasil_final, decision: null, finalized_at: null } })

      const b5 = await card('B.5')
      expect(within(b5).getByText('Menunggu verifikasi.')).toBeInTheDocument()
      expect(within(b5).getAllByText('Tidak sesuai')).toHaveLength(1)  // hanya status AI
      expect(screen.queryByText('draf ROCAN yang tidak boleh tampil')).not.toBeInTheDocument()
    })
  })

  it('says when the result is not available yet, with a way back', async () => {
    open({ current: { status: 'dalam_proses' } })

    expect(await screen.findByRole('alert')).toHaveTextContent('Hasil review belum tersedia')
    expect(screen.getByRole('link', { name: 'Kembali ke pengajuan' })).toHaveAttribute('href', '/pengajuan/r1')
  })
})
