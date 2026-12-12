import { useQueries, useQuery } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { errorMessage } from '../api/errors'
import { getActivities, getKros, getPrograms, getRos, type CodeLabel } from '../api/masterData'
import {
  STATUS_ORDER, countRequests, listRequests, requestStatus, roCode,
  type Category, type ListFilters, type RequestStatus,
} from '../api/reviewRequests'
import CategoryOptions from '../components/CategoryOptions'
import DraftList from '../components/DraftList'
import RequestStatusMark from '../components/RequestStatusMark'
import { jam, tanggal } from '../format'
import FilterPanel from '../components/FilterPanel'
import Pagination from '../components/Pagination'
import { useAuth } from '../hooks/useAuth'
import { useCategoryCode, useCategoryName } from '../hooks/useCategories'
import { useFilterDraft } from '../hooks/useFilterDraft'
import { useFiscalYear } from '../hooks/useFiscalYear'
import { useOpenDocument } from '../hooks/useOpenDocument'
import { usePageSize } from '../hooks/usePageSize'
import { usePageTitle } from '../hooks/usePageTitle'
import { IconLink } from '../components/IconButton'
import TableScroll from '../components/TableScroll'


type Filters = { q: string; program: string; activity: string; kro: string; ro: string; category: string; from: string; to: string }
const LEVELS = ['program', 'activity', 'kro', 'ro'] as const
/** Nama parameter URL per filter: filter dan halaman bertahan saat kembali dari rincian atau memuat ulang. */
const PARAM: Record<keyof Filters, string> = {
  q: 'cari', program: 'program', activity: 'kegiatan', kro: 'kro', ro: 'ro', category: 'kategori', from: 'dari', to: 'sampai',
}
const ALL_STATUSES = 'semua'

