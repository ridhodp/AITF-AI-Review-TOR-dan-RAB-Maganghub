import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { errorMessage } from '../api/errors'
import {
  createRows, deleteRow, listRows, setAllRowsActive, setRowActive, updateRow,
  type HierarchyLevel, type MasterRORowAdmin, type MasterROInput, type UnitRef,
} from '../api/masterData'
import DataTable from '../components/DataTable'
import FilterPanel from '../components/FilterPanel'
import { useFilterDraft } from '../hooks/useFilterDraft'
import { useFiscalYear } from '../hooks/useFiscalYear'
import IconButton from '../components/IconButton'
import Pagination from '../components/Pagination'
import Panel from '../components/Panel'
import StatusMark from '../components/StatusMark'
import Switch from '../components/Switch'
import UnitMultiSelect from '../components/UnitMultiSelect'
import UnitSelect from '../components/UnitSelect'
import { useConfirm } from '../hooks/useConfirm'
import { jam, tanggal } from '../format'
import { usePageSize } from '../hooks/usePageSize'
import { usePageTitle } from '../hooks/usePageTitle'
import HierarchyFields from './MasterROHierarchy'
import { STRUCTURE_KEY, choicesReady, emptyChoices, fromRow, type Choices } from './masterROChoices'
import './MasterROPage.css'

const KEY = ['master-ro-rows']
const FORM_TITLE = { new: 'Tambah RO', edit: 'Ubah RO' } as const

const roCode = (row: MasterRORowAdmin) => [row.program.code, row.activity.code, row.kro.code, row.ro.code].join('.')

/** undefined: panel tertutup. */
type Editing = { mode: 'new' } | { mode: 'edit'; row: MasterRORowAdmin }

/** Tahun baris: tahun baris itu saat diubah, selain itu tahun yang dipilih di bilah atas (tidak diisi manual). */
function RowForm({ editing, year, onDone, onClose }: { editing: Editing; year: number; onDone: (notice: string) => void; onClose: () => void }) {
  const queryClient = useQueryClient()
  const source = editing.mode === 'edit' ? editing.row : null
  const [choices, setChoices] = useState<Choices>(() => (source ? fromRow(source) : emptyChoices))
  const hierarchyReady = choicesReady(choices)
  const [unit, setUnit] = useState({ eselon1: source?.unit_eselon1.code ?? '', eselon2: source?.unit_eselon2.code ?? '' })
  // Tambah: satu atau lebih satuan kerja. Ubah: tepat satu.
  const [units, setUnits] = useState<UnitRef[]>([])
  const hasUnit = editing.mode === 'edit' ? !!(unit.eselon1 && unit.eselon2) : units.length > 0
  const save = useMutation({
    mutationFn: async (base: MasterROInput) => {
      if (editing.mode === 'edit') {
        await updateRow(editing.row.id, { ...base, unit_eselon1_code: unit.eselon1, unit_eselon2_code: unit.eselon2 })
        return 1
      }
      return (await createRows({ ...base, units })).length
    },
    onSuccess: (count) => {
      queryClient.invalidateQueries({ queryKey: KEY })
      queryClient.invalidateQueries({ queryKey: STRUCTURE_KEY })
      onDone(editing.mode === 'edit'
        ? 'Perubahan RO disimpan.'
        : `${count > 1 ? `RO ditambahkan untuk ${count} satuan kerja` : 'RO ditambahkan'} dan masih tersembunyi. Aktifkan agar bisa dipilih saat pengajuan.`)
    },
  })

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (save.isPending || save.isSuccess || !hierarchyReady || !hasUnit) return
    const pair = (level: HierarchyLevel) => ({ code: choices[level].code.trim(), name: choices[level].name.trim() })
    save.mutate({ fiscal_year: year, program: pair('program'), activity: pair('activity'), kro: pair('kro'), ro: pair('ro') })
  }

  return (
    <Panel title={FORM_TITLE[editing.mode]} onClose={onClose}>
      <form className="formulir master-ro-form" onSubmit={submit}>
        <div className="master-ro-context">
          <strong>Tahun anggaran {year}</strong>
          {source && <p className="redup">RO dipilih <span className="kode">{roCode(source)}</span> · {source.ro.name} · {source.unit_eselon2.name}</p>}
          {editing.mode === 'edit' && <p className="redup">Hanya baris ini yang berubah. Untuk mengubah kode atau nama di semua baris, pakai ✎ di bawah pilihan.</p>}
        </div>
        <fieldset>
          <legend>Program, Kegiatan, KRO, dan RO</legend>
          <HierarchyFields year={year} choices={choices} onChange={setChoices} />
        </fieldset>
        {editing.mode === 'edit'
          ? <fieldset>
              <legend>Satuan kerja pelaksana</legend>
              <UnitSelect eselon1={unit.eselon1} eselon2={unit.eselon2} onChange={(eselon1, eselon2) => setUnit({ eselon1, eselon2 })} />
            </fieldset>
          : <UnitMultiSelect value={units} onChange={setUnits} />}
        {save.isError && <p className="pesan-error" role="alert">{errorMessage(save.error)}</p>}
        <div className="aksi master-ro-footer">
          <button type="button" className="button" onClick={onClose}>Batal</button>
          <button className="button button-primary" disabled={save.isPending || save.isSuccess || !hierarchyReady || !hasUnit}>
            {editing.mode === 'edit' ? 'Simpan perubahan' : 'Simpan RO baru'}
          </button>
        </div>
      </form>
    </Panel>
  )
}

