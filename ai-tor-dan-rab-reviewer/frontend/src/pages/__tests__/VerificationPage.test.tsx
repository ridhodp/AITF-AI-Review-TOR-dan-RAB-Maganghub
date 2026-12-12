import { act, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../../api/client'
import type { ResultItem, ReviewResult } from '../../api/results'
import type { RequestStatus } from '../../api/reviewRequests'
import { request, reviewResult } from '../../test-fixtures'
import { answerConfirm, renderAt, testUser } from '../../test-utils'
import VerificationPage from '../VerificationPage'

vi.mock('../../api/client')
// pdf.js tidak berjalan di jsdom: penampil diganti iframe yang menampilkan halaman dan kutipan yang diminta.
vi.mock('../../components/PdfViewer', () => ({
  default: ({ url, name, page, quote, jump, anchor }: { url: string; name: string; page?: number; quote?: string | null; jump?: number; anchor?: string | null }) => (
    <iframe title={`Dokumen ${name}`} src={page ? `${url}#page=${page}` : url} data-kutipan={quote ?? ''} data-lompat={jump ?? 0} data-label={anchor ?? ''} />
  ),
}))

const PATCH_URL = '/api/v1/review-requests/r1/result/final'

const LAYOUT_KEY = 'verifikasi-tampilan-v2'

/** ``layout``: tampilan yang tersimpan sebelum halaman dibuka; ``null`` = tidak diubah (bawaan Tabel, atau pilihan sebelumnya). */
function open(result: ReviewResult = reviewResult(), status: RequestStatus = 'siap_diverifikasi', layout: 'daftar' | 'tabel' | null = 'daftar') {
  if (layout) localStorage.setItem(LAYOUT_KEY, layout)
  vi.mocked(apiClient.get).mockImplementation(async (url: string) => {
    if (url.endsWith('/result')) return { data: result }
    if (url.endsWith(`/checklists/${result.checklist_version_id}`)) {
      return { data: { id: result.checklist_version_id, screening_1_items: [{ item_id: 'i3', criterion: 'Latar belakang memuat dasar hukum kegiatan' }], screening_2_items: [] } }
    }
    if (url.includes('/documents/')) return { data: new Blob(['%PDF-']) }
    if (url.startsWith('/api/v1/reference-documents/')) return { data: new Blob(['%PDF-']), headers: { 'content-type': 'application/pdf' } }
    return { data: request({ status }) }
  })
  return renderAt(<VerificationPage />, { user: testUser('rocan'), route: '/pengajuan/r1/verifikasi', path: '/pengajuan/:id/verifikasi' })
}

const row = async (code: string) => (await screen.findByText(code, { selector: 'li.butir .kode' })).closest('li')!

const choice = (item: HTMLElement, code: string) => within(item).getByRole('group', { name: `Penilaian verifikator ${code}` })
const note = (item: HTMLElement, code: string) => within(item).getByLabelText(`Catatan verifikator ${code}`)

/** Hasil dengan item tertentu sudah dinilai ROCAN (status tersimpan apa adanya). */
function assessed(...ids: string[]): ReviewResult {
  const base = reviewResult()
  return { ...base, hasil_final: { ...base.hasil_final, items: base.hasil_final.items.map((item) => ({ ...item, checked: item.checked || ids.includes(item.item_id) })) } }
}

describe('VerificationPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.restoreAllMocks()
    URL.createObjectURL = vi.fn(() => 'blob:dokumen')
    URL.revokeObjectURL = vi.fn()
  })

  describe('AI result and ROCAN assessment', () => {
    it('shows the AI result read-only, separate from the ROCAN assessment and note', async () => {
      open()
      const item = await row('B.4')
      const ai = within(item).getByRole('group', { name: 'Hasil AI B.4' })

      expect(within(ai).getByText('Tidak sesuai')).toBeInTheDocument()
      expect(within(ai).getByText('Keluaran tidak memiliki satuan.')).toBeInTheDocument()
      expect(within(ai).queryByRole('textbox')).not.toBeInTheDocument()
      expect(within(choice(item, 'B.4')).getByRole('button', { name: /^Sesuai/ })).toHaveAttribute('aria-pressed', 'true')
      expect(note(item, 'B.4')).toHaveValue('Satuan tercantum di lampiran.')
      // Tidak ada tanda "Dinilai"/"Mengikuti AI"; item yang berbeda dari AI ditandai kuning.
      expect(within(item).queryByText('Dinilai')).not.toBeInTheDocument()
      expect(item).toHaveClass('butir-beda-ai')
      // Label terlihat tanpa kode item; kodenya hanya ada di nama untuk pembaca layar.
      expect(within(item).getByText('Catatan verifikator').tagName).toBe('LABEL')
      expect(within(item).queryByText('Catatan verifikator B.4')).not.toBeInTheDocument()
    })

    it('starts from the AI result: the matching choice is selected and marked as following the AI', async () => {
      open()
      const item = await row('B.5')
      const radios = within(choice(item, 'B.5')).getAllByRole('button')

      expect(radios).toHaveLength(2)
      expect(radios[0]).toHaveAccessibleName('Sesuai')
      expect(radios[1]).toHaveAccessibleName('Tidak sesuai')
      expect(radios.map((radio) => radio.getAttribute('aria-pressed') === 'true')).toEqual([false, true])
      expect(within(item).getByText('Sama dengan penilaian AI')).toBeInTheDocument()
      expect(within(item).queryByText('Mengikuti AI')).not.toBeInTheDocument()
      expect(item).not.toHaveClass('butir-beda-ai')
    })

    it('saves an assessment that agrees with the AI without asking for a note', async () => {
      vi.mocked(apiClient.patch).mockReturnValue(new Promise(() => {}))
      const user = userEvent.setup()
      open()
      const item = await row('B.5')
      await user.click(within(choice(item, 'B.5')).getByRole('button', { name: /^Sesuai/ }))
      expect(within(item).getByText('Berbeda dari penilaian AI (Tidak sesuai)')).toBeInTheDocument()
      expect(item).toHaveClass('butir-beda-ai')
      await user.click(within(choice(item, 'B.5')).getByRole('button', { name: /^Tidak sesuai/ }))  // kembali ke hasil AI
      expect(within(item).getByText('Sama dengan penilaian AI')).toBeInTheDocument()
      expect(item).not.toHaveClass('butir-beda-ai')
      await user.click(screen.getByRole('button', { name: 'Simpan draf' }))

      expect(apiClient.patch).toHaveBeenCalledWith(PATCH_URL, { expected_revision: 3, items: [{ item_id: 'i5', status: 'Tidak Sesuai atau perlu revisi' }] })
    })

    it('needs a note before an assessment that differs from the AI can be saved, then sends it once', async () => {
      vi.mocked(apiClient.patch).mockReturnValue(new Promise(() => {}))
      const user = userEvent.setup()
      open()
      const item = await row('B.5')
      const save = screen.getByRole('button', { name: 'Simpan draf' })
      await user.click(within(choice(item, 'B.5')).getByRole('button', { name: /^Sesuai/ }))

      expect(within(item).getByText('Wajib diisi karena penilaian Anda berbeda dari AI.')).toBeInTheDocument()
      expect(screen.getByText(/Isi catatan untuk item yang penilaiannya berbeda dari AI: B.5/)).toBeInTheDocument()
      expect(save).toBeDisabled()
      await user.type(note(item, 'B.5'), 'Rasio sudah dikoreksi')
      await user.dblClick(save)

      expect(apiClient.patch).toHaveBeenCalledTimes(1)
      expect(apiClient.patch).toHaveBeenCalledWith(PATCH_URL, {
        expected_revision: 3, items: [{ item_id: 'i5', status: 'Sesuai', rocan_note: 'Rasio sudah dikoreksi' }],
      })
    })

    it('saves a note on its own', async () => {
      vi.mocked(apiClient.patch).mockReturnValue(new Promise(() => {}))
      const user = userEvent.setup()
      open()
      await user.type(note(await row('B.3'), 'B.3'), 'Cek ulang hal. 3')
      await user.click(screen.getByRole('button', { name: 'Simpan draf' }))

      expect(apiClient.patch).toHaveBeenCalledWith(PATCH_URL, { expected_revision: 3, items: [{ item_id: 'i3', rocan_note: 'Cek ulang hal. 3' }] })
    })

    it('grows the note box with its text instead of a drag handle', async () => {
      // jsdom tidak mengukur teks: tinggi isi ditiru dari jumlah baris. Seperti di browser, nilainya tidak
      // pernah lebih kecil dari tinggi kotak saat ini, jadi kotak hanya bisa mengecil bila tingginya direset dulu.
      const scrollHeight = vi.spyOn(HTMLTextAreaElement.prototype, 'scrollHeight', 'get')
        .mockImplementation(function (this: HTMLTextAreaElement) {
          return Math.max(24 * (this.value.split('\n').length + 4), parseFloat(this.style.height) || 0)
        })
      const user = userEvent.setup()
      open()
      const field = note(await row('B.3'), 'B.3')
      expect(field.style.height).toBe('120px')

      await user.type(field, 'satu{Enter}dua{Enter}tiga')
      expect(field.style.height).toBe('168px')
      await user.clear(field)
      expect(field.style.height).toBe('120px')
      scrollHeight.mockRestore()
    })

    it('will not save an emptied note while the assessment still differs from the AI', async () => {
      const user = userEvent.setup()
      open()
      const item = await row('B.4')
      await user.clear(note(item, 'B.4'))

      expect(within(item).getByText('Wajib diisi karena penilaian Anda berbeda dari AI.')).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'Simpan draf' })).toBeDisabled()
    })

    it('assesses an item the AI failed on without asking for a note', async () => {
      vi.mocked(apiClient.patch).mockReturnValue(new Promise(() => {}))
      const failed = reviewResult()
      const error = { status: 'Terjadi Kesalahan pada proses' as const, explanation: '', error_reason: 'Model tidak menjawab' }
      failed.hasil_ai!.items![2] = { ...failed.hasil_ai!.items![2], ...error }
      failed.hasil_final.items[2] = { ...failed.hasil_final.items[2], ...error }
      const user = userEvent.setup()
      open(failed)
      const item = await row('B.5')
      await user.click(within(choice(item, 'B.5')).getByRole('button', { name: /^Sesuai/ }))

      expect(within(item).queryByText('Wajib diisi karena penilaian Anda berbeda dari AI.')).not.toBeInTheDocument()
      await user.click(screen.getByRole('button', { name: 'Simpan draf' }))
      expect(apiClient.patch).toHaveBeenCalledWith(PATCH_URL, { expected_revision: 3, items: [{ item_id: 'i5', status: 'Sesuai' }] })
    })

    it('lists the items the AI judged without evidence for a manual check and marks them, without blocking anything', async () => {
      const user = userEvent.setup()
      const flagged = reviewResult()
      const mark = { status: 'Sesuai' as const, evidence: [], error_reason: null, needs_check: 'Bukti kutipan tidak ditemukan di TOR' }
      flagged.hasil_ai!.items![2] = { ...flagged.hasil_ai!.items![2], ...mark }
      flagged.hasil_final.items[2] = { ...flagged.hasil_final.items[2], ...mark }
      open(flagged)

      const notice = await screen.findByRole('note', { name: 'Item yang perlu diperiksa manual' })
      expect(within(notice).getByText('1 item perlu diperiksa manual')).toBeInTheDocument()
      expect(within(notice).getAllByRole('button').map((button) => button.textContent)).toEqual(['B.5'])
      const target = await row('B.5')
      target.scrollIntoView = vi.fn()
      await user.click(within(notice).getByRole('button', { name: 'Lihat B.5' }))
      expect(target).toHaveFocus()
      const ai = within(target).getByRole('group', { name: 'Hasil AI B.5' })
      expect(ai).toHaveTextContent('Periksa manual: Bukti kutipan tidak ditemukan di TOR.')
      expect(within(ai).getByText('Sesuai')).toBeInTheDocument()
      expect(within(await row('B.4')).queryByText(/Periksa manual/)).not.toBeInTheDocument()
      // Bukan kegagalan AI: tidak masuk kotak gagal dan tidak wajib dinilai sebelum finalisasi.
      expect(screen.queryByRole('note', { name: 'Item yang gagal dinilai AI' })).not.toBeInTheDocument()
    })

    it('names the reason the AI failed once instead of repeating it on every item', async () => {
      const user = userEvent.setup()
      const failed = reviewResult()
      const reason = 'Review AI gagal pada tahap ekstraksi dokumen (Tahap ini belum tersedia); item dinilai ROCAN tanpa AI.'
      const error = { status: 'Terjadi Kesalahan pada proses' as const, explanation: '', evidence: [], error_reason: reason }
      for (const index of [1, 2]) {
        failed.hasil_ai!.items![index] = { ...failed.hasil_ai!.items![index], ...error }
        failed.hasil_final.items[index] = { ...failed.hasil_final.items[index], ...error }
      }
      open(failed)

      const notice = await screen.findByRole('note', { name: 'Item yang gagal dinilai AI' })
      expect(notice).not.toHaveAttribute('open')
      expect(within(notice).getByText('2 item gagal dinilai AI')).toBeInTheDocument()
      await user.click(within(notice).getByText('2 item gagal dinilai AI'))
      expect(notice).toHaveAttribute('open')
      // Satu alasan sekali, beserta kode item yang terkena; kodenya melompat ke item itu.
      expect(screen.getAllByText(reason)).toHaveLength(1)
      const codes = within(notice).getAllByRole('button').map((button) => button.textContent)
      expect(codes).toEqual(['B.4', 'B.5'])
      const target = await row('B.5')
      target.scrollIntoView = vi.fn()
      await user.click(within(notice).getByRole('button', { name: 'Lihat B.5' }))
      expect(target.scrollIntoView).toHaveBeenCalled()
      expect(target).toHaveFocus()
      const ai = within(await row('B.4')).getByRole('group', { name: 'Hasil AI B.4' })
      expect(within(ai).getByText('–')).toBeInTheDocument()
      expect(within(ai).getByText('Gagal diperiksa')).toBeInTheDocument()

      await user.click(screen.getByRole('button', { name: 'Tabel' }))
      const b5 = screen.getByRole('cell', { name: 'B.5' }).closest('tr')!
      expect(within(b5).getAllByRole('cell')[3]).toHaveTextContent(/^–$/)
      expect(screen.getAllByText(reason)).toHaveLength(1)
    })

    it('drops a note that is typed back to the saved one', async () => {
      const user = userEvent.setup()
      open()
      const field = note(await row('B.4'), 'B.4')
      await user.type(field, 'x')
      expect(screen.getByRole('button', { name: 'Simpan draf' })).toBeEnabled()

      await user.type(field, '{Backspace}')
      expect(screen.getByRole('button', { name: 'Simpan draf' })).toBeDisabled()
    })

    it('drops a change that is set back to the saved value', async () => {
      const user = userEvent.setup()
      open()
      const item = await row('B.4')
      await user.click(within(choice(item, 'B.4')).getByRole('button', { name: /^Tidak sesuai/ }))
      expect(screen.getByRole('button', { name: 'Simpan draf' })).toBeEnabled()

      await user.click(within(choice(item, 'B.4')).getByRole('button', { name: /^Sesuai/ }))
      expect(screen.getByRole('button', { name: 'Simpan draf' })).toBeDisabled()
      expect(screen.getByText('Tidak ada perubahan yang belum disimpan.')).toBeInTheDocument()
    })
  })

  describe('AI and ROCAN tallies, progress', () => {
    const counts = (label: string) => screen.getByRole('group', { name: `Rekap ${label}` }).textContent

    it('counts the AI result and the ROCAN assessments separately, following unsaved changes', async () => {
      const user = userEvent.setup()
      open()
      await row('B.3')
      expect(counts('AI')).toMatch(/1\s*Sesuai.*2\s*Tidak sesuai/)
      // B.3 dan B.5 mengikuti AI; B.4 dinilai Sesuai oleh ROCAN.
      expect(counts('Verifikator')).toMatch(/2\s*Sesuai.*1\s*Tidak sesuai/)

      await user.click(within(choice(await row('B.3'), 'B.3')).getByRole('button', { name: /^Tidak sesuai/ }))
      expect(counts('Verifikator')).toMatch(/1\s*Sesuai.*2\s*Tidak sesuai/)
    })

    it('only asks ROCAN to assess the items the AI failed on, and can show only those', async () => {
      const user = userEvent.setup()
      const failed = reviewResult()
      const error = { status: 'Terjadi Kesalahan pada proses' as const, explanation: '', evidence: [], error_reason: 'Model tidak menjawab butir ini' }
      failed.hasil_ai!.items![2] = { ...failed.hasil_ai!.items![2], ...error }
      failed.hasil_final.items[2] = { ...failed.hasil_final.items[2], ...error }
      open(failed)
      expect(await screen.findByText(/item yang gagal dinilai AI sudah dinilai/)).toHaveTextContent('0 dari 1 item yang gagal dinilai AI sudah dinilai')
      const b5 = await row('B.5')
      expect(within(b5).getByText('Belum dinilai')).toBeInTheDocument()
      expect(within(choice(b5, 'B.5')).getAllByRole('button').every((radio) => radio.getAttribute('aria-pressed') !== 'true')).toBe(true)

      await user.click(screen.getByLabelText('Hanya yang perlu dinilai'))
      expect(screen.getAllByText(/^B\.\d$/, { selector: 'li.butir .kode' }).map((code) => code.textContent)).toEqual(['B.5'])

      await user.click(within(choice(await row('B.5'), 'B.5')).getByRole('button', { name: /^Sesuai/ }))
      expect(screen.getByText(/item yang gagal dinilai AI sudah dinilai/)).toHaveTextContent('1 dari 1 item yang gagal dinilai AI sudah dinilai')
      expect(screen.getByText('Semua item yang perlu dinilai sudah dinilai.')).toBeInTheDocument()
    })

    it('still opens the detail table of an item the rule check could not decide', async () => {
      const user = userEvent.setup()
      const failed = reviewResult()
      const detail = { title: 'Rincian Reviu Harga Satuan terhadap SBM', reference: 'Standar Biaya Masukan TA 2026 (PMK 32/2025)',
        tables: [{ title: null, headers: ['No', 'Uraian item', 'Hasil'], rows: [['1', 'Uang Harian', 'Periksa manual']] }] }
      const error = { status: 'Terjadi Kesalahan pada proses' as const, explanation: '', evidence: [], error_reason: 'Perlu ditinjau manual', detail_table: detail }
      failed.hasil_ai!.items![2] = { ...failed.hasil_ai!.items![2], ...error }
      failed.hasil_final.items[2] = { ...failed.hasil_final.items[2], ...error }
      open(failed)

      expect(within(await row('B.5')).getByText('Perlu ditinjau manual')).toBeInTheDocument()  // ringkasan Tim A di sel hasil AI
      await user.click(within(await row('B.5')).getByRole('button', { name: 'Rincian' }))

      expect(within(screen.getByRole('dialog', { name: 'Rincian Reviu Harga Satuan terhadap SBM' })).getByText('Uang Harian')).toBeInTheDocument()
    })

    it('says the assessment follows the AI when the AI judged every item', async () => {
      open()

      expect(await screen.findByText('Penilaian awal mengikuti hasil AI. Ubah pilihan pada item yang Anda nilai berbeda.')).toBeInTheDocument()
      expect(screen.queryByLabelText('Hanya yang perlu dinilai')).not.toBeInTheDocument()
    })
  })

  describe('table view', () => {
    it('keeps the view switch in a header that sticks, and places the document and table headers below it', async () => {
      vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockImplementation(function (this: HTMLElement) {
        return this.classList.contains('kepala-menempel') ? 64 : 0
      })
      open()
      await row('B.3')

      const head = screen.getByRole('heading', { level: 1, name: 'Verifikasi hasil reviu' }).parentElement!
      expect(head).toHaveClass('kepala-menempel')
      expect(within(head).getByRole('group', { name: 'Tampilan' })).toBeInTheDocument()
      expect(head.parentElement!.style.getPropertyValue('--tinggi-kepala')).toBe('64px')
      vi.restoreAllMocks()
    })

    it('shows the AI and ROCAN notes side by side and assesses an item in place', async () => {
      vi.mocked(apiClient.patch).mockReturnValue(new Promise(() => {}))
      const user = userEvent.setup()
      open()
      await row('B.3')
      await user.click(screen.getByRole('button', { name: 'Tabel' }))

      const b4 = screen.getByRole('cell', { name: 'B.4' }).closest('tr')!
      expect(within(b4).getByText('Keluaran tidak memiliki satuan.')).toBeInTheDocument()
      expect(note(b4, 'B.4')).toHaveValue('Satuan tercantum di lampiran.')
      expect(screen.queryByTitle('Dokumen TOR')).not.toBeInTheDocument()

      const b5 = screen.getByRole('cell', { name: 'B.5' }).closest('tr')!
      await user.click(within(choice(b5, 'B.5')).getByRole('button', { name: /^Sesuai/ }))
      await user.type(note(b5, 'B.5'), 'Rasio benar')
      await user.click(screen.getByRole('button', { name: 'Simpan draf' }))
      expect(apiClient.patch).toHaveBeenCalledWith(PATCH_URL, {
        expected_revision: 3, items: [{ item_id: 'i5', status: 'Sesuai', rocan_note: 'Rasio benar' }],
      })
    })

    it('opens the list with the document at the item whose evidence was clicked in the table', async () => {
      const user = userEvent.setup()
      open(reviewResult(), 'siap_diverifikasi', 'tabel')
      const scrolled = vi.fn()
      Element.prototype.scrollIntoView = scrolled
      const b3 = (await screen.findByRole('cell', { name: 'B.3' })).closest('tr')!
      expect(screen.queryByTitle('Dokumen TOR')).not.toBeInTheDocument()  // tabel tanpa dokumen di samping
      await user.click(within(b3).getByText('Bukti dari TOR (1)'))  // di tabel, bukti dilipat
      await user.click(await within(b3).findByRole('button', { name: 'TOR, hal. 2' }))

      expect(screen.getByRole('button', { name: 'Daftar + dokumen' })).toHaveAttribute('aria-pressed', 'true')
      expect(await screen.findByTitle('Dokumen TOR')).toHaveAttribute('src', 'blob:dokumen#page=2')
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument()  // bukan pop-up
      const item = await row('B.3')
      expect(scrolled.mock.contexts).toContain(item)  // halaman digulir ke item yang sama
    })

    it('goes back to the last position in the table after opening evidence in the list', async () => {
      const user = userEvent.setup()
      open(reviewResult(), 'siap_diverifikasi', 'tabel')
      const scrollTo = vi.fn()
      window.scrollTo = scrollTo as typeof window.scrollTo
      Element.prototype.scrollIntoView = vi.fn()
      const b3 = (await screen.findByRole('cell', { name: 'B.3' })).closest('tr')!
      Object.defineProperty(window, 'scrollY', { value: 640, configurable: true })
      await user.click(within(b3).getByText('Bukti dari TOR (1)'))
      await user.click(await within(b3).findByRole('button', { name: 'TOR, hal. 2' }))
      expect(screen.getByRole('button', { name: 'Daftar + dokumen' })).toHaveAttribute('aria-pressed', 'true')

      await user.click(screen.getByRole('button', { name: 'Tabel' }))

      expect(scrollTo).toHaveBeenCalledWith(0, 640)
      Object.defineProperty(window, 'scrollY', { value: 0, configurable: true })
    })

    it('opens in the table by default, even when the list was chosen before the table became the default', async () => {
      localStorage.setItem('verifikasi-tampilan', 'daftar')  // kunci lama
      open(reviewResult(), 'siap_diverifikasi', null)

      expect(await screen.findByRole('cell', { name: 'B.3' })).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'Tabel' })).toHaveAttribute('aria-pressed', 'true')
      expect(screen.queryByTitle('Dokumen TOR')).not.toBeInTheDocument()
    })

    it('shows the document beside the list when the list is chosen', async () => {
      open()

      await row('B.3')
      expect(screen.getByRole('button', { name: 'Daftar + dokumen' })).toHaveAttribute('aria-pressed', 'true')
      expect(await screen.findByTitle('Dokumen TOR')).toBeInTheDocument()
      expect(screen.queryByRole('dialog', { name: 'Dokumen pengajuan' })).not.toBeInTheDocument()
    })
  })

  describe('unsaved changes in this tab', () => {
    async function assessB5(user: ReturnType<typeof userEvent.setup>) {
      const item = await row('B.5')
      await user.click(within(choice(item, 'B.5')).getByRole('button', { name: /^Sesuai/ }))
      await user.type(note(item, 'B.5'), 'Rasio benar')
    }

    it('come back after the page is opened again, with a note', async () => {
      const user = userEvent.setup()
      const first = open()
      await assessB5(user)
      first.unmount()

      open()
      const item = await row('B.5')
      expect(within(choice(item, 'B.5')).getByRole('button', { name: /^Sesuai/ })).toHaveAttribute('aria-pressed', 'true')
      expect(note(item, 'B.5')).toHaveValue('Rasio benar')
      // Diberitahukan sekali lewat pemberitahuan singkat; perubahannya tetap ada setelah ditutup.
      const toast = screen.getByText('1 perubahan yang belum disimpan dipulihkan. Tekan Simpan draf untuk menyimpannya.')
      await user.click(screen.getByRole('button', { name: 'Tutup pemberitahuan' }))
      await vi.waitFor(() => expect(toast).not.toBeInTheDocument())
      expect(note(item, 'B.5')).toHaveValue('Rasio benar')
      expect(screen.getByText('1 perubahan belum disimpan. Simpan draf terlebih dahulu.')).toBeInTheDocument()
    })

    it('are announced in a notice that is not hidden by the reminder about items the AI failed on', async () => {
      const user = userEvent.setup()
      const failed = reviewResult()
      const error = { status: 'Terjadi Kesalahan pada proses' as const, explanation: '', evidence: [], error_reason: 'x' }
      failed.hasil_ai!.items![0] = { ...failed.hasil_ai!.items![0], ...error }
      failed.hasil_final.items[0] = { ...failed.hasil_final.items[0], ...error }
      const first = open(failed)
      await assessB5(user)
      first.unmount()

      open(failed)
      await row('B.5')

      // Keduanya tampil bersama, ditumpuk di satu wadah, tidak saling menutupi.
      const notices = screen.getAllByRole('status').filter((node) => node.classList.contains('toast'))
      expect(notices.map((node) => node.parentElement?.className)).toEqual(['toast-area', 'toast-area'])
      expect(notices.map((node) => node.textContent)).toEqual(expect.arrayContaining([
        expect.stringContaining('1 perubahan yang belum disimpan dipulihkan'),
        expect.stringContaining('Item yang gagal dinilai AI wajib dinilai sebelum finalisasi: B.3.'),
      ]))
    })

    it('are announced only when something was restored', async () => {
      open()
      await row('B.3')
      expect(screen.queryByRole('button', { name: 'Tutup pemberitahuan' })).not.toBeInTheDocument()
    })

    it('are dropped once saved', async () => {
      vi.mocked(apiClient.patch).mockImplementation(async () => ({ data: reviewResult({ hasil_final: { ...reviewResult().hasil_final, revision: 4 } }) }))
      const user = userEvent.setup()
      const first = open()
      await assessB5(user)
      await user.click(screen.getByRole('button', { name: 'Simpan draf' }))
      await vi.waitFor(() => expect(screen.getByRole('button', { name: 'Simpan draf' })).toBeDisabled())
      first.unmount()

      open()
      expect(note(await row('B.5'), 'B.5')).toHaveValue('')
    })

    it('are not restored onto a newer revision of the result', async () => {
      sessionStorage.setItem('verifikasi:r1:2', JSON.stringify({ drafts: { i5: { status: 'Sesuai', rocan_note: 'lama' } }, category: null }))
      open()
      expect(note(await row('B.5'), 'B.5')).toHaveValue('')
    })
  })

  it('names each checklist group once and shows the question as the main text', async () => {
    const user = userEvent.setup()
    const base = reviewResult()
    const sameGroup = (items: ResultItem[] = []) => items.map((item) => (
      item.item_id === 'i4' ? { ...item, section: 'Latar belakang' } : item))
    open({ ...base, hasil_ai: { ...base.hasil_ai!, items: sameGroup(base.hasil_ai!.items) },
           hasil_final: { ...base.hasil_final, items: sameGroup(base.hasil_final.items) } })
    const b3 = await row('B.3')

    expect(screen.getAllByRole('heading', { name: 'Latar belakang' })).toHaveLength(1)  // B.3 dan B.4 sekelompok
    expect(screen.getByRole('heading', { name: 'Rasio biaya pendukung' })).toBeInTheDocument()
    expect(within(b3).queryByText('Latar belakang')).not.toBeInTheDocument()
    expect(await within(b3).findByText('Latar belakang memuat dasar hukum kegiatan')).toHaveClass('item-pertanyaan')

    await user.click(screen.getByRole('button', { name: 'Tabel' }))
    const headings = [...document.querySelectorAll('tr.baris-bagian')].map((tr) => tr.textContent)
    expect(headings).toEqual(['Latar belakang', 'Rasio biaya pendukung'])
    const cells = within(screen.getByRole('cell', { name: 'B.3' }).closest('tr')!).getAllByRole('cell')
    // Tanpa kolom No: sel pertama adalah kode item.
    expect(screen.queryByRole('columnheader', { name: 'No' })).not.toBeInTheDocument()
    expect(cells[0]).toHaveTextContent('B.3')
    expect(cells[1]).toHaveTextContent(/^Latar belakang memuat dasar hukum kegiatan$/)
    expect(within(screen.getByRole('cell', { name: 'B.4' }).closest('tr')!).getAllByRole('cell')[1]).toHaveTextContent(/^–$/)
  })

  it('hides a group heading that only repeats its question', async () => {
    const base = reviewResult()
    const asQuestion = (items: ResultItem[] = []) => items.map((item) => (
      item.item_id === 'i3' ? { ...item, section: 'Latar  belakang memuat dasar hukum KEGIATAN' } : item))
    open({ ...base, hasil_ai: { ...base.hasil_ai!, items: asQuestion(base.hasil_ai!.items) },
           hasil_final: { ...base.hasil_final, items: asQuestion(base.hasil_final.items) } })
    const b3 = await row('B.3')

    expect(await within(b3).findByText('Latar belakang memuat dasar hukum kegiatan')).toHaveClass('item-pertanyaan')
    expect(screen.queryByRole('heading', { name: /memuat dasar hukum/i })).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Rasio biaya pendukung' })).toBeInTheDocument()

    await userEvent.setup().click(screen.getByRole('button', { name: 'Tabel' }))
    const headings = [...document.querySelectorAll('tr.baris-bagian')].map((tr) => tr.textContent)
    expect(headings).toContain('Rasio biaya pendukung')
    expect(headings.some((text) => /memuat dasar hukum/i.test(text ?? ''))).toBe(false)
  })

  it('folds the evidence of an AI result in the table but shows the evidence of a rule check at once', async () => {
    const user = userEvent.setup()
    const base = reviewResult()
    const rule = (items: ResultItem[] = []) => items.map((item) => (
      item.item_id === 'i5' ? { ...item, method: 'rule', evidence: [{ source: 'rab' as const, section: 'Satuan Ukur', quote: 'Dokumen' }] } : item))
    open({ ...base, hasil_ai: { ...base.hasil_ai!, items: rule(base.hasil_ai!.items) }, hasil_final: { ...base.hasil_final, items: rule(base.hasil_final.items) } })
    await row('B.3')
    await user.click(screen.getByRole('button', { name: 'Tabel' }))

    const b3 = screen.getByRole('cell', { name: 'B.3' }).closest('tr')!
    const b5 = screen.getByRole('cell', { name: 'B.5' }).closest('tr')!
    expect(within(b3).getByText('Bukti dari TOR (1)').closest('details')).not.toHaveAttribute('open')  // llm_rag: dilipat
    expect(b5.querySelector('details')).toBeNull()  // aturan: tanpa lipatan
    expect(within(b5).getByText('Bukti dari RAB, Satuan Ukur')).toBeInTheDocument()
    expect(within(b5).getByText('Dokumen')).toBeInTheDocument()
  })

  it('shows the checklist criterion, explanation and evidence of an item', async () => {
    open()
    const item = await row('B.3')
    expect(await within(item).findByText('Latar belakang memuat dasar hukum kegiatan')).toBeInTheDocument()
    expect(within(item).getByText('Latar belakang memuat dasar hukum.')).toBeInTheDocument()
    expect(within(item).getByText('Berdasarkan Peraturan Menteri')).toBeInTheDocument()
  })

  it('jumps the document to the page of a piece of evidence', async () => {
    const user = userEvent.setup()
    open()
    // Nomor halaman dari backend (hasil ekstraksi), tanpa dicari ulang di PDF.
    const button = await within(await row('B.3')).findByRole('button', { name: 'TOR, hal. 2' })
    expect(button).toHaveTextContent('Lihat hal. 2')
    await user.click(button)

    expect(await screen.findByTitle('Dokumen TOR')).toHaveAttribute('src', 'blob:dokumen#page=2')
    expect(screen.getByTitle('Dokumen TOR')).toHaveAttribute('data-kutipan', 'Berdasarkan Peraturan Menteri')

    // Bukti yang sama diklik lagi: penampil diminta kembali ke halamannya (dan memunculkan sorotan lagi).
    await user.click(within(await row('B.3')).getByRole('button', { name: 'TOR, hal. 2' }))
    expect(screen.getByTitle('Dokumen TOR')).toHaveAttribute('data-lompat', '2')
    expect(screen.getByTitle('Dokumen TOR')).toHaveAttribute('data-label', '')  // bukti tanpa nama bagian
  })

  it('sends the label of a piece of evidence so the quote is looked for after it', async () => {
    const user = userEvent.setup()
    const base = reviewResult()
    const labelled = (items: ResultItem[] = []) => items.map((item) => (
      item.item_id === 'i3' ? { ...item, evidence: [{ source: 'tor' as const, section: 'Unit Eselon I/II', page: 1, quote: '[MASKED DATA]' }] } : item))
    open({ ...base, hasil_ai: { ...base.hasil_ai!, items: labelled(base.hasil_ai!.items) }, hasil_final: { ...base.hasil_final, items: labelled(base.hasil_final.items) } })

    await user.click(within(await row('B.3')).getByRole('button', { name: 'TOR, hal. 1' }))

    expect(await screen.findByTitle('Dokumen TOR')).toHaveAttribute('data-label', 'Unit Eselon I/II')
    expect(screen.getByTitle('Dokumen TOR')).toHaveAttribute('data-kutipan', '[MASKED DATA]')
  })

  describe('reference documents', () => {
    const RENSTRA = '/api/v1/reference-documents/doc-renstra/file'
    function quoting(): ReviewResult {
      const base = reviewResult()
      const quoted = (items: ResultItem[] = []) => items.map((item) => (item.item_id === 'i3' ? { ...item, evidence: [{
        source: 'reference_document' as const, document_id: 'doc-renstra', section: 'Renstra 2025-2029 — 6. Penyiaran', page: 43,
        quote: 'Disrupsi digital.' }] } : item))
      return { ...base, hasil_ai: { ...base.hasil_ai!, items: quoted(base.hasil_ai!.items) }, hasil_final: { ...base.hasil_final, items: quoted(base.hasil_final.items) } }
    }

    it('opens a quote from a reference document beside the items and keeps the document as a third tab', async () => {
      const user = userEvent.setup()
      open(quoting())

      await user.click(within(await row('B.3')).getByRole('button', { name: 'Renstra 2025-2029, hal. 43' }))

      const viewer = await screen.findByTitle('Dokumen Renstra 2025-2029')
      expect(viewer).toHaveAttribute('src', 'blob:dokumen#page=43')
      expect(viewer).toHaveAttribute('data-kutipan', 'Disrupsi digital.')
      expect(viewer).toHaveAttribute('data-label', '')  // the TOR section label is not looked for in a reference document
      expect(screen.getByRole('button', { name: 'Renstra 2025-2029' })).toHaveAttribute('aria-pressed', 'true')

      await user.click(screen.getByRole('button', { name: 'TOR' }))
      expect(await screen.findByTitle('Dokumen TOR')).toBeInTheDocument()
      await user.click(screen.getByRole('button', { name: 'Renstra 2025-2029' }))
      expect(await screen.findByTitle('Dokumen Renstra 2025-2029')).toBeInTheDocument()
      expect(vi.mocked(apiClient.get).mock.calls.filter(([url]) => url === RENSTRA)).toHaveLength(1)  // downloaded once
    })

    it('offers a reference document that is not a PDF for download', async () => {
      const user = userEvent.setup()
      open(quoting())
      const original = vi.mocked(apiClient.get).getMockImplementation()!
      vi.mocked(apiClient.get).mockImplementation(async (...args: Parameters<typeof apiClient.get>) => (args[0] === RENSTRA
        ? { data: new Blob(['PK']), headers: { 'content-type': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                                                'content-disposition': "attachment; filename=\"Renstra.docx\"; filename*=UTF-8''Renstra%202025.docx" } }
        : original(...args)))

      await user.click(within(await row('B.3')).getByRole('button', { name: 'Renstra 2025-2029, hal. 43' }))

      const link = await screen.findByRole('link', { name: 'Unduh Renstra 2025.docx' })
      expect(link).toHaveAttribute('download', 'Renstra 2025.docx')
      expect(link).toHaveAttribute('href', 'blob:dokumen')
      expect(screen.queryByTitle('Dokumen Renstra 2025-2029')).not.toBeInTheDocument()
    })

    it('opens a reference the category search found, from the table layout too', async () => {
      const user = userEvent.setup()
      const result = reviewResult()
      result.hasil_ai!.screening_2 = {
        ...result.hasil_ai!.screening_2!,
        references: [{ code: 'R1', category: 'K1', title: 'PKPN 2027', section: 'Bab I', pages: [7], document_id: 'doc-pkpn',
                       text: 'Bab I\nPrioritas nasional.', cited: false }],
      }
      open(result, 'siap_diverifikasi', 'tabel')

      await user.click(await screen.findByText('Dokumen acuan yang ditemukan (1)'))
      await user.click(screen.getByRole('button', { name: 'PKPN 2027, hal. 7' }))

      const viewer = await screen.findByTitle('Dokumen PKPN 2027')  // the table switches to the list with the document
      expect(viewer).toHaveAttribute('src', 'blob:dokumen#page=7')
      expect(viewer).toHaveAttribute('data-kutipan', 'Prioritas nasional.')
      expect(apiClient.get).toHaveBeenCalledWith('/api/v1/reference-documents/doc-pkpn/file', expect.anything())
    })
  })

  it('lists the categories the AI checked in order, with the reason of each', async () => {
    const result = reviewResult()
    result.hasil_ai!.screening_2 = {
      ...result.hasil_ai!.screening_2!, recommended_category: 'K3',
      checked: [{ code: 'K1', display_code: 'K1', lolos: false, alasan: 'Bukan RO wajib.' },
                { code: 'K2', display_code: 'K2', lolos: false, alasan: 'Bukan prioritas Menteri.' },
                { code: 'K3', display_code: 'K3', lolos: true, alasan: 'Layanan dukungan manajemen.' }],
      explanation: 'Layanan dukungan manajemen.',
    }
    open(result)

    const list = await screen.findByRole('list', { name: 'Kategori yang diperiksa AI' })
    expect(within(list).getAllByRole('listitem').map((li) => li.textContent)).toEqual([
      'K1 ✘ Bukan RO wajib.', 'K2 ✘ Bukan prioritas Menteri.', 'K3 ✔ Layanan dukungan manajemen.'])
    expect(screen.getAllByText(/Layanan dukungan manajemen\./)).toHaveLength(1)  // alasan tidak diulang
  })

  it('shows every reference the category search sent to the model, folded, with its category number', async () => {
    const user = userEvent.setup()
    const result = reviewResult()
    result.hasil_ai!.screening_2 = {
      ...result.hasil_ai!.screening_2!,
      references: [{ code: 'R1', category: 'K1', title: 'PKPN 2027', section: 'Bab I', pages: [7], score: 0.71, text: 'Prioritas nasional.', cited: false },
                   { code: 'R2', category: 'K2', title: 'Direktif Menteri', text: 'Prioritas Menteri.', cited: false }],
    }
    open(result)

    const summary = await screen.findByText('Dokumen acuan yang ditemukan (2)')
    await user.click(summary)
    const details = summary.closest('details') as HTMLElement
    expect(within(details).getByText(/R1 · PKPN 2027/)).toHaveTextContent('K1 · R1 · PKPN 2027 — Bab I · hal. 7 · skor 0.71')
    expect(within(details).getByText(/R2 · Direktif Menteri/)).toHaveTextContent(/^K2 · R2 · Direktif Menteri$/)
    expect(within(details).getByText('Prioritas nasional.').tagName).toBe('Q')
  })

  it('drops a final category that is set back to the saved one', async () => {
    const user = userEvent.setup()
    open()
    await user.selectOptions(await screen.findByLabelText('Kategori final'), 'K3')
    expect(screen.getByRole('button', { name: 'Simpan draf' })).toBeEnabled()

    await user.selectOptions(screen.getByLabelText('Kategori final'), 'K2')
    expect(screen.getByRole('button', { name: 'Simpan draf' })).toBeDisabled()
  })

  it('saves a changed final category on its own', async () => {
    vi.mocked(apiClient.patch).mockResolvedValue({ data: reviewResult() })
    const user = userEvent.setup()
    open()
    await user.selectOptions(await screen.findByLabelText('Kategori final'), 'K3')
    await user.click(screen.getByRole('button', { name: 'Simpan draf' }))

    expect(apiClient.patch).toHaveBeenCalledWith(PATCH_URL, { expected_revision: 3, final_category: 'K3' })
  })

  it('saves a note for the final category, and writing the saved note back is no change', async () => {
    vi.mocked(apiClient.patch).mockReturnValue(new Promise(() => {}))
    const user = userEvent.setup()
    const noted = reviewResult()
    noted.hasil_final = { ...noted.hasil_final, category_note: 'Lama' }
    open(noted)
    const note = await screen.findByLabelText('Catatan kategori')
    expect(note).toHaveValue('Lama')

    await user.type(note, ' sekali')
    expect(screen.getByRole('button', { name: 'Simpan draf' })).toBeEnabled()
    await user.clear(note)
    await user.type(note, 'Lama')  // kembali sama dengan yang tersimpan: bukan perubahan
    expect(screen.getByRole('button', { name: 'Simpan draf' })).toBeDisabled()

    await user.clear(note)
    await user.type(note, 'Ciri K3 terbukti di Latar Belakang')
    expect(screen.getByText('1 perubahan belum disimpan. Simpan draf terlebih dahulu.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Simpan draf' }))
    expect(apiClient.patch).toHaveBeenCalledWith(PATCH_URL, { expected_revision: 3, category_note: 'Ciri K3 terbukti di Latar Belakang' })
  })

  it('clears the pending changes after a successful save and shows the new revision', async () => {
    const saved = reviewResult()
    saved.hasil_final = { ...saved.hasil_final, revision: 4 }
    vi.mocked(apiClient.patch).mockResolvedValue({ data: saved })
    const user = userEvent.setup()
    open()
    await user.selectOptions(await screen.findByLabelText('Kategori final'), 'K3')
    await user.click(screen.getByRole('button', { name: 'Simpan draf' }))

    expect(await screen.findByText('Revisi 4')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Simpan draf' })).toBeDisabled()
  })

  it('keeps the unsaved text when someone else saved first', async () => {
    vi.mocked(apiClient.patch).mockRejectedValue({ response: { status: 409, data: { detail: 'Revisi tidak cocok' } } })
    const user = userEvent.setup()
    open()
    const item = await row('B.5')
    await user.click(within(choice(item, 'B.5')).getByRole('button', { name: /^Sesuai/ }))
    await user.type(note(item, 'B.5'), 'Rasio sudah dikoreksi')
    await user.click(screen.getByRole('button', { name: 'Simpan draf' }))

    expect(await screen.findByText(/Hasil sudah diubah pengguna lain/)).toBeInTheDocument()
    expect(note(await row('B.5'), 'B.5')).toHaveValue('Rasio sudah dikoreksi')
  })

  it('says when the AI recommendation was moved away from an inactive category', async () => {
    const base = reviewResult()
    open(reviewResult({
      hasil_ai: { ...base.hasil_ai, screening_2: {
        ...base.hasil_ai!.screening_2, recommended_category: 'K4', ai_recommended_category: 'K3',
        redirect_reason: 'K3 sedang nonaktif; dialihkan ke K4',
      } },
    }), 'siap_diverifikasi', 'tabel')
    const block = await screen.findByRole('region', { name: 'Kategori' })
    const recommendation = within(block).getAllByRole('cell')[1]

    expect(recommendation).toHaveTextContent('K4 – RO Non-Strategis')
    expect(recommendation).toHaveTextContent('AI memilih K3 – RO Strategis/Diskresioner, tetapi kategori itu nonaktif saat reviu dimulai, jadi dialihkan ke K4 – RO Non-Strategis.')
  })

  it('shows the category as a table: claimed, AI recommendation with its note, and the final category and note of ROCAN', async () => {
    open(reviewResult(), 'siap_diverifikasi', 'tabel')
    const block = within(await screen.findByRole('region', { name: 'Kategori' }))
    expect(block.getAllByRole('columnheader').map((cell) => cell.textContent)).toEqual(['Kategori Pengajuan', 'AI', 'Catatan AI', 'Kategori Final', 'Catatan Verifikator'])
    const [claimed, ai, note, verifier, verifierNote] = block.getAllByRole('cell')
    expect(claimed).toHaveTextContent('K2')
    expect(ai).toHaveTextContent('K3')
    expect(note).toHaveTextContent('Tidak ditemukan dasar prioritas.')
    expect(within(verifier).getByLabelText('Kategori final')).toBeInTheDocument()
    expect(within(verifierNote).getByLabelText('Catatan kategori')).toBeInTheDocument()
    expect(block.queryByText(/AI memilih/)).not.toBeInTheDocument()
  })

  it('names the assessment columns of the table after the verifier', async () => {
    open(reviewResult(), 'siap_diverifikasi', 'tabel')
    const box = within(await screen.findByRole('region', { name: 'Checklist' }))
    expect(box.getByRole('columnheader', { name: 'Penilaian Verifikator' })).toBeInTheDocument()
    expect(box.getByRole('columnheader', { name: 'Catatan Verifikator' })).toBeInTheDocument()
    expect(box.queryByRole('columnheader', { name: /ROCAN/ })).not.toBeInTheDocument()
  })

  it('puts the checklist table in its own box in the table view', async () => {
    open(reviewResult(), 'siap_diverifikasi', 'tabel')
    const box = within(await screen.findByRole('region', { name: 'Checklist' }))
    expect(await box.findByRole('cell', { name: 'B.3' })).toBeInTheDocument()
  })

  it('renders a result with no AI output and an item that only has an id', async () => {
    const sparse = reviewResult({ hasil_ai: null })
    sparse.hasil_final = { ...sparse.hasil_final, items: [{ item_id: 'x9' }], final_category: null }
    open(sparse)

    expect(await screen.findByRole('group', { name: 'Penilaian verifikator' })).toBeInTheDocument()
    expect(screen.getAllByRole('group', { name: /^Penilaian verifikator/ }).flatMap((group) => within(group).getAllByRole('button')).every((radio) => radio.getAttribute('aria-pressed') !== 'true')).toBe(true)
    expect(screen.getByLabelText('Kategori final')).toHaveValue('')
  })

  it('lists the items in checklist order (I, II, ...) under their section, not by inspection type', async () => {
    const ordered = reviewResult()
    ordered.hasil_final = { ...ordered.hasil_final, items: [
      { item_id: 'a', display_code: 'I.A.1', section: 'I. Format dan Kelengkapan TOR', inspection_type: 'substance' },
      { item_id: 'b', display_code: 'II.A.1', section: 'II. Substansi', inspection_type: 'format_completeness' },
      { item_id: 'c', display_code: 'II.A.2', section: 'II. Substansi', inspection_type: 'tor_rab_alignment' },
    ] }
    open(ordered)

    await row('I.A.1')
    expect(screen.getAllByRole('heading', { level: 2 }).map((heading) => heading.textContent)).toEqual(
      expect.arrayContaining(['I. Format dan Kelengkapan TOR', 'II. Substansi']))
    const codes = [...document.querySelectorAll('li.butir .kode')].map((node) => node.textContent)
    expect(codes).toEqual(['I.A.1', 'II.A.1', 'II.A.2'])
    expect(screen.queryByRole('heading', { name: 'Substansi' })).not.toBeInTheDocument()
  })

  it('is read-only once the request is no longer waiting for verification', async () => {
    open(reviewResult({ decision: 'selesai_disetujui', finalized_at: '2026-11-06T02:00:00Z', finalization_note: 'Lanjutkan ke penganggaran.' }), 'selesai_disetujui')
    const item = await row('B.4')

    expect(screen.getByText('Catatan finalisasi').nextElementSibling).toHaveTextContent('Lanjutkan ke penganggaran.')
    expect(screen.getByText('Keputusan').nextElementSibling).toHaveTextContent(/^Disetujui/)

    expect(screen.queryByRole('group', { name: /^Penilaian verifikator/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('textbox', { name: /Catatan verifikator/ })).not.toBeInTheDocument()
    expect(within(item).getByText('Satuan tercantum di lampiran.')).toBeInTheDocument()
    expect(within(item).getByText('Sesuai')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Simpan draf' })).not.toBeInTheDocument()
  })

  it('says so when there is no result yet', async () => {
    vi.mocked(apiClient.get).mockImplementation(async (url: string) => {
      if (url.endsWith('/result')) throw { response: { status: 404, data: { detail: 'Hasil review belum tersedia' } } }
      return { data: request({ status: 'dalam_proses' }) }
    })
    renderAt(<VerificationPage />, { user: testUser('rocan'), route: '/pengajuan/r1/verifikasi', path: '/pengajuan/:id/verifikasi' })

    expect(await screen.findByText('Hasil review belum tersedia')).toBeInTheDocument()
  })

  it('reloads the result after a revision conflict and saves against the new revision', async () => {
    const newer = reviewResult()
    newer.hasil_final = { ...newer.hasil_final, revision: 4 }
    vi.mocked(apiClient.patch).mockRejectedValueOnce({ response: { status: 409, data: { detail: 'Revisi tidak cocok' } } })
    vi.mocked(apiClient.patch).mockResolvedValue({ data: newer })
    const user = userEvent.setup()
    open()
    await user.selectOptions(await screen.findByLabelText('Kategori final'), 'K3')
    let results = 0
    const original = vi.mocked(apiClient.get).getMockImplementation()!
    vi.mocked(apiClient.get).mockImplementation(async (url: string) => {
      if (url.endsWith('/result')) { results += 1; return { data: newer } }
      return original(url)
    })

    await user.click(screen.getByRole('button', { name: 'Simpan draf' }))
    expect(await screen.findByText('Revisi 4')).toBeInTheDocument()
    expect(results).toBe(1)
    await user.click(screen.getByRole('button', { name: 'Simpan draf' }))

    expect(apiClient.patch).toHaveBeenLastCalledWith(PATCH_URL, { expected_revision: 4, final_category: 'K3' })
  })

  it('explains that the request was finalised by someone else instead of asking to save again', async () => {
    vi.mocked(apiClient.patch).mockRejectedValue({ response: { status: 409, data: { detail: 'Hasil hanya dapat diubah saat siap diverifikasi' } } })
    const user = userEvent.setup()
    open()
    await user.selectOptions(await screen.findByLabelText('Kategori final'), 'K3')
    const original = vi.mocked(apiClient.get).getMockImplementation()!
    vi.mocked(apiClient.get).mockImplementation(async (url: string) => {
      if (url === '/api/v1/review-requests/r1') return { data: request({ status: 'selesai_disetujui' }) }
      return original(url)
    })

    await user.click(screen.getByRole('button', { name: 'Simpan draf' }))

    expect(await screen.findByText('Hasil hanya dapat diubah saat siap diverifikasi')).toBeInTheDocument()
    await vi.waitFor(() => expect(screen.queryByRole('button', { name: 'Simpan draf' })).not.toBeInTheDocument())
    expect(screen.queryByText(/simpan ulang/)).not.toBeInTheDocument()
  })

  it('asks before leaving the page with unsaved changes and stays when cancelled', async () => {
    const user = userEvent.setup()
    open()
    await user.selectOptions(await screen.findByLabelText('Kategori final'), 'K3')

    await user.click(screen.getByRole('link', { name: 'Pengajuan' }))
    const dialog = await answerConfirm(user, 'Batal')

    expect(dialog).toHaveTextContent('Perubahan yang belum disimpan akan hilang.')
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Verifikasi hasil reviu' })).toBeInTheDocument()
  })

  it('leaves with unsaved changes once the user confirms', async () => {
    const user = userEvent.setup()
    open()
    await user.selectOptions(await screen.findByLabelText('Kategori final'), 'K3')

    await user.click(screen.getByRole('link', { name: 'Pengajuan' }))
    await answerConfirm(user, 'Tinggalkan')

    expect(await screen.findByTestId('lokasi')).toHaveTextContent('/pengajuan')
    // Perubahan yang ditinggalkan dibuang, termasuk cadangannya di tab ini.
    expect(Object.keys(sessionStorage).filter((key) => key.startsWith('verifikasi:r1:'))).toEqual([])
  })

  it('leaves without asking when nothing is unsaved', async () => {
    const user = userEvent.setup()
    open()
    await row('B.3')

    await user.click(screen.getByRole('link', { name: 'Pengajuan' }))

    expect(await screen.findByTestId('lokasi')).toHaveTextContent('/pengajuan')
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
  })

  describe('finalisation', () => {
    const FINALIZE_URL = '/api/v1/review-requests/r1/finalize'

    it('will not finalise while changes are unsaved', async () => {
      const user = userEvent.setup()
      open()
      const finalise = await screen.findByRole('button', { name: 'Finalisasi' })
      expect(finalise).toBeEnabled()

      await user.selectOptions(screen.getByLabelText('Kategori final'), 'K3')

      expect(finalise).toBeDisabled()
      expect(screen.getByText(/Simpan draf terlebih dahulu./)).toBeInTheDocument()
    })

    it('sends the decision and note once, after the final confirmation', async () => {
      vi.mocked(apiClient.post).mockReturnValue(new Promise(() => {}))
      const user = userEvent.setup()
      open(assessed('i3', 'i5'))
      await user.click(await screen.findByRole('button', { name: 'Finalisasi' }))
      const panel = screen.getByRole('dialog', { name: 'Finalisasi' })
      expect(panel.tagName).toBe('DIALOG')
      expect(panel).toHaveAttribute('open')
      // Kategori tidak dipilih lagi: yang dipakai kategori final dari bagian Kategori.
      expect(within(panel).queryByRole('combobox')).not.toBeInTheDocument()
      expect(within(panel).getByText('Kategori final').nextElementSibling).toHaveTextContent(/^K2/)
      const approve = within(panel).getByRole('button', { name: 'Disetujui' })
      await user.click(approve)
      expect(approve).toHaveAttribute('aria-pressed', 'true')
      expect(within(panel).getByRole('button', { name: 'Perlu revisi' })).toHaveAttribute('aria-pressed', 'false')
      await user.type(within(panel).getByLabelText('Catatan finalisasi'), 'Lanjutkan')
      await user.click(within(panel).getByRole('button', { name: 'Finalisasi hasil' }))

      // Konfirmasi terakhir sebelum dikirim.
      expect(apiClient.post).not.toHaveBeenCalled()
      const sure = screen.getByRole('alertdialog', { name: 'Finalisasi hasil reviu?' })
      expect(sure).toHaveTextContent(/Keputusan Disetujui dengan kategori final K2/)
      await user.dblClick(within(sure).getByRole('button', { name: 'Ya, finalisasi' }))

      expect(apiClient.post).toHaveBeenCalledTimes(1)
      expect(apiClient.post).toHaveBeenCalledWith(FINALIZE_URL, { decision: 'selesai_disetujui', note: 'Lanjutkan' })
    })

    it('does not send without a finalisation note', async () => {
      const user = userEvent.setup()
      open(assessed('i3', 'i5'))
      await user.click(await screen.findByRole('button', { name: 'Finalisasi' }))
      const panel = screen.getByRole('dialog', { name: 'Finalisasi' })
      await user.click(within(panel).getByRole('button', { name: 'Disetujui' }))
      await user.type(within(panel).getByLabelText('Catatan finalisasi'), '   ')
      await user.click(within(panel).getByRole('button', { name: 'Finalisasi hasil' }))

      expect(within(panel).getByText('Tulis catatan finalisasi terlebih dahulu.')).toBeInTheDocument()
      expect(within(panel).getByLabelText('Catatan finalisasi')).toHaveAttribute('aria-invalid', 'true')
      expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
      expect(apiClient.post).not.toHaveBeenCalled()
    })

    it('sends the note when one is written, then returns to the request', async () => {
      vi.mocked(apiClient.post).mockResolvedValue({ data: reviewResult({ decision: 'selesai_revisi' }) })
      const user = userEvent.setup()
      open(assessed('i3', 'i5'))
      await user.click(await screen.findByRole('button', { name: 'Finalisasi' }))
      const panel = screen.getByRole('dialog', { name: 'Finalisasi' })
      await user.click(within(panel).getByRole('button', { name: 'Perlu revisi' }))
      await user.type(within(panel).getByLabelText('Catatan finalisasi'), 'Lengkapi satuan keluaran')
      await user.click(within(panel).getByRole('button', { name: 'Finalisasi hasil' }))
      await user.click(screen.getByRole('button', { name: 'Ya, finalisasi' }))

      expect(apiClient.post).toHaveBeenCalledWith(FINALIZE_URL, { decision: 'selesai_revisi', note: 'Lengkapi satuan keluaran' })
      expect(await screen.findByTestId('lokasi')).toHaveTextContent('/pengajuan/r1')
    })

    it('asks for a final category first when none is set', async () => {
      const user = userEvent.setup()
      const none = assessed('i3', 'i5')
      none.hasil_final = { ...none.hasil_final, final_category: null }
      open(none)
      await user.click(await screen.findByRole('button', { name: 'Finalisasi' }))
      const panel = screen.getByRole('dialog', { name: 'Finalisasi' })

      expect(within(panel).getByText('Belum ditetapkan')).toBeInTheDocument()
      expect(within(panel).getByRole('alert')).toHaveTextContent('Tetapkan kategori final di bagian Kategori')
      expect(within(panel).getByRole('button', { name: 'Finalisasi hasil' })).toBeDisabled()
    })

    it('does not send without a decision', async () => {
      const user = userEvent.setup()
      open(assessed('i3', 'i5'))
      await user.click(await screen.findByRole('button', { name: 'Finalisasi' }))
      await user.click(screen.getByRole('button', { name: 'Finalisasi hasil' }))

      expect(screen.getByText('Pilih keputusan terlebih dahulu.')).toBeInTheDocument()
      expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
      expect(apiClient.post).not.toHaveBeenCalled()
    })

    it('does not send when the final confirmation is cancelled', async () => {
      const user = userEvent.setup()
      open(assessed('i3', 'i5'))
      await user.click(await screen.findByRole('button', { name: 'Finalisasi' }))
      await user.click(screen.getByRole('button', { name: 'Perlu revisi' }))
      await user.type(screen.getByLabelText('Catatan finalisasi'), 'Perbaiki RAB')
      await user.click(screen.getByRole('button', { name: 'Finalisasi hasil' }))
      await user.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Batal' }))

      expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
      expect(screen.getByRole('dialog', { name: 'Finalisasi' })).toHaveAttribute('open')
      expect(apiClient.post).not.toHaveBeenCalled()
    })

    it('shows the backend message when finalising is rejected', async () => {
      vi.mocked(apiClient.post).mockRejectedValue({ response: { status: 409, data: { detail: 'Pengajuan tidak berstatus siap diverifikasi' } } })
      const user = userEvent.setup()
      open(assessed('i3', 'i5'))
      await user.click(await screen.findByRole('button', { name: 'Finalisasi' }))
      await user.click(screen.getByRole('button', { name: 'Disetujui' }))
      await user.type(screen.getByLabelText('Catatan finalisasi'), 'Lanjutkan')
      await user.click(screen.getByRole('button', { name: 'Finalisasi hasil' }))
      await user.click(screen.getByRole('button', { name: 'Ya, finalisasi' }))

      expect(await screen.findByText('Pengajuan tidak berstatus siap diverifikasi')).toBeInTheDocument()
    })

    it('opens finalisation without asking when the remaining items follow the AI', async () => {
      const user = userEvent.setup()
      open()
      await user.click(await screen.findByRole('button', { name: 'Finalisasi' }))

      expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
      expect(screen.getByRole('dialog', { name: 'Finalisasi' })).toHaveAttribute('open')
    })

    it('will not finalise while an item the AI failed on is unassessed, and says so in a short pop-up', async () => {
      vi.useFakeTimers({ shouldAdvanceTime: true })
      try {
        const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
        const failed = assessed('i3', 'i5')
        failed.hasil_final.items[2] = { ...failed.hasil_final.items[2], status: 'Terjadi Kesalahan pada proses', checked: false }
        open(failed)
        const message = 'Item yang gagal dinilai AI wajib dinilai sebelum finalisasi: B.5.'

        const finalise = await screen.findByRole('button', { name: 'Finalisasi' })
        expect(finalise).toHaveAttribute('aria-disabled', 'true')
        expect(screen.getByText(message).closest('.toast')).toBeInTheDocument()  // pop-up, bukan pesan tetap

        await act(() => vi.advanceTimersByTimeAsync(5000))  // hilang sendiri, tidak menetap
        await act(() => vi.advanceTimersByTimeAsync(300))  // animasi keluar
        expect(screen.queryByText(message)).not.toBeInTheDocument()

        await user.click(finalise)  // menekan Finalisasi memunculkan pengingatnya lagi, panel tidak terbuka
        expect(screen.getByText(message)).toBeInTheDocument()
        expect(screen.queryByRole('dialog', { name: 'Finalisasi' })).not.toBeInTheDocument()
      } finally {
        vi.useRealTimers()
      }
    })

    it('opens finalisation straight away when every item is assessed', async () => {
      const user = userEvent.setup()
      open(assessed('i3', 'i5'))
      await user.click(await screen.findByRole('button', { name: 'Finalisasi' }))

      expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
      expect(screen.getByRole('dialog', { name: 'Finalisasi' })).toHaveAttribute('open')
    })

    it('offers no finalisation once the request is finalised', async () => {
      open(reviewResult({ decision: 'selesai_disetujui' }), 'selesai_disetujui')
      await row('B.3')
      expect(screen.queryByRole('button', { name: 'Finalisasi' })).not.toBeInTheDocument()
    })
  })
})