export default function RequestListPage() {
  const isRocan = useAuth((state) => state.user?.role) === 'rocan'
  usePageTitle('Pengajuan')
  // Nomor dan nama kategori saat diajukan, bukan urutan terbaru.
  const categoryName = useCategoryName()
  const categoryCode = useCategoryCode()
  const [params, setParams] = useSearchParams()
  // Semua status tampil lebih dulu (seperti AIREN): tab "Siap diverifikasi" sering kosong dan tampak seperti
  // tidak ada pengajuan sama sekali. `status=semua` dari tautan lama tetap dibaca.
  const defaultStatus: RequestStatus | '' = ''
  const statusParam = params.get('status')
  const status: RequestStatus | '' =
    statusParam === ALL_STATUSES ? '' : STATUS_ORDER.includes(statusParam as RequestStatus) ? (statusParam as RequestStatus) : defaultStatus
  // Tahun dari pemilih di bilah atas (berlaku di semua halaman, seperti AIREN).
  const { year: activeYear, settled } = useFiscalYear()
  const year = activeYear === undefined ? '' : String(activeYear)
  const filters = Object.fromEntries(
    (Object.keys(PARAM) as (keyof Filters)[]).map((key) => [key, params.get(PARAM[key]) ?? '']),
  ) as Filters
  const offset = Math.max(0, Number(params.get('mulai')) || 0)
  // Isian panel filter adalah draf; URL (filter yang berlaku) baru berubah setelah "Terapkan".
  const draft = useFilterDraft<Filters & { status: string }>({ ...filters, status })
  const picked = draft.draft
  const [pageSize, setPageSize] = usePageSize('pengajuan')

  /** Menulis parameter tanpa menambah riwayat: tombol Kembali tetap ke halaman sebelumnya. Nilai kosong dihapus. */
  function update(changes: Record<string, string>) {
    setParams((current) => {
      const next = new URLSearchParams(current)
      for (const [key, value] of Object.entries(changes)) {
        if (value) next.set(key, value)
        else next.delete(key)
      }
      return next
    }, { replace: true })
  }
  const setOffset = (value: number) => update({ mulai: value > 0 ? String(value) : '' })

  // Tahun diganti di bilah atas: filter hierarki dan halaman tahun sebelumnya tidak berlaku lagi.
  const shownYear = useRef(year)
  useEffect(() => {
    if (shownYear.current === year) return
    const previous = shownYear.current
    shownYear.current = year
    if (previous) update({ mulai: '', ...Object.fromEntries(LEVELS.map((level) => [PARAM[level], ''])) })
  })

  // Filter selain status dan halaman: dipakai daftar dan juga jumlah di tab status.
  const countFilters: Omit<ListFilters, 'status' | 'limit' | 'offset'> = {
    ...(year && { fiscal_year: Number(year) }),
    ...(filters.program && { program_code: filters.program }),
    ...(filters.activity && { activity_code: filters.activity }),
    ...(filters.kro && { kro_code: filters.kro }),
    ...(filters.ro && { ro_code: filters.ro }),
    ...(filters.category && { proposal_category: filters.category as Category }),
    ...(filters.from && { submitted_from: filters.from }),
    ...(filters.to && { submitted_to: filters.to }),
    ...(filters.q.trim() && { q: filters.q.trim() }),
  }
  const query: ListFilters = { ...(status && { status }), ...countFilters, limit: pageSize, offset }
  // Tunggu tahun aktif diketahui, agar daftar tidak dimuat dua kali (tanpa lalu dengan tahun).
  const requests = useQuery({ queryKey: ['requests', query], queryFn: () => listRequests(query), enabled: settled })
  // Jumlah per status untuk tab antrean ROCAN, dengan filter yang sama dengan daftar (tahun di bilah atas,
  // hierarki, kategori, tanggal): angka di tab = jumlah baris yang tampil bila tab itu dipilih.
  const counts = useQueries({
    queries: [...STATUS_ORDER, '' as const].map((item) => ({
      queryKey: ['requests', 'jumlah', item, countFilters],
      queryFn: () => countRequests({ ...countFilters, ...(item && { status: item }) }),
      enabled: isRocan && settled,
    })),
  })
  const countOf = (item: RequestStatus | '') => counts[[...STATUS_ORDER, ''].indexOf(item)]?.data ?? undefined

  // Pilihan tahun dan hierarki dari Master RO; hierarki baru bisa dipilih setelah tahun.
  const fiscalYear = Number(year)
  const programs = useQuery({ queryKey: ['master-data', 'programs', fiscalYear], queryFn: () => getPrograms(fiscalYear), enabled: !!year })
  const activities = useQuery({
    queryKey: ['master-data', 'activities', fiscalYear, picked.program],
    queryFn: () => getActivities(fiscalYear, picked.program),
    enabled: !!picked.program,
  })
  const kros = useQuery({
    queryKey: ['master-data', 'kros', fiscalYear, picked.program, picked.activity],
    queryFn: () => getKros(fiscalYear, picked.program, picked.activity),
    enabled: !!picked.activity,
  })
  const ros = useQuery({
    queryKey: ['master-data', 'ros', fiscalYear, picked.program, picked.activity, picked.kro],
    queryFn: () => getRos(fiscalYear, picked.program, picked.activity, picked.kro),
    enabled: !!picked.kro,
  })
  const options: Record<(typeof LEVELS)[number], CodeLabel[]> = {
    program: programs.data ?? [],
    activity: activities.data ?? [],
    kro: kros.data ?? [],
    ro: [...new Map((ros.data ?? []).map((row) => [row.ro.code, row.ro])).values()],
  }
  const LABEL = { program: 'Program', activity: 'Kegiatan', kro: 'KRO', ro: 'RO' }

  const rows = requests.data?.rows ?? []
  const documents = useOpenDocument()
  const total = requests.data?.total ?? null
  const filtering = Object.values(filters).some(Boolean)

  /** Mengubah satu tingkat hierarki di draf mengosongkan tingkat di bawahnya. */
  function setFilter(key: keyof Filters, value: string) {
    const changes: Partial<Filters> = { [key]: value }
    const at = LEVELS.indexOf(key as (typeof LEVELS)[number])
    if (at >= 0) for (const lower of LEVELS.slice(at + 1)) changes[lower] = ''
    draft.set(changes)
  }
  /** Menerapkan draf ke URL dan kembali ke halaman pertama. */
  function applyFilters() {
    const status = picked.status as RequestStatus | ''
    update({
      mulai: '', status: status === defaultStatus ? '' : status,
      ...Object.fromEntries((Object.keys(PARAM) as (keyof Filters)[]).map((key) => [PARAM[key], picked[key]])),
    })
  }
  function chooseStatus(value: RequestStatus | '') {
    update({ status: value === defaultStatus ? '' : value, mulai: '' })
  }
  function clearFilters() {
    update({ mulai: '', ...Object.fromEntries(Object.values(PARAM).map((name) => [name, ''])) })
    draft.reset({ ...picked, ...Object.fromEntries(Object.keys(PARAM).map((key) => [key, ''])), status })
  }

  return (
    <>
      <div className="kepala">
        <div>
          <h1>Pengajuan</h1>
          <p>{isRocan ? 'Seluruh pengajuan reviu TOR dan RAB dari Satuan Kerja.' : 'Pengajuan reviu TOR dan RAB dari unit Anda.'}</p>
        </div>
        {!isRocan && <Link className="button button-primary" to="/pengajuan/baru">Ajukan reviu</Link>}
      </div>

      {!isRocan && <DraftList />}

      {isRocan && (
        <div className="tab" role="tablist" aria-label="Status pengajuan">
          {[...STATUS_ORDER, '' as const].map((item) => (
            <button
              key={item} type="button" role="tab" aria-selected={status === item} onClick={() => chooseStatus(item)}
              aria-label={countOf(item) === undefined ? undefined : `${item ? requestStatus(item).label : 'Semua'}, ${countOf(item)} pengajuan`}
            >
              {item ? requestStatus(item).label : 'Semua'}
              {countOf(item) !== undefined && <span className="jumlah" aria-hidden="true">{countOf(item)}</span>}
            </button>
          ))}
        </div>
      )}

      <FilterPanel title="pengajuan" active={filtering} changed={draft.changed} onApply={applyFilters} onClear={clearFilters}>
        <div className="field">
          <label htmlFor="cari-pengajuan">Cari judul atau nama</label>
          <input id="cari-pengajuan" type="search" value={picked.q} onChange={(event) => setFilter('q', event.target.value)} />
        </div>
        {!isRocan && (
          <div className="field">
            <label htmlFor="saring-status">Status</label>
            <select id="saring-status" value={picked.status} onChange={(event) => draft.set({ status: event.target.value })}>
              <option value="">Semua status</option>
              {STATUS_ORDER.map((item) => <option key={item} value={item}>{requestStatus(item).label}</option>)}
            </select>
          </div>
        )}
        {LEVELS.map((level, index) => {
          const parent = index === 0 ? year : picked[LEVELS[index - 1]]
          return (
            <div className="field" key={level}>
              <label htmlFor={`saring-${level}`}>{LABEL[level]}</label>
              <select id={`saring-${level}`} value={picked[level]} disabled={!parent} onChange={(event) => setFilter(level, event.target.value)}>
                <option value="">Semua</option>
                {options[level].map((item) => <option key={item.code} value={item.code}>{item.code} – {item.name}</option>)}
              </select>
            </div>
          )
        })}
        <div className="field">
          <label htmlFor="saring-kategori">Kategori</label>
          <select id="saring-kategori" value={picked.category} onChange={(event) => setFilter('category', event.target.value)}>
            <option value="">Semua</option>
            <CategoryOptions />
          </select>
        </div>
        <div className="field">
          <label htmlFor="saring-dari">Diajukan sejak</label>
          <input id="saring-dari" type="date" value={picked.from} onChange={(event) => setFilter('from', event.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="saring-sampai">Diajukan sampai</label>
          <input id="saring-sampai" type="date" value={picked.to} onChange={(event) => setFilter('to', event.target.value)} />
        </div>
        {!year && <p className="redup">Penyaringan per Program, Kegiatan, KRO, atau RO tersedia setelah ada tahun anggaran.</p>}
      </FilterPanel>

      {requests.isError && <p className="pesan-error" role="alert">{errorMessage(requests.error)}</p>}
      {requests.isPending && <p className="redup">Memuat pengajuan…</p>}
      {requests.isSuccess && rows.length === 0 && (
        <p className="kosong">
          {filtering
            ? 'Tidak ada pengajuan yang cocok dengan filter. Ubah atau hapus filter.'
            : isRocan || status
            ? 'Tidak ada pengajuan dengan status ini.'
            : 'Belum ada pengajuan. Ajukan reviu TOR dan RAB pertama Anda.'}
        </p>
      )}

      {rows.length > 0 && (
        <TableScroll>
          <table className="table">
            <thead>
              <tr>
                <th>No</th>{isRocan && <th>Satuan Kerja</th>}<th>Usulan</th><th>Rincian Output</th><th>Kategori</th>
                <th>Dokumen</th><th>Status</th><th>Diajukan</th><th className="kol-aksi">Aksi</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((item, index) => (
                <tr key={item.id}>
                  <td className="redup">{offset + index + 1}</td>
                  {isRocan && <td>{item.hierarchy_snapshot?.unit_eselon2_name ?? '–'}<small className="redup">{item.hierarchy_snapshot?.unit_eselon1_name}</small></td>}
                  <td>
                    <Link to={`/pengajuan/${item.id}`}>{item.title}</Link>
                  </td>
                  <td><span className="kode">{roCode(item)}</span><small className="redup">{item.hierarchy_snapshot?.ro_name}</small></td>
                  <td><span className="kode">{categoryCode(item.proposal_category, item.category_snapshot)}</span> <span className="redup">{categoryName(item.proposal_category, item.category_snapshot)}</span></td>
                  <td>
                    <div className="dokumen-tautan">
                      {(['tor', 'rab'] as const).map((kind) => (
                        <button key={kind} type="button" className="button-polos" title={item[`${kind}_filename`]} onClick={() => documents.open(item.id, kind)}>
                          <span className="kode">{kind.toUpperCase()}</span> <span className="dokumen-nama">{item[`${kind}_filename`]}</span>
                        </button>
                      ))}
                    </div>
                  </td>
                  <td><RequestStatusMark request={item} /></td>
                  <td className="nowrap">{tanggal(item.submitted_at)}<small>{jam(item.submitted_at)}</small></td>
                  <td className="kol-aksi"><IconLink icon="mata" to={`/pengajuan/${item.id}`} label={`Lihat detail ${item.title}`} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableScroll>
      )}

      {documents.error && <p className="pesan-error" role="alert">{documents.error}</p>}
      <Pagination
        offset={offset} shown={rows.length} total={total} pageSize={pageSize} onChange={setOffset}
        onPageSize={(size) => { setPageSize(size); setOffset(0) }}
      />
    </>
  )
}
