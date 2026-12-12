import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '../../api/client'
import { request } from '../../test-fixtures'
import { renderAt, testUser } from '../../test-utils'
import YearSelect from '../../components/YearSelect'
import DashboardPage from '../DashboardPage'

vi.mock('../../api/client')

const YEARS = [{ fiscal_year: 2026, active_row_count: 1 }, { fiscal_year: 2027, active_row_count: 670 }]

const ROCAN_DATA = {
  fiscal_year: 2027,
  requests: { total: 3, menunggu_verifikasi: 1, lolos: 1, tidak_lolos: 1, dalam_proses: 1 },
  master_data: {
    checklist: { total: 41, active: 41, inactive: 0 },
    reference_documents: { total: 10, active: 9, inactive: 1 },
    categories: { total: 4, active: 4, inactive: 0 },
    master_ro: { total: 670, active: 670, inactive: 0 },
  },
  units: [{
    unit_eselon1_code: '07', unit_eselon1_name: 'Ditjen Komunikasi Publik', unit_eselon2_code: '05',
    unit_eselon2_name: 'DIREKTORAT INFORMASI PUBLIK', total: 3, lolos: 1, tidak_lolos: 1, dalam_proses: 1,
  }],
  daily: [{ date: '2026-11-18', count: 2 }],
}

function open({ years = YEARS, data = ROCAN_DATA, role = 'rocan' as const as 'rocan' | 'satker', latest = [] as unknown[] } = {}) {
  vi.mocked(apiClient.get).mockImplementation(async (url: string) => {
    if (url.endsWith('/fiscal-years')) return { data: years }
    if (url === '/api/v1/dashboard') return { data }
    if (url === '/api/v1/review-requests') return { data: latest, headers: { 'x-total-count': String(latest.length) } }
    throw new Error(`unexpected ${url}`)
  })
  // Pemilih tahun ada di bilah atas Shell; dipasang di sini agar tes bisa memakainya.
  return renderAt(<><YearSelect /><DashboardPage /></>, { user: testUser(role) })
}

const dashboardCalls = () => vi.mocked(apiClient.get).mock.calls.filter(([url]) => url === '/api/v1/dashboard')

describe('DashboardPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    // Grafik berakhir "hari ini": tetapkan tanggalnya agar 18 Nov masuk rentang 30 hari.
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date('2026-11-21T03:00:00Z'))
  })
  afterEach(() => vi.useRealTimers())

  it('shows proposal and master-data cards for the latest fiscal year', async () => {
    open()

    expect(await screen.findByRole('group', { name: 'Total pengajuan' })).toHaveTextContent('3')
    expect(screen.getByRole('group', { name: 'Menunggu verifikasi' })).toHaveTextContent('1')
    expect(screen.getByRole('group', { name: 'Lolos' })).toHaveTextContent('1')
    expect(screen.getByRole('group', { name: 'Tidak lolos' })).toHaveTextContent('1')
    expect(screen.getByRole('group', { name: 'Dokumen acuan' })).toHaveTextContent('9 aktif · 1 nonaktif')
    expect(screen.getByRole('group', { name: 'Master RO' })).toHaveTextContent('670 aktif · 0 nonaktif')
    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/dashboard', { params: { fiscal_year: 2027 } })
    expect(screen.getByLabelText('Tahun anggaran')).toHaveValue('2027')
  })

  it('lists each satuan kerja with its counts', async () => {
    open()

    const row = (await screen.findByText('DIREKTORAT INFORMASI PUBLIK')).closest('tr')!
    expect(within(row).getByText('Ditjen Komunikasi Publik')).toBeInTheDocument()
    expect([...row.querySelectorAll('td')].slice(1).map((cell) => cell.textContent)).toEqual(['3', '1', '1', '1'])
  })

  it('asks again when another fiscal year is chosen', async () => {
    const user = userEvent.setup()
    open()
    await screen.findByRole('group', { name: 'Total pengajuan' })

    await user.selectOptions(screen.getByLabelText('Tahun anggaran'), '2026')

    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/dashboard', { params: { fiscal_year: 2026 } })
  })

  it('summarises every fiscal year when "Semua tahun" is chosen', async () => {
    const user = userEvent.setup()
    open()
    await screen.findByRole('group', { name: 'Total pengajuan' })

    await user.selectOptions(screen.getByLabelText('Tahun anggaran'), 'semua')

    expect(dashboardCalls().at(-1)).toEqual(['/api/v1/dashboard', { params: { fiscal_year: undefined } }])  // axios tidak mengirim nilai kosong
    expect(screen.getByText(/Ringkasan semua tahun anggaran/)).toBeInTheDocument()
  })

  it('switches the chart period without asking the server again', async () => {
    const user = userEvent.setup()
    open()
    expect(await screen.findByRole('img', { name: 'Jumlah pengajuan baru per tanggal' })).toBeInTheDocument()
    const calls = dashboardCalls().length

    await user.click(screen.getByRole('tab', { name: 'Per bulan' }))

    expect(screen.getByRole('tab', { name: 'Per bulan' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('img', { name: 'Jumlah pengajuan baru per bulan' })).toBeInTheDocument()
    expect(dashboardCalls()).toHaveLength(calls)
  })

  it('says so when there is no fiscal year yet', async () => {
    open({ years: [] })

    expect(await screen.findByText('Belum ada tahun anggaran. Tambahkan baris Master RO lebih dulu.')).toBeInTheDocument()
    expect(dashboardCalls()).toHaveLength(0)
  })

  it('shows the empty-year text in the unit table', async () => {
    open({ data: { ...ROCAN_DATA, units: [], daily: [] } })

    expect(await screen.findByText('Belum ada pengajuan pada tahun ini.')).toBeInTheDocument()
    expect(screen.getByText('Belum ada pengajuan baru pada rentang ini.')).toBeInTheDocument()
  })

  it('shows Satker only their proposal cards and chart', async () => {
    open({ role: 'satker', data: { ...ROCAN_DATA, master_data: null, units: null } as never })

    expect(await screen.findByRole('group', { name: 'Total pengajuan' })).toHaveTextContent('3')
    expect(screen.queryByRole('heading', { name: 'Data master' })).not.toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Ringkasan per satuan kerja' })).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Jumlah pengajuan' })).toBeInTheDocument()
  })

  it('shows the share of decided requests that passed and failed', async () => {
    open()
    expect(await screen.findByRole('group', { name: 'Lolos' })).toHaveTextContent('50% dari yang sudah diputuskan')
    expect(screen.getByRole('group', { name: 'Tidak lolos' })).toHaveTextContent('50% dari yang sudah diputuskan')
  })

  it('shows Satker their latest request of the year with its stage and status', async () => {
    const last = request({ id: 'r9', title: 'Literasi digital', version_number: 2, status: 'siap_diverifikasi' })
    open({ role: 'satker', data: { ...ROCAN_DATA, master_data: null, units: null } as never, latest: [last] })

    const card = (await screen.findByRole('heading', { name: 'Pengajuan terakhir' })).closest('section')!
    expect(within(card).getByRole('link', { name: 'Literasi digital' })).toHaveAttribute('href', '/pengajuan/r9')
    expect(within(card).getByText('Perbaikan 1')).toBeInTheDocument()
    expect(within(card).getByText('Siap diverifikasi')).toBeInTheDocument()
    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/review-requests', { params: { fiscal_year: 2027, limit: 1, offset: 0 } })
  })
})
