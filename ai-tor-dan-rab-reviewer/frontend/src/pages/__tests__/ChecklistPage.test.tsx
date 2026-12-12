import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../../api/client'
import type { ChecklistItemsView, ReferenceTypeOption, TableItem } from '../../api/checklistItems'
import { answerConfirm, renderAt, testUser } from '../../test-utils'
import ChecklistPage from '../ChecklistPage'

vi.mock('../../api/client')

function item(code: string, extra: Partial<TableItem> = {}): TableItem {
  return {
    item_id: `id-${code}`, display_code: code, section: 'II. Kualitas program', inspection_type: 'substance', method: 'llm_rag',
    executor: 'app', applies_to: 'tor', criterion: `Apakah ${code} terpenuhi?`, pass_criteria: `Terdapat ${code}`, instructions: null,
    source: 'Kepmen', parent_item_id: null, evidence_requirements: {}, builtin: false, enabled: true, screening: 1, ...extra,
  }
}

const BUILTIN = item('I.A.1', { inspection_type: 'format_completeness', method: 'rule', executor: 'team1_lapis_a', builtin: true, section: 'I. Format TOR' })

function view(items: TableItem[] = [BUILTIN, item('II.A.1'), item('II.B.1', { applies_to: 'rab' })], extra: Partial<ChecklistItemsView> = {}): ChecklistItemsView {
  return { checklist_id: 'c1', is_active: true, missing: [], items, ...extra }
}

const SECTIONS = [{ key: 'dasar_hukum', label: 'Dasar Hukum' }, { key: 'biaya', label: 'Biaya yang Diperlukan' }]
const REFERENCE_TYPES = [{ key: 'pmk', label: 'Peraturan Menteri Keuangan' }, { key: 'renstra', label: 'Rencana Strategis' }]

function open(data: ChecklistItemsView = view(), referenceTypes: ReferenceTypeOption[] = REFERENCE_TYPES) {
  vi.mocked(apiClient.get).mockImplementation(async (url: string) => ({
    data: url === '/api/v1/checklist/items/tor-sections' ? SECTIONS : url === '/api/v1/checklist/items/reference-types' ? referenceTypes : data,
  }))
  return renderAt(<ChecklistPage />, { user: testUser('rocan') })
}

const codes = () => screen.getAllByRole('row').slice(1).map((row) => within(row).getAllByRole('cell')[0].textContent)
const row = (code: string) => screen.getByRole('cell', { name: code }).closest('tr')!

