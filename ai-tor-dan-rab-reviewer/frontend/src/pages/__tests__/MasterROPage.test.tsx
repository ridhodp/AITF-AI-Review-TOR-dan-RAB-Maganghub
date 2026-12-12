import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../../api/client'
import type { MasterRORowAdmin, StructureNode } from '../../api/masterData'
import YearSelect from '../../components/YearSelect'
import type { YearChoice } from '../../hooks/useFiscalYear'
import { answerConfirm, renderAt, testUser } from '../../test-utils'
import MasterROPage from '../MasterROPage'

vi.mock('../../api/client')

function row(extra: Partial<MasterRORowAdmin> = {}): MasterRORowAdmin {
  return {
    id: 'm1', fiscal_year: 2027,
    program: { code: '059.GH', name: 'Program Komunikasi Publik dan Media' },
    activity: { code: '4511', name: 'Implementasi Keterbukaan Informasi' },
    kro: { code: 'PBM', name: 'Kebijakan Bidang Pelayanan Publik' },
    ro: { code: '001', name: 'Rekomendasi kebijakan' },
    unit_eselon1: { code: '01', name: 'Sekretariat Jenderal' },
    unit_eselon2: { code: '10', name: 'Direktorat Keterbukaan Informasi' },
    is_active: false, in_use: false, created_by: 'id-rocan', created_by_username: 'rani',
    created_at: '2026-11-14T02:00:00Z', updated_at: '2026-11-14T02:00:00Z',
    ...extra,
  }
}

const used = row({ id: 'm2', ro: { code: '002', name: 'Layanan pengaduan' }, is_active: true, in_use: true })

const UNITS = [
  { id: 'u01', code: '01', name: 'Sekretariat Jenderal', eselon2: [{ id: 'u0110', eselon1_id: 'u01', code: '10', name: 'Direktorat Keterbukaan Informasi' }] },
  { id: 'u11', code: '11', name: 'Ditjen Ekosistem Digital', eselon2: [{ id: 'u1112', eselon1_id: 'u11', code: '12', name: 'Direktorat Pos dan Penyiaran' }] },
]

const node = (code: string, name: string, row_count: number, children: StructureNode[] = []): StructureNode => ({ code, name, row_count, children })
const STRUCTURE = [
  node('059.GH', 'Program Komunikasi Publik dan Media', 3, [
    node('4511', 'Implementasi Keterbukaan Informasi', 2, [
      node('PBM', 'Kebijakan Bidang Pelayanan Publik', 2, [node('001', 'Rekomendasi kebijakan', 1), node('002', 'Layanan pengaduan', 1)]),
    ]),
    node('4512', 'Kegiatan lain', 1, [node('QDB', 'KRO lain', 1, [node('001', 'RO lain', 1)])]),
  ]),
  node('060.AA', 'Program lain', 1, [node('6000', 'Kegiatan program lain', 1, [node('EBA', 'KRO program lain', 1, [node('001', 'RO program lain', 1)])])]),
]

/** Halaman Master RO bersama pemilih tahun di bilah atas. 2027 punya baris, tetapi belum ada yang aktif. */
function open(rows = [row(), used], total = '2', year: YearChoice | null = null) {
  vi.mocked(apiClient.get).mockImplementation(async (url: string) => {
    if (url.endsWith('/fiscal-years')) {
      return { data: [{ fiscal_year: 2027, active_row_count: 0, row_count: 3 }, { fiscal_year: 2026, active_row_count: 161, row_count: 180 }] }
    }
    if (url === '/api/v1/units') return { data: UNITS }
    if (url === '/api/v1/master-data/structure') return { data: STRUCTURE }
    return { data: rows, headers: { 'x-total-count': total } }
  })
  return renderAt(<><YearSelect /><MasterROPage /></>, { user: testUser('rocan'), year })
}

const rowsParams = () => vi.mocked(apiClient.get).mock.calls.filter(([url]) => url === '/api/v1/master-data/rows').at(-1)?.[1]

const line = async (roName: string) => (await screen.findByText(roName)).closest('tr')!