export default function MasterROPage() {
  usePageTitle('Master RO')
  const queryClient = useQueryClient()
  const [confirmDialog, confirm] = useConfirm()
  // Tahun dari pemilih di bilah atas; "Semua tahun" menampilkan semua baris dari semua tahun.
  const { year } = useFiscalYear()
  const [active, setActive] = useState('')
  const [search, setSearch] = useState('')
  const [offset, setOffset] = useState(0)
  // Tahun diganti di bilah atas: kembali ke halaman pertama.
  const [shownYear, setShownYear] = useState(year)
  if (shownYear !== year) {
    setShownYear(year)
    setOffset(0)
  }
  const filter = useFilterDraft({ search, active })
  const [pageSize, setPageSize] = usePageSize('master-ro')
  const [editing, setEditing] = useState<Editing | undefined>(undefined)
  const [notice, setNotice] = useState('')

  const filters = {
    ...(year !== undefined && { fiscal_year: year }),
    ...(active && { is_active: active === 'true' }),
    ...(search.trim() && { q: search.trim() }),
    limit: pageSize,
    offset,
  }
  const rows = useQuery({ queryKey: [...KEY, filters], queryFn: () => listRows(filters) })

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: KEY })
    queryClient.invalidateQueries({ queryKey: ['master-data'] })
  }
  const toggle = useMutation({ mutationFn: (row: MasterRORowAdmin) => setRowActive(row.id, !row.is_active), onSuccess: refresh })
  const remove = useMutation({ mutationFn: (row: MasterRORowAdmin) => deleteRow(row.id), onSuccess: refresh })
  // Cakupan "semua" mengikuti tahun di bilah atas; "Semua tahun" berlaku untuk semua tahun.
  const scope = year !== undefined ? `tahun ${year}` : 'semua tahun'
  const bulk = useMutation({
    mutationFn: (active: boolean) => setAllRowsActive(active, year),
    onSuccess: (result) => {
      const done = result.active ? 'diaktifkan' : 'dinonaktifkan'
      setNotice(result.changed
        ? `${result.changed} baris ${done} (${scope}). Sekarang ${result.active_row_count} dari ${result.total_row_count} baris aktif.`
        : `Tidak ada yang berubah: semua baris ${scope} sudah ${result.active ? 'aktif' : 'nonaktif'}.`)
      refresh()
    },
  })

  const list = rows.data?.rows ?? []
  const total = rows.data?.total ?? null
  async function confirmDelete(row: MasterRORowAdmin) {
    if (await confirm({
      title: 'Hapus baris Master RO?',
      message: <p><strong>{roCode(row)}</strong> ({row.unit_eselon2.name}, {row.fiscal_year}). Baris yang dihapus tidak bisa dikembalikan.</p>,
      confirmLabel: 'Hapus', danger: true,
    })) remove.mutate(row)
  }

  async function confirmBulk(active: boolean) {
    if (await confirm({
      title: active ? `Aktifkan semua baris (${scope})?` : `Nonaktifkan semua baris (${scope})?`,
      message: active
        ? <p>Semua baris Master RO {scope} akan muncul di pilihan Satuan Kerja.</p>
        : <p>Semua baris Master RO {scope} disembunyikan: Satuan Kerja tidak bisa memilihnya untuk pengajuan baru. Pengajuan yang sudah ada tidak terpengaruh, dan baris bisa diaktifkan lagi.</p>,
      confirmLabel: active ? 'Aktifkan semua' : 'Nonaktifkan semua', danger: !active,
    })) bulk.mutate(active)
  }

  const errors = [rows, toggle, remove, bulk].filter((item) => item.isError)

  return (
    <>
      <div className="kepala">
        <div>
          <h1>Master RO</h1>
          <p>Daftar RO {year !== undefined ? `tahun anggaran ${year}` : 'semua tahun anggaran'} (pilih tahun di bilah atas) yang bisa dipilih Satuan Kerja saat mengajukan. Baris baru tersembunyi sampai diaktifkan.</p>
        </div>
        <div className="aksi">
          <button type="button" className="button" disabled={bulk.isPending} onClick={() => confirmBulk(true)}>Aktifkan semua</button>
          <button type="button" className="button" disabled={bulk.isPending} onClick={() => confirmBulk(false)}>Nonaktifkan semua</button>
          {/* Baris baru memakai tahun di bilah atas; "Semua tahun" tidak menunjuk satu tahun. */}
          <button
            type="button" className="button button-primary" disabled={year === undefined}
            title={year === undefined ? 'Pilih tahun anggaran di bilah atas untuk menambah RO.' : undefined}
            onClick={() => { setNotice(''); setEditing({ mode: 'new' }) }}
          >
            Tambah RO
          </button>
        </div>
      </div>

      <FilterPanel
        title="Master RO" active={!!active || !!search} changed={filter.changed}
        onApply={() => { setSearch(filter.draft.search); setActive(filter.draft.active); setOffset(0) }}
        onClear={() => { setSearch(''); setActive(''); filter.reset({ search: '', active: '' }); setOffset(0) }}
      >
        <div className="field">
          <label htmlFor="cari-master-ro">Cari kode atau nama</label>
          <input id="cari-master-ro" type="search" value={filter.draft.search} onChange={(event) => filter.set({ search: event.target.value })} />
        </div>
        <div className="field">
          <label htmlFor="saring-status">Status</label>
          <select id="saring-status" value={filter.draft.active} onChange={(event) => filter.set({ active: event.target.value })}>
            <option value="">Semua</option>
            <option value="true">Aktif</option>
            <option value="false">Tersembunyi</option>
          </select>
        </div>
      </FilterPanel>

      {notice && <p className="pesan-ok" role="status" style={{ marginBottom: '1rem' }}>{notice}</p>}
      {errors.map((item, index) => <p key={index} className="pesan-error" role="alert">{errorMessage(item.error)}</p>)}
      {rows.isPending && <p className="redup">Memuat Master RO…</p>}
      {rows.isSuccess && list.length === 0 && <div className="kosong"><p>Belum ada RO yang cocok. Pilih “Tambah RO” untuk membuat RO baru.</p></div>}

      {list.length > 0 && (
        <DataTable
          numbered offset={offset} rows={list} rowKey={(row) => row.id} className="tabel-lebar"
          columns={[
            { id: 'kodeProgram', header: 'Kode Program', className: 'kode kol-kode', sortValue: (row) => row.program.code, cell: (row) => row.program.code },
            { id: 'program', header: 'Program', className: 'kol-s', sortValue: (row) => row.program.name, cell: (row) => row.program.name },
            { id: 'kodeKegiatan', header: 'Kode Kegiatan', className: 'kode kol-kode', sortValue: (row) => row.activity.code, cell: (row) => row.activity.code },
            { id: 'kegiatan', header: 'Kegiatan', className: 'kol-m', sortValue: (row) => row.activity.name, cell: (row) => row.activity.name },
            { id: 'kodeKro', header: 'Kode KRO', className: 'kode kol-kode', sortValue: (row) => row.kro.code, cell: (row) => row.kro.code },
            { id: 'kro', header: 'KRO', className: 'kol-s', sortValue: (row) => row.kro.name, cell: (row) => row.kro.name },
            { id: 'kodeRo', header: 'Kode RO', className: 'kode kol-kode', sortValue: (row) => row.ro.code, cell: (row) => row.ro.code },
            { id: 'ro', header: 'RO', className: 'kolom-sorot kol-l', sortValue: (row) => row.ro.name, cell: (row) => row.ro.name },
            { id: 'unit', header: 'Satuan kerja', className: 'kol-s', sortValue: (row) => row.unit_eselon2.name, cell: (row) => <>{row.unit_eselon2.name}<small>{row.unit_eselon1.name}</small></> },
            { id: 'tahun', header: 'Tahun', className: 'kode kol-kode', sortValue: (row) => row.fiscal_year, cell: (row) => row.fiscal_year },
            {
              id: 'status', header: 'Status', sortValue: (row) => (row.is_active ? 0 : 1),
              cell: (row) => <><StatusMark tone={row.is_active ? 'ok' : 'idle'} label={row.is_active ? 'Aktif' : 'Tersembunyi'} />{row.in_use && <small>Dipakai pengajuan</small>}</>,
            },
            { id: 'dibuatOleh', header: 'Diinput Oleh', className: 'kol-kode', sortValue: (row) => row.created_by_username, cell: (row) => row.created_by_username ?? <span className="redup">—</span> },
            { id: 'dibuat', header: 'Tanggal Input', className: 'kol-kode', sortValue: (row) => row.created_at, cell: (row) => <>{tanggal(row.created_at)}<small>{jam(row.created_at)}</small></> },            {
              id: 'aksi', header: 'Aksi', className: 'kol-aksi',
              cell: (row) => (
                <div className="aksi aksi-ikon">
                  <Switch checked={row.is_active} label={`Aktif: ${roCode(row)} (${row.unit_eselon2.name})`} disabled={toggle.isPending} onChange={() => toggle.mutate(row)} />
                  <IconButton
                    icon="ubah" label="Ubah RO" disabled={row.in_use}
                    title={row.in_use ? 'Sudah dipakai pengajuan; hanya bisa disembunyikan' : undefined}
                    onClick={() => { setNotice(''); setEditing({ mode: 'edit', row }) }}
                  />
                  <IconButton
                    icon="hapus" label="Hapus" danger disabled={row.in_use || remove.isPending}
                    title={row.in_use ? 'Sudah dipakai pengajuan; hanya bisa disembunyikan' : undefined} onClick={() => confirmDelete(row)}
                  />
                </div>
              ),
            },
          ]}
        />
      )}

      <Pagination
        offset={offset} shown={list.length} total={total} pageSize={pageSize} onChange={setOffset}
        onPageSize={(size) => { setPageSize(size); setOffset(0) }}
      />

      {confirmDialog}
      {editing && (
        <RowForm
          editing={editing}
          year={editing.mode === 'edit' ? editing.row.fiscal_year : year ?? 0}
          onDone={(message) => { setNotice(message); setEditing(undefined) }} onClose={() => setEditing(undefined)}
        />
      )}
    </>
  )
}