describe('ChecklistPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    for (const method of ['post', 'put', 'patch'] as const) vi.mocked(apiClient[method]).mockResolvedValue({ data: view() })
  })

  it('lists every item of the checklist in force as a table', async () => {
    open()
    expect(await screen.findByRole('cell', { name: 'II.A.1' })).toBeInTheDocument()
    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/checklist/items')
    expect(codes()).toEqual(['I.A.1', 'II.A.1', 'II.B.1'])
    expect(within(row('II.B.1')).getByRole('cell', { name: 'RAB' })).toBeInTheDocument()
    expect(screen.getAllByRole('columnheader').map((header) => header.textContent)).toEqual(
      ['Kode', 'Pertanyaan Pemeriksaan', 'Kriteria Lolos', 'Dokumen Diperiksa', 'Jenis Pemeriksaan', 'Status', 'Aksi'])
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
  })

  it('says what is missing while the checklist is not used yet', async () => {
    open(view([item('II.A.1')], { is_active: false, missing: ['belum ada item kategorisasi yang aktif'] }))
    expect(await screen.findByRole('status')).toHaveTextContent('Checklist belum dipakai reviu: belum ada item kategorisasi yang aktif.')
  })

  it('switches an item off after confirmation', async () => {
    const user = userEvent.setup()
    open()
    const row2 = within((await screen.findByRole('cell', { name: 'II.A.1' })).closest('tr')!)

    await user.click(row2.getByRole('switch', { name: 'Aktif: II.A.1' }))
    expect(await screen.findByRole('alertdialog', { name: 'Nonaktifkan item?' })).toHaveTextContent('II.A.1 — Apakah II.A.1 terpenuhi?')
    await answerConfirm(user, 'Nonaktifkan')

    expect(apiClient.patch).toHaveBeenCalledWith('/api/v1/checklist/items/id-II.A.1/status', { enabled: false })
  })

  it('deletes an item made by ROCAN after confirmation but never a built-in check', async () => {
    vi.mocked(apiClient.delete).mockResolvedValue({ data: view([BUILTIN, item('II.B.1', { applies_to: 'rab' })]) })
    const user = userEvent.setup()
    open()
    const own = within((await screen.findByRole('cell', { name: 'II.A.1' })).closest('tr')!)
    expect(within(row('I.A.1')).getByRole('button', { name: 'Hapus I.A.1' })).toBeDisabled()

    await user.click(own.getByRole('button', { name: 'Hapus II.A.1' }))
    expect(await screen.findByRole('alertdialog', { name: 'Hapus item?' })).toHaveTextContent('Apakah II.A.1 terpenuhi?')
    await answerConfirm(user, 'Hapus')

    expect(apiClient.delete).toHaveBeenCalledWith('/api/v1/checklist/items/id-II.A.1')
    await waitFor(() => expect(screen.queryByRole('cell', { name: 'II.A.1' })).not.toBeInTheDocument())
  })

  it('keeps the item on when the confirmation is cancelled', async () => {
    const user = userEvent.setup()
    open()
    await user.click(await screen.findByRole('switch', { name: 'Aktif: II.A.1' }))
    await answerConfirm(user, 'Batal')

    expect(apiClient.patch).not.toHaveBeenCalled()
  })

  it('hides switched-off items by default and shows them on request', async () => {
    const user = userEvent.setup()
    open(view([item('II.A.1'), item('II.B.1', { enabled: false }), item('II.C.1', { enabled: false })]))
    await screen.findByRole('cell', { name: 'II.A.1' })
    expect(codes()).toEqual(['II.A.1'])
    expect(screen.getByLabelText('Status')).toHaveValue('aktif')

    await user.click(screen.getByText('2 item nonaktif disembunyikan.').querySelector('button')!)

    expect(codes()).toEqual(['II.A.1', 'II.B.1', 'II.C.1'])
    expect(screen.queryByText(/disembunyikan/)).not.toBeInTheDocument()
    // Filter yang berubah dari luar panel ikut tampil di isian panel.
    expect(screen.getByLabelText('Status')).toHaveValue('')
    expect(screen.getByRole('button', { name: 'Terapkan' })).toBeDisabled()
  })

  it('switches an item back on without asking', async () => {
    const user = userEvent.setup()
    open(view([item('II.A.1', { enabled: false })]))
    await user.click(await screen.findByRole('button', { name: 'Tampilkan semua' }))
    await user.click(screen.getByRole('switch', { name: 'Aktif: II.A.1' }))

    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
    expect(apiClient.patch).toHaveBeenCalledWith('/api/v1/checklist/items/id-II.A.1/status', { enabled: true })
  })

  it('shows a built-in check read-only: view and switch, edit and delete locked', async () => {
    const user = userEvent.setup()
    open()
    const builtin = within((await screen.findByRole('cell', { name: 'I.A.1' })).closest('tr')!)
    expect(builtin.getByRole('button', { name: 'Ubah I.A.1' })).toBeDisabled()
    expect(builtin.getByRole('button', { name: 'Hapus I.A.1' })).toBeDisabled()
    expect(builtin.getByRole('switch', { name: 'Aktif: I.A.1' })).toBeChecked()

    await user.click(builtin.getByRole('button', { name: 'Lihat I.A.1' }))

    const panel = screen.getByRole('dialog', { name: 'Item I.A.1' })
    expect(within(panel).getByText(/isinya tetap, hanya bisa diaktifkan atau dinonaktifkan/)).toBeInTheDocument()
    expect(within(panel).getByText('Aturan')).toBeInTheDocument()
    expect(within(panel).queryByText(/Tim 1|Tim 2/)).not.toBeInTheDocument()
  })

  it('filters by text, document, type and status', async () => {
    const user = userEvent.setup()
    open(view([BUILTIN, item('II.A.1'), item('II.B.1', { applies_to: 'rab', enabled: false })]))
    await screen.findByRole('cell', { name: 'II.A.1' })
    const apply = () => user.click(screen.getByRole('button', { name: 'Terapkan' }))
    await user.selectOptions(screen.getByLabelText('Status'), '')
    await apply()

    await user.selectOptions(screen.getByLabelText('Dokumen yang diperiksa'), 'rab')
    expect(codes()).toEqual(['I.A.1', 'II.A.1', 'II.B.1'])  // belum diterapkan
    await apply()
    expect(codes()).toEqual(['II.B.1'])
    await user.selectOptions(screen.getByLabelText('Dokumen yang diperiksa'), '')
    await user.selectOptions(screen.getByLabelText('Status'), 'nonaktif')
    await apply()
    expect(codes()).toEqual(['II.B.1'])
    await user.selectOptions(screen.getByLabelText('Status'), '')
    await user.selectOptions(screen.getByLabelText('Jenis pemeriksaan'), 'format_completeness')
    await apply()
    expect(codes()).toEqual(['I.A.1'])
    await user.selectOptions(screen.getByLabelText('Jenis pemeriksaan'), '')
    await user.type(screen.getByLabelText('Cari'), 'format tor{Enter}')
    expect(codes()).toEqual(['I.A.1'])
    await user.type(screen.getByLabelText('Cari'), 'xyz')
    await apply()
    expect(screen.getByText('Tidak ada item yang cocok dengan filter.')).toBeInTheDocument()
  })

  it('shows the items in code order, whatever order they come in', async () => {
    open(view([item('IX.A.1'), item('IV.A.1'), item('II.B.1'), item('I.M.10'), item('V.A.1'), item('III.A.1'), item('I.M.2'), item('II.A.1')]))

    await screen.findByRole('cell', { name: 'IV.A.1' })

    // Bagian dibaca sebagai angka Romawi: V sebelum IX, walau "IX" lebih dulu secara abjad.
    expect(codes()).toEqual(['I.M.2', 'I.M.10', 'II.A.1', 'II.B.1', 'III.A.1', 'IV.A.1', 'V.A.1', 'IX.A.1'])
    expect(screen.getByRole('button', { name: 'Kode' }).closest('th')).toHaveAttribute('aria-sort', 'ascending')
    expect(screen.queryByRole('button', { name: 'Atur urutan' })).not.toBeInTheDocument()
  })

  it('reverses the code order, then returns to it', async () => {
    const user = userEvent.setup()
    open(view([item('I.A.10'), item('I.A.2'), item('II.A.1'), item('I.A.1')]))
    await screen.findByRole('cell', { name: 'I.A.10' })
    const kode = screen.getByRole('button', { name: 'Kode' })

    await user.click(kode)
    expect(codes()).toEqual(['II.A.1', 'I.A.10', 'I.A.2', 'I.A.1'])
    expect(kode.closest('th')).toHaveAttribute('aria-sort', 'descending')
    await user.click(kode)
    expect(codes()).toEqual(['I.A.1', 'I.A.2', 'I.A.10', 'II.A.1'])
    expect(kode.closest('th')).toHaveAttribute('aria-sort', 'ascending')
  })

  it('sorts by another column and keeps code order among equal values', async () => {
    const user = userEvent.setup()
    open(view([item('II.A.1', { applies_to: 'rab' }), item('I.B.1', { applies_to: 'tor' }), item('I.A.1', { applies_to: 'rab' })]))
    await screen.findByRole('cell', { name: 'II.A.1' })

    await user.click(screen.getByRole('button', { name: 'Dokumen Diperiksa' }))

    expect(codes()).toEqual(['I.A.1', 'II.A.1', 'I.B.1'])  // RAB sebelum TOR; sesama RAB urut kode
  })

  it('pages through the rows and lets the page size change', async () => {
    const user = userEvent.setup()
    open(view(Array.from({ length: 23 }, (_, n) => item(`K.${n + 1}`))))
    await screen.findByRole('cell', { name: 'K.1' })
    expect(codes()).toHaveLength(20)

    await user.click(screen.getByRole('button', { name: 'Berikutnya' }))
    expect(codes()).toEqual(['K.21', 'K.22', 'K.23'])
    await user.selectOptions(screen.getByLabelText('Baris per halaman'), '50')
    expect(codes()).toHaveLength(23)
  })

  describe('for Satuan Kerja (read only)', () => {
    const readOnlyView = () => view([item('I.A.1', { builtin: true, method: 'rule', section: 'I. Format TOR' }), item('II.A.1', { instructions: 'Periksa tabel', source: 'Kepmen' })])
    function openAsSatker() {
      vi.mocked(apiClient.get).mockImplementation(async (url: string) => ({
        data: url === '/api/v1/checklist/items/tor-sections' ? SECTIONS : url === '/api/v1/checklist/items/reference-types' ? REFERENCE_TYPES : readOnlyView(),
      }))
      return renderAt(<ChecklistPage />, { user: testUser('satker') })
    }

    it('shows the items and lets the item be opened, with no way to change anything', async () => {
      const user = userEvent.setup()
      openAsSatker()
      expect(await screen.findByRole('cell', { name: 'II.A.1' })).toBeInTheDocument()

      expect(screen.getByText(/hanya untuk dibaca/)).toBeInTheDocument()
      for (const name of ['Tambah item', 'Atur urutan', /^Ubah /, /^Hapus /]) expect(screen.queryByRole('button', { name })).not.toBeInTheDocument()
      expect(screen.queryByRole('switch')).not.toBeInTheDocument()
      expect(screen.getAllByRole('columnheader').map((header) => header.textContent)).toEqual(
        ['Kode', 'Pertanyaan Pemeriksaan', 'Kriteria Lolos', 'Dokumen Diperiksa', 'Jenis Pemeriksaan', 'Rincian'])

      await user.click(screen.getByRole('button', { name: 'Lihat II.A.1' }))
      const panel = within(screen.getByRole('dialog', { name: 'Item II.A.1' }))
      expect(panel.getByText('Apakah II.A.1 terpenuhi?')).toBeInTheDocument()
      expect(panel.queryByText('Status')).not.toBeInTheDocument()
    })

    it('does not offer the status filter or explain how to switch a built-in check', async () => {
      const user = userEvent.setup()
      openAsSatker()
      await screen.findByRole('cell', { name: 'I.A.1' })
      await user.click(screen.getByText('Filter pencarian checklist'))
      expect(screen.queryByLabelText('Status')).not.toBeInTheDocument()

      await user.click(screen.getByRole('button', { name: 'Lihat I.A.1' }))
      expect(screen.queryByText(/hanya bisa diaktifkan atau dinonaktifkan/)).not.toBeInTheDocument()
    })

    it('never sends a change request', async () => {
      const user = userEvent.setup()
      openAsSatker()
      await user.click(await screen.findByRole('button', { name: 'Lihat II.A.1' }))

      expect(apiClient.post).not.toHaveBeenCalled()
      expect(apiClient.put).not.toHaveBeenCalled()
      expect(apiClient.patch).not.toHaveBeenCalled()
      expect(apiClient.delete).not.toHaveBeenCalled()
    })
  })

  // Mengisi formulir dengan mengetik butuh waktu; batas bawaan 5 detik terlampaui saat seluruh suite berjalan paralel.
  describe('adding and editing', { timeout: 20_000 }, () => {
    type Panel = ReturnType<typeof within>
    const openForm = async (user: ReturnType<typeof userEvent.setup>, name = 'Tambah item'): Promise<Panel> => {
      await user.click(await screen.findByRole('button', { name }))
      return within(screen.getByRole('dialog', { name }))
    }
    /** Buka dropdown pilihan ganda, centang pilihan, lalu tutup lagi. */
    const choose = async (user: ReturnType<typeof userEvent.setup>, panel: Panel, field: string, ...options: (string | RegExp)[]) => {
      await user.click(panel.getByRole('button', { name: field }))
      for (const option of options) await user.click(await panel.findByRole('checkbox', { name: option }))
      await user.click(panel.getByRole('button', { name: field }))
    }
    const fill = async (user: ReturnType<typeof userEvent.setup>, panel: Panel, extra: { rubric?: boolean; code?: string } = {}) => {
      await user.type(panel.getByLabelText('Kode butir'), extra.code ?? 'II.C.1')
      await user.type(panel.getByLabelText('Kelompok checklist'), 'II. Kualitas program')
      await user.type(panel.getByLabelText('Pertanyaan pemeriksaan'), 'Apakah SMART?')
      if (extra.rubric !== false) await user.type(panel.getByLabelText('Kriteria lolos'), 'Ada indikator terukur.')
    }

    it('asks for the required fields before sending a new item', async () => {
      const user = userEvent.setup()
      open()
      const panel = await openForm(user)
      await user.click(panel.getByRole('button', { name: 'Simpan' }))

      expect(await panel.findByText('Kode butir wajib diisi.')).toBeInTheDocument()
      expect(panel.getByText('Kelompok checklist wajib diisi.')).toBeInTheDocument()
      expect(panel.getByText('Pilih cara memeriksa.')).toBeInTheDocument()
      expect(panel.getByText('Pilih dokumen yang diperiksa.')).toBeInTheDocument()
      expect(panel.getByText('Pertanyaan pemeriksaan wajib diisi.')).toBeInTheDocument()
      expect(panel.getByText('Kriteria lolos wajib diisi.')).toBeInTheDocument()
      expect(panel.getByText('Pilih minimal satu bagian TOR.')).toBeInTheDocument()
      expect(apiClient.post).not.toHaveBeenCalled()
    })

    it('turns the code red as soon as it is already used and will not save it', async () => {
      const user = userEvent.setup()
      open()
      const panel = await openForm(user)
      await fill(user, panel, { code: 'ii.a.1' })

      const code = panel.getByLabelText('Kode butir')
      expect(code).toHaveAttribute('aria-invalid', 'true')
      expect(code).toHaveAccessibleDescription('Kode II.A.1 sudah dipakai item lain. Gunakan kode lain.')
      expect(panel.getByRole('alert')).toHaveTextContent('Kode II.A.1 sudah dipakai item lain. Gunakan kode lain.')
      expect(panel.getByRole('button', { name: 'Simpan' })).toBeDisabled()

      await user.clear(code)
      await user.type(code, 'II.C.1')
      expect(code).toHaveAttribute('aria-invalid', 'false')
      expect(panel.queryByText(/sudah dipakai/)).not.toBeInTheDocument()
      expect(panel.getByRole('button', { name: 'Simpan' })).toBeEnabled()
    })

    it('warns about a code that only looks like one in use but still saves it', async () => {
      const user = userEvent.setup()
      open()
      const panel = await openForm(user)
      await fill(user, panel, { code: 'I.A.I' })
      await user.selectOptions(panel.getByLabelText('Cara memeriksa'), 'llm')
      await user.selectOptions(panel.getByLabelText('Dokumen yang diperiksa'), 'rab')

      const code = panel.getByLabelText('Kode butir')
      expect(code).toHaveAttribute('data-peringatan', 'true')
      expect(code).toHaveAttribute('aria-invalid', 'false')
      expect(panel.getByRole('status')).toHaveTextContent('Kode I.A.I mirip dengan I.A.1 yang sudah ada.')
      await user.click(panel.getByRole('button', { name: 'Simpan' }))
      expect(apiClient.post).toHaveBeenCalledWith('/api/v1/checklist/items', expect.objectContaining({ display_code: 'I.A.I' }))
    })

    it('lets an item keep its own code when it is edited', async () => {
      const user = userEvent.setup()
      open()
      const panel = await openForm(user, 'Ubah II.A.1')

      expect(panel.getByLabelText('Kode butir')).toHaveAttribute('aria-invalid', 'false')
      expect(panel.queryByText(/sudah dipakai|mirip dengan/)).not.toBeInTheDocument()
    })

    it('has only the fields that matter and names them for what they do', async () => {
      const user = userEvent.setup()
      open()
      const panel = await openForm(user)

      for (const name of ['Kode butir', 'Kelompok checklist', 'Pertanyaan pemeriksaan', 'Kriteria lolos', 'Dokumen yang diperiksa', 'Cara memeriksa']) {
        expect(panel.getByLabelText(name)).toBeInTheDocument()
      }
      expect(panel.getByRole('button', { name: 'Bagian yang diperiksa' })).toBeInTheDocument()
      for (const removed of ['Jenis pemeriksaan', 'Petunjuk pemeriksaan', /Sumber aturan/, 'Jenis dokumen acuan']) {
        expect(panel.queryByLabelText(removed)).not.toBeInTheDocument()
      }
    })

    it('sends a new item with several TOR sections chosen from one dropdown', async () => {
      const user = userEvent.setup()
      open()
      const panel = await openForm(user)
      expect(panel.getAllByRole('option', { name: /AI/ }).map((o: HTMLElement) => o.textContent)).toEqual(['AI dengan data acuan', 'AI dari TOR/RAB saja'])
      // Kategorisasi dikelola di halaman Kategori.
      expect(panel.queryByRole('option', { name: 'Kategorisasi' })).not.toBeInTheDocument()

      await fill(user, panel)
      await user.selectOptions(panel.getByLabelText('Cara memeriksa'), 'llm')
      await user.selectOptions(panel.getByLabelText('Dokumen yang diperiksa'), 'tor_rab')
      await choose(user, panel, 'Bagian yang diperiksa', 'Dasar Hukum', 'Biaya yang Diperlukan')
      expect(within(panel.getByRole('list', { name: 'Bagian yang diperiksa' })).getAllByRole('listitem').map((li: HTMLElement) => li.textContent)).toEqual(
        ['Dasar Hukum\u00d7', 'Biaya yang Diperlukan\u00d7'])
      await user.click(panel.getByRole('button', { name: 'Simpan' }))

      expect(apiClient.post).toHaveBeenCalledWith('/api/v1/checklist/items', {
        display_code: 'II.C.1', section: 'II. Kualitas program', method: 'llm', applies_to: 'tor_rab',
        criterion: 'Apakah SMART?', pass_criteria: 'Ada indikator terukur.', tor_sections: ['dasar_hukum', 'biaya'], reference_types: [],
      })
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    })

    it('lets a chosen TOR section be removed without opening the list', async () => {
      const user = userEvent.setup()
      open()
      const panel = await openForm(user)
      await choose(user, panel, 'Bagian yang diperiksa', 'Dasar Hukum', 'Biaya yang Diperlukan')

      await user.click(panel.getByRole('button', { name: 'Hapus Dasar Hukum' }))

      expect(within(panel.getByRole('list', { name: 'Bagian yang diperiksa' })).getAllByRole('listitem')).toHaveLength(1)
      expect(panel.getByRole('button', { name: 'Hapus Biaya yang Diperlukan' })).toBeInTheDocument()
    })

    it('refuses an item without pass criteria, because that is the rubric the AI reads', async () => {
      const user = userEvent.setup()
      open()
      const panel = await openForm(user)
      await fill(user, panel, { rubric: false })
      await user.selectOptions(panel.getByLabelText('Cara memeriksa'), 'llm')
      await user.selectOptions(panel.getByLabelText('Dokumen yang diperiksa'), 'rab')
      await user.click(panel.getByRole('button', { name: 'Simpan' }))

      expect(await panel.findByText('Kriteria lolos wajib diisi.')).toBeInTheDocument()
      expect(apiClient.post).not.toHaveBeenCalled()
    })

    it('does not offer data acuan for a RAB-only item', async () => {
      const user = userEvent.setup()
      open()
      const panel = await openForm(user)
      await user.selectOptions(panel.getByLabelText('Dokumen yang diperiksa'), 'rab')

      expect(panel.getByRole('option', { name: 'AI dengan data acuan' })).toBeDisabled()
      expect(panel.getByText(/tidak tersedia untuk RAB saja/)).toBeInTheDocument()
    })

    it('edits an item with its current values and merges an old instruction into the pass criteria', async () => {
      const user = userEvent.setup()
      open(view([item('II.A.1', { instructions: 'Periksa tabel jadwal', source: 'Kepmen', evidence_requirements: { tor_sections: ['biaya'] } })]))
      const panel = await openForm(user, 'Ubah II.A.1')
      expect(panel.getByLabelText('Pertanyaan pemeriksaan')).toHaveValue('Apakah II.A.1 terpenuhi?')
      expect(panel.getByLabelText('Kriteria lolos')).toHaveValue('Terdapat II.A.1\n\nPetunjuk: Periksa tabel jadwal')
      await user.clear(panel.getByLabelText('Kriteria lolos'))
      await user.type(panel.getByLabelText('Kriteria lolos'), 'Kriteria baru')
      await choose(user, panel, 'Bagian yang diperiksa', 'Dasar Hukum')
      await user.click(panel.getByRole('button', { name: 'Simpan' }))

      expect(apiClient.put).toHaveBeenCalledWith('/api/v1/checklist/items/id-II.A.1', {
        display_code: 'II.A.1', section: 'II. Kualitas program', method: 'llm_rag', applies_to: 'tor', criterion: 'Apakah II.A.1 terpenuhi?',
        pass_criteria: 'Kriteria baru', tor_sections: ['biaya', 'dasar_hukum'], reference_types: [],
      })
    })

    it('offers data acuan only for AI-with-reference items and sends the chosen categories', async () => {
      const user = userEvent.setup()
      open()
      const panel = await openForm(user)
      expect(panel.queryByText('Data acuan')).not.toBeInTheDocument()

      await fill(user, panel)
      await user.selectOptions(panel.getByLabelText('Cara memeriksa'), 'llm_rag')
      await user.selectOptions(panel.getByLabelText('Dokumen yang diperiksa'), 'tor')
      await choose(user, panel, 'Bagian yang diperiksa', 'Biaya yang Diperlukan')
      await choose(user, panel, 'Data acuan', /Rencana Strategis/, /Peraturan Menteri Keuangan/)
      await user.click(panel.getByRole('button', { name: 'Simpan' }))

      expect(apiClient.post).toHaveBeenCalledWith('/api/v1/checklist/items', expect.objectContaining({
        method: 'llm_rag', tor_sections: ['biaya'], reference_types: ['renstra', 'pmk'],
      }))
    })

    it('says how many documents each data acuan has and warns when none can be found', async () => {
      const user = userEvent.setup()
      open(view(), [
        { key: 'pmk', label: 'Peraturan Menteri Keuangan', documents: 2 }, { key: 'renstra', label: 'Rencana Strategis', documents: 0 },
      ])
      const panel = await openForm(user)
      await user.selectOptions(panel.getByLabelText('Cara memeriksa'), 'llm_rag')
      await user.click(await panel.findByRole('button', { name: 'Data acuan' }))

      expect(await panel.findByRole('checkbox', { name: /Rencana Strategis \(0 dokumen\)/ })).toBeInTheDocument()
      expect(panel.getByRole('checkbox', { name: /Peraturan Menteri Keuangan \(2 dokumen\)/ })).toBeInTheDocument()
      expect(panel.queryByText(/Belum ada dokumen acuan aktif/)).not.toBeInTheDocument() // semua kategori dicari, ada yang berisi

      await user.click(panel.getByRole('checkbox', { name: /Rencana Strategis/ }))
      expect(panel.getByText(/Belum ada dokumen acuan aktif/)).toBeInTheDocument()
      await user.click(panel.getByRole('checkbox', { name: /Peraturan Menteri Keuangan/ }))
      expect(panel.queryByText(/Belum ada dokumen acuan aktif/)).not.toBeInTheDocument()
    })

    it('says so when the lists of TOR sections could not be loaded, instead of showing an empty form', async () => {
      const user = userEvent.setup()
      open()
      vi.mocked(apiClient.get).mockImplementation(async (url: string) => {
        if (url.endsWith('/tor-sections')) throw new Error('gagal')
        return { data: url.endsWith('/reference-types') ? REFERENCE_TYPES : view() }
      })
      const panel = await openForm(user)

      expect(await panel.findByText('Daftar bagian TOR gagal dimuat. Muat ulang halaman ini.')).toBeInTheDocument()
    })

    it('suggests the next free code for the chosen group and fills it on request', async () => {
      const user = userEvent.setup()
      open(view([BUILTIN, item('II.A.1'), item('II.B.1')]))
      const panel = await openForm(user)
      expect(panel.queryByText(/Usulan untuk kelompok ini/)).not.toBeInTheDocument()

      await user.type(panel.getByLabelText('Kelompok checklist'), 'II. Kualitas program')
      await user.click(await panel.findByRole('button', { name: 'II.B.2' }))

      expect(panel.getByLabelText('Kode butir')).toHaveValue('II.B.2')
      expect(panel.queryByText(/Usulan untuk kelompok ini/)).not.toBeInTheDocument()
    })

    it('suggests the checklist groups that already exist', async () => {
      const user = userEvent.setup()
      open()
      await openForm(user)
      const values = [...document.querySelectorAll('#item-bagian-pilihan option')].map((option) => (option as HTMLOptionElement).value)

      expect(values).toEqual(['I. Format TOR', 'II. Kualitas program'])
    })

    it('drops the data acuan when the item is switched to plain AI', async () => {
      const user = userEvent.setup()
      open(view([item('II.A.1', { evidence_requirements: { tor_sections: ['biaya'], reference_types: ['pmk'] } })]))
      const panel = await openForm(user, 'Ubah II.A.1')
      expect(within(await panel.findByRole('list', { name: 'Data acuan' })).getAllByRole('listitem').map((li: HTMLElement) => li.textContent)).toContain('Peraturan Menteri Keuangan\u00d7')

      await user.selectOptions(panel.getByLabelText('Cara memeriksa'), 'llm')
      await user.click(panel.getByRole('button', { name: 'Simpan' }))

      expect(apiClient.put).toHaveBeenCalledWith('/api/v1/checklist/items/id-II.A.1', expect.objectContaining({ method: 'llm', reference_types: [] }))
    })

    it('shows the saved TOR sections and hides the choice for a RAB item', async () => {
      const user = userEvent.setup()
      open(view([item('II.A.1', { evidence_requirements: { tor_sections: ['biaya'] } }), item('II.B.1', { applies_to: 'rab' })]))
      const panel = await openForm(user, 'Ubah II.A.1')
      expect(await panel.findByText('Biaya yang Diperlukan')).toBeInTheDocument()
      await user.click(panel.getByRole('button', { name: 'Batal' }))

      await user.click(screen.getByRole('button', { name: 'Ubah II.B.1' }))
      expect(screen.queryByText('Bagian yang diperiksa')).not.toBeInTheDocument()
    })

    it('does not offer categorization as a filter', async () => {
      const user = userEvent.setup()
      open()
      await user.click(await screen.findByText('Filter pencarian checklist'))
      const options = within(screen.getByLabelText('Jenis pemeriksaan')).getAllByRole('option').map((o) => o.textContent)
      expect(options).not.toContain('Kategorisasi')
    })

    it('makes an old item with a method that can no longer be chosen pick an AI method', async () => {
      const user = userEvent.setup()
      open(view([item('II.A.1', { method: 'manual' })]))
      const panel = await openForm(user, 'Ubah II.A.1')
      expect(panel.getByLabelText('Cara memeriksa')).toHaveValue('')
      await user.click(panel.getByRole('button', { name: 'Simpan' }))

      expect(await panel.findByText('Pilih cara memeriksa.')).toBeInTheDocument()
      expect(apiClient.put).not.toHaveBeenCalled()
    })

    it('shows the backend message when a change is refused', async () => {
      vi.mocked(apiClient.patch).mockRejectedValue({ response: { status: 409, data: { detail: 'Perubahan ditolak: checklist yang sedang dipakai akan menjadi tidak lengkap' } } })
      const user = userEvent.setup()
      open()
      await user.click(await screen.findByRole('switch', { name: 'Aktif: II.A.1' }))
      await answerConfirm(user, 'Nonaktifkan')

      expect(await screen.findByRole('alert')).toHaveTextContent('akan menjadi tidak lengkap')
    })
  })
})