/** Pilih yang sudah ada per tingkat (label ``Program``/``Kegiatan``/``KRO``/``RO``) dengan kodenya. */
async function pick(user: ReturnType<typeof userEvent.setup>, choices: Record<string, string>) {
  for (const [label, code] of Object.entries(choices)) await user.selectOptions(await screen.findByLabelText(label), code)
}

/** Isi kotak satuan kerja pelaksana ke-*box* (mulai 1). */
async function addUnit(user: ReturnType<typeof userEvent.setup>, eselon1: string, eselon2: string, box = 1) {
  const group = within(screen.getByRole('group', { name: `Satuan kerja pelaksana ${box}` }))
  await user.selectOptions(group.getByLabelText('Unit kerja (Eselon I)'), eselon1)
  await user.selectOptions(group.getByLabelText('Satuan kerja (Eselon II)'), eselon2)
}

async function fillRow(user: ReturnType<typeof userEvent.setup>, values: Record<string, string>) {
  for (const [label, value] of Object.entries(values)) {
    const input = screen.getByLabelText(label)
    await user.clear(input)
    await user.click(input)
    await user.paste(value)
  }
}

describe('MasterROPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.restoreAllMocks()
  })

  it('lists rows with their code, unit and status, and locks rows already used by a request', async () => {
    open()
    const hidden = await line('Rekomendasi kebijakan')
    expect(within(hidden).getAllByRole('cell').map((cell) => cell.textContent).slice(1, 10)).toEqual([
      '059.GH', 'Program Komunikasi Publik dan Media', '4511', 'Implementasi Keterbukaan Informasi',
      'PBM', 'Kebijakan Bidang Pelayanan Publik', '001', 'Rekomendasi kebijakan',
      'Direktorat Keterbukaan InformasiSekretariat Jenderal',
    ])
    expect(within(hidden).getByText('rani')).toBeInTheDocument()
    expect(within(hidden).getByText('Tersembunyi')).toBeInTheDocument()
    expect(within(hidden).getByRole('button', { name: 'Ubah RO' })).toBeEnabled()

    const inUse = await line('Layanan pengaduan')
    expect(within(inUse).getByText('Aktif')).toBeInTheDocument()
    expect(within(inUse).getByText('Dipakai pengajuan')).toBeInTheDocument()
    expect(within(inUse).getByRole('button', { name: 'Ubah RO' })).toBeDisabled()
    expect(within(inUse).getByRole('button', { name: 'Hapus' })).toBeDisabled()
  })

  it('shows the hierarchy as separate code and name columns, like the budget report', async () => {
    open()
    await line('Rekomendasi kebijakan')
    expect(screen.getAllByRole('columnheader').map((header) => header.textContent?.trim())).toEqual([
      'No', 'Kode Program', 'Program', 'Kode Kegiatan', 'Kegiatan', 'Kode KRO', 'KRO', 'Kode RO', 'RO',
      'Satuan kerja', 'Tahun', 'Status', 'Diinput Oleh', 'Tanggal Input', 'Aksi',
    ])
  })

  it('shows a dash when a row has no author, such as an imported one', async () => {
    open([row({ created_by: null, created_by_username: null })], '1')
    expect(within(await line('Rekomendasi kebijakan')).getByText('—')).toBeInTheDocument()
  })

  it('lists the rows of the year in the top bar, filters by status and pages through the rows', async () => {
    const user = userEvent.setup()
    open([row()], '120')
    await line('Rekomendasi kebijakan')
    // Tahun bawaan: tahun terbaru yang punya baris aktif (2027 belum aktif).
    expect(rowsParams()).toEqual({ params: { fiscal_year: 2026, limit: 50, offset: 0 } })
    expect(screen.queryByRole('combobox', { name: 'Tahun anggaran' })).toBeInTheDocument()
    expect(screen.getAllByLabelText('Tahun anggaran')).toHaveLength(1)  // tidak ada filter tahun sendiri di panel

    await user.selectOptions(screen.getByLabelText('Status'), 'false')
    await user.click(screen.getByRole('button', { name: 'Terapkan' }))
    expect(rowsParams()).toEqual({ params: { fiscal_year: 2026, is_active: false, limit: 50, offset: 0 } })
    await user.click(screen.getByRole('button', { name: 'Berikutnya' }))
    expect(rowsParams()).toEqual({ params: { fiscal_year: 2026, is_active: false, limit: 50, offset: 50 } })

    await user.selectOptions(screen.getByLabelText('Tahun anggaran'), 'semua')  // kembali ke halaman pertama
    expect(rowsParams()).toEqual({ params: { is_active: false, limit: 50, offset: 0 } })
  })

  it('searches by code or name after Terapkan, together with the year and status', async () => {
    const user = userEvent.setup()
    open([row()], '1')
    await line('Rekomendasi kebijakan')

    await user.type(screen.getByLabelText('Cari kode atau nama'), '  pengaduan ')
    expect(rowsParams()).toEqual({ params: { fiscal_year: 2026, limit: 50, offset: 0 } })  // belum diterapkan
    await user.click(screen.getByRole('button', { name: 'Terapkan' }))
    expect(rowsParams()).toEqual({ params: { fiscal_year: 2026, q: 'pengaduan', limit: 50, offset: 0 } })

    await user.click(screen.getByRole('button', { name: 'Hapus filter' }))
    expect(rowsParams()).toEqual({ params: { fiscal_year: 2026, limit: 50, offset: 0 } })
  })

  it('lets ROCAN open a year whose rows are all still hidden', async () => {
    const user = userEvent.setup()
    open()
    await line('Rekomendasi kebijakan')

    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/master-data/fiscal-years', { params: { include_hidden: 'true' } })
    // ROCAN juga mendapat satu tahun berikutnya yang belum punya baris, untuk menambah baris tahun baru.
    const next = Math.max(new Date().getFullYear(), 2027) + 1
    expect(screen.getAllByRole('option').map((option) => option.textContent).slice(0, 4)).toEqual(['Semua tahun', `${next} (belum ada data)`, '2027 (belum aktif)', '2026'])
    await user.selectOptions(screen.getByLabelText('Tahun anggaran'), '2027')
    expect(rowsParams()).toEqual({ params: { fiscal_year: 2027, limit: 50, offset: 0 } })
  })

  it('adds a row with a new Program, Kegiatan, KRO and RO, and says it stays hidden', async () => {
    vi.mocked(apiClient.post).mockResolvedValue({ data: [row()] })
    const user = userEvent.setup()
    open()
    await line('Rekomendasi kebijakan')
    await user.selectOptions(screen.getByLabelText('Tahun anggaran'), '2027')
    await user.click(screen.getByRole('button', { name: 'Tambah RO' }))
    // Tahun tidak diisi manual: diambil dari pemilih tahun di bilah atas.
    const panel = screen.getByRole('dialog', { name: 'Tambah RO' })
    expect(within(panel).getByText('Tahun anggaran 2027')).toBeInTheDocument()
    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/master-data/structure', { params: { fiscal_year: 2027 } })
    expect(await within(panel).findByLabelText('Kegiatan')).toBeDisabled() // pilih Program dulu
    await pick(user, { Program: '__baru__' })
    // Induk baru: tingkat di bawahnya hanya bisa baru juga.
    expect(within(screen.getByLabelText('Kegiatan')).getAllByRole('option').map((option) => option.textContent))
      .toEqual(['Pilih Kegiatan', '+ Kegiatan baru'])
    await pick(user, { Kegiatan: '__baru__', KRO: '__baru__', RO: '__baru__' })
    await fillRow(user, {
      'Kode Program': '061.ZZ', 'Nama Program': 'Program baru',
      'Kode Kegiatan': '7000', 'Nama Kegiatan': 'Kegiatan baru',
      'Kode KRO': 'QAA', 'Nama KRO': 'KRO baru',
      'Kode RO': '003', 'Nama RO': 'Survei keterbukaan informasi',
    })
    expect(screen.getByRole('button', { name: 'Simpan RO baru' })).toBeDisabled()
    await addUnit(user, '01', '10')
    await user.dblClick(screen.getByRole('button', { name: 'Simpan RO baru' }))

    expect(apiClient.post).toHaveBeenCalledTimes(1)
    expect(apiClient.post).toHaveBeenCalledWith('/api/v1/master-data/rows', {
      fiscal_year: 2027,
      program: { code: '061.ZZ', name: 'Program baru' },
      activity: { code: '7000', name: 'Kegiatan baru' },
      kro: { code: 'QAA', name: 'KRO baru' },
      ro: { code: '003', name: 'Survei keterbukaan informasi' },
      units: [{ unit_eselon1_code: '01', unit_eselon2_code: '10' }],
    })
    expect(await screen.findByText(/masih tersembunyi/)).toBeInTheDocument()
  })

  it('offers only the children of each choice and uses the existing names', async () => {
    vi.mocked(apiClient.post).mockResolvedValue({ data: [row()] })
    const user = userEvent.setup()
    open([row()], '1', 2027)
    await line('Rekomendasi kebijakan')
    await user.click(screen.getByRole('button', { name: 'Tambah RO' }))
    await pick(user, { Program: '059.GH' })
    const activities = within(screen.getByLabelText('Kegiatan')).getAllByRole('option').map((option) => option.textContent)
    expect(activities).toEqual(['Pilih Kegiatan', '4511 — Implementasi Keterbukaan Informasi', '4512 — Kegiatan lain', '+ Kegiatan baru di 059.GH'])
    await pick(user, { Kegiatan: '4511', KRO: 'PBM', RO: '__baru__' })
    expect(screen.queryByLabelText('Kode Kegiatan')).not.toBeInTheDocument() // nama yang sudah ada tidak diketik ulang
    await addUnit(user, '11', '12')
    await fillRow(user, { 'Kode RO': '003' })
    expect(screen.getByRole('button', { name: 'Simpan RO baru' })).toBeDisabled() // RO baru tanpa nama
    await fillRow(user, { 'Nama RO': 'RO baru' })
    await user.click(screen.getByRole('button', { name: 'Simpan RO baru' }))

    expect(apiClient.post).toHaveBeenCalledWith('/api/v1/master-data/rows', {
      fiscal_year: 2027, program: row().program, activity: row().activity, kro: row().kro,
      ro: { code: '003', name: 'RO baru' }, units: [{ unit_eselon1_code: '11', unit_eselon2_code: '12' }],
    })
  })

  it('a new code typed under "+ baru" is not mistaken for an existing one', async () => {
    const user = userEvent.setup()
    open([row()], '1', 2027)
    await line('Rekomendasi kebijakan')
    await user.click(screen.getByRole('button', { name: 'Tambah RO' }))
    await pick(user, { Program: '059.GH', Kegiatan: '4511', KRO: '__baru__' })

    await fillRow(user, { 'Kode KRO': 'PBM' })

    expect(screen.queryByRole('button', { name: /Ubah KRO PBM/ })).not.toBeInTheDocument()
    expect(screen.getByText(/KRO PBM sudah ada di Kegiatan 4511: Kebijakan Bidang Pelayanan Publik\./)).toBeInTheDocument()
    expect(within(screen.getByLabelText('RO')).getAllByRole('option').map((option) => option.textContent))
      .toEqual(['Pilih RO', '+ RO baru di PBM'])
  })

  it('warns while typing a new code that already exists, and offers the existing one', async () => {
    const user = userEvent.setup()
    open([row()], '1', 2027)
    await line('Rekomendasi kebijakan')
    await user.click(screen.getByRole('button', { name: 'Tambah RO' }))
    await pick(user, { Program: '__baru__' })
    await fillRow(user, { 'Kode Program': '059.GH' })
    expect(screen.getByText(/Program 059.GH sudah ada: Program Komunikasi Publik dan Media\./)).toHaveClass('kode-terpakai')

    await user.click(screen.getByRole('button', { name: 'Pakai Program 059.GH yang sudah ada' }))
    expect(screen.getByLabelText('Program')).toHaveValue('059.GH')
    expect(screen.queryByLabelText('Kode Program')).not.toBeInTheDocument()

    await pick(user, { Kegiatan: '__baru__' })
    await fillRow(user, { 'Kode Kegiatan': '4512' })
    expect(screen.getByText(/Kegiatan 4512 sudah ada di Program 059.GH: Kegiatan lain\./)).toBeInTheDocument()
    await fillRow(user, { 'Kode Kegiatan': '7777' })
    expect(screen.queryByText(/sudah ada/)).not.toBeInTheDocument()

    await pick(user, { Kegiatan: '4511', KRO: 'PBM', RO: '__baru__' })
    await fillRow(user, { 'Kode RO': ' 002 ' })
    expect(screen.getByText(/RO 002 sudah ada di KRO PBM: Layanan pengaduan\./)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Pakai RO 002 yang sudah ada' }))
    expect(screen.getByLabelText('RO')).toHaveValue('002')
  })

  it('a Kegiatan code already used under another Program cannot simply be reused', async () => {
    const user = userEvent.setup()
    open([row()], '1', 2027)
    await line('Rekomendasi kebijakan')
    await user.click(screen.getByRole('button', { name: 'Tambah RO' }))
    await pick(user, { Program: '060.AA', Kegiatan: '__baru__' })
    await fillRow(user, { 'Kode Kegiatan': '4511' })

    expect(screen.getByText('Kegiatan 4511 sudah terdaftar di Program 059.GH. Satu Kegiatan hanya boleh berada di satu Program; pakai kode lain atau pilih Program 059.GH.'))
      .toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Pakai Kegiatan/ })).not.toBeInTheDocument()

    // Program "baru" yang kodenya kebetulan sama: Kegiatan lamanya tetap tidak ditawarkan untuk dipakai.
    await pick(user, { Program: '__baru__', Kegiatan: '__baru__' })
    await fillRow(user, { 'Kode Program': '060.AA', 'Kode Kegiatan': '6000' })
    expect(screen.getByText(/Kegiatan 6000 sudah terdaftar di Program 060.AA/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Pakai Kegiatan/ })).not.toBeInTheDocument()
  })

  it('changing a level clears the levels below it', async () => {
    const user = userEvent.setup()
    open([row()], '1', 2027)
    await line('Rekomendasi kebijakan')
    await user.click(screen.getByRole('button', { name: 'Tambah RO' }))
    await pick(user, { Program: '059.GH', Kegiatan: '4511', KRO: 'PBM', RO: '001' })

    await pick(user, { Program: '060.AA' })

    expect(screen.getByLabelText('Kegiatan')).toHaveValue('')
    expect(screen.getByLabelText('KRO')).toBeDisabled()
    expect(screen.getByLabelText('RO')).toBeDisabled()
    expect(within(screen.getByLabelText('Kegiatan')).getByRole('option', { name: '6000 — Kegiatan program lain' })).toBeInTheDocument()
  })

  it('renames a level for every row below it, saying how many rows change', async () => {
    vi.mocked(apiClient.put).mockResolvedValue({ data: { changed: 2 } })
    const user = userEvent.setup()
    open([row()], '1', 2027)
    await line('Rekomendasi kebijakan')
    await user.click(screen.getByRole('button', { name: 'Tambah RO' }))
    await pick(user, { Program: '059.GH', Kegiatan: '4511', KRO: 'PBM' })

    await user.click(screen.getByRole('button', { name: '✎ Ubah KRO PBM untuk semua baris (2 baris di 2027)' }))
    const editor = screen.getByRole('group', { name: 'Ubah KRO PBM' })
    expect(editor).toHaveTextContent('Berlaku untuk 2 baris di bawah KRO PBM pada tahun 2027, termasuk yang sudah dipakai pengajuan')
    expect(within(editor).getByRole('button', { name: 'Simpan untuk 2 baris' })).toBeDisabled() // belum ada yang berubah
    await fillRow(user, { 'Kode KRO': 'PBX', 'Nama KRO': 'KRO baru' })
    await user.click(within(editor).getByRole('button', { name: 'Simpan untuk 2 baris' }))

    expect(apiClient.put).toHaveBeenCalledWith('/api/v1/master-data/structure', {
      fiscal_year: 2027, level: 'kro', path: ['059.GH', '4511', 'PBM'], code: 'PBX', name: 'KRO baru',
    })
    await vi.waitFor(() => expect(screen.queryByRole('group', { name: 'Ubah KRO PBM' })).not.toBeInTheDocument())
    expect(apiClient.post).not.toHaveBeenCalled() // mengubah struktur tidak menyimpan RO baru
  })

  it('shows why a rename was refused', async () => {
    vi.mocked(apiClient.put).mockRejectedValue({ response: { status: 409, data: { detail: 'Kegiatan 4512 sudah ada pada tahun 2027' } } })
    const user = userEvent.setup()
    open([row()], '1', 2027)
    await line('Rekomendasi kebijakan')
    await user.click(screen.getByRole('button', { name: 'Tambah RO' }))
    await pick(user, { Program: '059.GH', Kegiatan: '4511' })
    await user.click(screen.getByRole('button', { name: /Ubah Kegiatan 4511/ }))
    await fillRow(user, { 'Kode Kegiatan': '4512' })
    await user.click(screen.getByRole('button', { name: 'Simpan untuk 2 baris' }))

    expect(await screen.findByText('Kegiatan 4512 sudah ada pada tahun 2027')).toBeInTheDocument()
  })

  it('cannot add a row while "Semua tahun" is chosen, since no single year is picked', async () => {
    const user = userEvent.setup()
    open()
    await line('Rekomendasi kebijakan')
    await user.selectOptions(screen.getByLabelText('Tahun anggaran'), 'Semua tahun')

    expect(screen.getByRole('button', { name: 'Tambah RO' })).toBeDisabled()
  })

  it('adds one RO for several satker, each in its own box', async () => {
    vi.mocked(apiClient.post).mockResolvedValue({ data: [row(), row({ id: 'm3' })] })
    const user = userEvent.setup()
    open()
    await line('Rekomendasi kebijakan')
    await user.click(screen.getByRole('button', { name: 'Tambah RO' }))
    await pick(user, { Program: '059.GH', Kegiatan: '4511', KRO: 'PBM', RO: '__baru__' })
    await fillRow(user, { 'Kode RO': '003', 'Nama RO': 'RO bersama' })
    const more = () => screen.queryByRole('button', { name: '+ Tambahkan satuan kerja pelaksana untuk RO ini' })
    const box = (n: number) => screen.getByRole('group', { name: `Satuan kerja pelaksana ${n}` })
    // Kotak pertama: tempat sampah abu-abu (nonaktif) selama kosong; tautan tambah belum muncul.
    expect(within(box(1)).getByRole('button', { name: 'Kosongkan satuan kerja pelaksana 1' })).toBeDisabled()
    expect(more()).not.toBeInTheDocument()
    await user.selectOptions(within(box(1)).getByLabelText('Unit kerja (Eselon I)'), '01')
    expect(within(box(1)).getByRole('button', { name: 'Kosongkan satuan kerja pelaksana 1' })).toBeEnabled()
    expect(more()).not.toBeInTheDocument() // satuan kerja belum dipilih
    const child = within(box(1)).getByLabelText('Satuan kerja (Eselon II)')
    expect(within(child).queryByRole('option', { name: /Direktorat Pos dan Penyiaran/ })).not.toBeInTheDocument()
    await user.selectOptions(child, '10')
    expect(more()).toHaveClass('button-polos')

    await user.click(more()!)
    // Kotak pertama tetap terisi; kotak baru ditambahkan di bawahnya.
    expect(within(box(1)).getByLabelText('Satuan kerja (Eselon II)')).toHaveValue('10')
    expect(within(box(2)).getByLabelText('Unit kerja (Eselon I)')).toHaveValue('')
    expect(more()).not.toBeInTheDocument()
    await addUnit(user, '01', '10', 2)
    expect(within(box(2)).getByText('Satuan kerja ini sudah dipilih di atas.')).toBeInTheDocument()
    expect(more()).not.toBeInTheDocument()
    await addUnit(user, '11', '12', 2)
    expect(within(box(2)).queryByText('Satuan kerja ini sudah dipilih di atas.')).not.toBeInTheDocument()
    await user.click(more()!)
    await user.click(within(box(3)).getByRole('button', { name: 'Keluarkan satuan kerja pelaksana 3' })) // kotak kosong
    expect(screen.queryByRole('group', { name: 'Satuan kerja pelaksana 3' })).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Simpan RO baru' }))

    expect(apiClient.post).toHaveBeenCalledWith('/api/v1/master-data/rows', expect.objectContaining({
      units: [
        { unit_eselon1_code: '01', unit_eselon2_code: '10' },
        { unit_eselon1_code: '11', unit_eselon2_code: '12' },
      ],
    }))
    expect(await screen.findByText(/RO ditambahkan untuk 2 satuan kerja/)).toBeInTheDocument()
  })

  it('a satker chosen twice is sent once', async () => {
    vi.mocked(apiClient.post).mockResolvedValue({ data: [row()] })
    const user = userEvent.setup()
    open()
    await line('Rekomendasi kebijakan')
    await user.click(screen.getByRole('button', { name: 'Tambah RO' }))
    await pick(user, { Program: '059.GH', Kegiatan: '4511', KRO: 'PBM', RO: '001' })
    await addUnit(user, '01', '10')
    await user.click(screen.getByRole('button', { name: '+ Tambahkan satuan kerja pelaksana untuk RO ini' }))
    await addUnit(user, '01', '10', 2)
    await user.click(screen.getByRole('button', { name: 'Simpan RO baru' }))

    expect(apiClient.post).toHaveBeenCalledWith('/api/v1/master-data/rows', expect.objectContaining({
      units: [{ unit_eselon1_code: '01', unit_eselon2_code: '10' }],
    }))
  })

  it('removing a box keeps the others, and the only box is emptied instead of removed', async () => {
    const user = userEvent.setup()
    open()
    await line('Rekomendasi kebijakan')
    await user.click(screen.getByRole('button', { name: 'Tambah RO' }))
    await pick(user, { Program: '059.GH', Kegiatan: '4511', KRO: 'PBM', RO: '001' })
    await addUnit(user, '01', '10')
    await user.click(screen.getByRole('button', { name: '+ Tambahkan satuan kerja pelaksana untuk RO ini' }))
    await addUnit(user, '11', '12', 2)

    await user.click(screen.getByRole('button', { name: 'Keluarkan satuan kerja pelaksana 1' }))
    const only = screen.getByRole('group', { name: 'Satuan kerja pelaksana 1' })
    expect(within(only).getByLabelText('Satuan kerja (Eselon II)')).toHaveValue('12')
    expect(screen.getByRole('button', { name: 'Simpan RO baru' })).toBeEnabled()

    await user.click(within(only).getByRole('button', { name: 'Kosongkan satuan kerja pelaksana 1' }))
    expect(within(only).getByLabelText('Unit kerja (Eselon I)')).toHaveValue('')
    expect(within(only).getByRole('button', { name: 'Kosongkan satuan kerja pelaksana 1' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Simpan RO baru' })).toBeDisabled()
  })

  it('has no copy button: the cascading form already reuses Program, Kegiatan and KRO', async () => {
    open()

    expect(within(await line('Layanan pengaduan')).queryByRole('button', { name: 'Salin RO' })).not.toBeInTheDocument()
  })

  it('moves only the edited row to another RO with PUT', async () => {
    vi.mocked(apiClient.put).mockResolvedValue({ data: row() })
    const user = userEvent.setup()
    open()
    await user.click(within(await line('Rekomendasi kebijakan')).getByRole('button', { name: 'Ubah RO' }))
    await screen.findByRole('option', { name: '01.10 — Direktorat Keterbukaan Informasi' })
    const dialog = screen.getByRole('dialog', { name: 'Ubah RO' })
    expect(within(dialog).getByText(/Hanya baris ini yang berubah/)).toBeInTheDocument()
    expect(await within(dialog).findByLabelText('RO')).toHaveValue('001')
    await pick(user, { RO: '__baru__' })
    await fillRow(user, { 'Kode RO': '009', 'Nama RO': 'Rekomendasi kebijakan keterbukaan' })
    await user.click(within(dialog).getByRole('button', { name: 'Simpan perubahan' }))

    expect(apiClient.put).toHaveBeenCalledWith('/api/v1/master-data/rows/m1', expect.objectContaining({
      program: row().program, ro: { code: '009', name: 'Rekomendasi kebijakan keterbukaan' },
      unit_eselon1_code: '01', unit_eselon2_code: '10',
    }))
  })

  it('shows the backend message for a duplicate combination', async () => {
    vi.mocked(apiClient.post).mockRejectedValue({ response: { status: 409, data: { detail: 'Kombinasi RO dan unit ini sudah ada untuk tahun anggaran tersebut' } } })
    const user = userEvent.setup()
    open([row()], '1', 2027)
    await line('Rekomendasi kebijakan')
    await user.click(screen.getByRole('button', { name: 'Tambah RO' }))
    await pick(user, { Program: '059.GH', Kegiatan: '4511', KRO: 'PBM', RO: '002' })
    await addUnit(user, '01', '10')
    await user.click(screen.getByRole('button', { name: 'Simpan RO baru' }))

    expect(await screen.findByText('Kombinasi RO dan unit ini sudah ada untuk tahun anggaran tersebut')).toBeInTheDocument()
  })

  it('shows and hides a row for Satker', async () => {
    vi.mocked(apiClient.post).mockResolvedValue({ data: row({ is_active: true }) })
    const user = userEvent.setup()
    open()
    await user.click(within(await line('Rekomendasi kebijakan')).getByRole('switch', { name: /^Aktif:/ }))
    expect(apiClient.post).toHaveBeenCalledWith('/api/v1/master-data/rows/m1/activate')

    await user.click(within(await line('Layanan pengaduan')).getByRole('switch', { name: /^Aktif:/ }))
    expect(apiClient.post).toHaveBeenCalledWith('/api/v1/master-data/rows/m2/deactivate')
  })

  it('deletes a row after confirmation', async () => {
    vi.mocked(apiClient.delete).mockResolvedValue({ data: null })
    const user = userEvent.setup()
    open()
    await user.click(within(await line('Rekomendasi kebijakan')).getByRole('button', { name: 'Hapus' }))

    expect(await screen.findByRole('alertdialog', { name: 'Hapus baris Master RO?' })).toHaveTextContent('059.GH.4511.PBM.001')
    await answerConfirm(user, 'Hapus')
    expect(apiClient.delete).toHaveBeenCalledWith('/api/v1/master-data/rows/m1')
  })

  it('switches every row of the chosen year on and reports how many changed', async () => {
    vi.mocked(apiClient.post).mockResolvedValue({ data: { active: true, fiscal_year: 2026, changed: 12, active_row_count: 173, total_row_count: 180 } })
    const user = userEvent.setup()
    open()
    await line('Rekomendasi kebijakan')

    await user.click(screen.getByRole('button', { name: 'Aktifkan semua' }))
    expect(await screen.findByRole('alertdialog', { name: 'Aktifkan semua baris (tahun 2026)?' })).toBeInTheDocument()
    await answerConfirm(user, 'Aktifkan semua')

    expect(apiClient.post).toHaveBeenCalledWith('/api/v1/master-data/rows/bulk-active', { active: true, fiscal_year: 2026 })
    expect(await screen.findByText('12 baris diaktifkan (tahun 2026). Sekarang 173 dari 180 baris aktif.')).toBeInTheDocument()
  })

  it('switches everything off for all years when "Semua tahun" is chosen, after warning what that means', async () => {
    vi.mocked(apiClient.post).mockResolvedValue({ data: { active: false, fiscal_year: null, changed: 0, active_row_count: 0, total_row_count: 180 } })
    const user = userEvent.setup()
    open(undefined, undefined, 'semua')
    await line('Rekomendasi kebijakan')

    await user.click(screen.getByRole('button', { name: 'Nonaktifkan semua' }))
    const dialog = await screen.findByRole('alertdialog', { name: 'Nonaktifkan semua baris (semua tahun)?' })
    expect(dialog).toHaveTextContent('tidak bisa memilihnya untuk pengajuan baru')
    expect(dialog).toHaveTextContent('Pengajuan yang sudah ada tidak terpengaruh')
    await answerConfirm(user, 'Nonaktifkan semua')

    expect(apiClient.post).toHaveBeenCalledWith('/api/v1/master-data/rows/bulk-active', { active: false })
    expect(await screen.findByText('Tidak ada yang berubah: semua baris semua tahun sudah nonaktif.')).toBeInTheDocument()
  })

  it('does nothing when the confirmation is cancelled', async () => {
    const user = userEvent.setup()
    open()
    await line('Rekomendasi kebijakan')

    await user.click(screen.getByRole('button', { name: 'Nonaktifkan semua' }))
    await user.click(await screen.findByRole('button', { name: 'Batal' }))

    expect(apiClient.post).not.toHaveBeenCalled()
  })
})
