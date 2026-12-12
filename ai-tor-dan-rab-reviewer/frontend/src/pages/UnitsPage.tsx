import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { errorMessage } from '../api/errors'
import { deleteEselon1, deleteEselon2, formatEselon2Code, listUnits, saveEselon1, saveEselon2, UNITS_KEY, type Eselon1, type Eselon2 } from '../api/units'
import DataTable from '../components/DataTable'
import FilterPanel from '../components/FilterPanel'
import { useFilterDraft } from '../hooks/useFilterDraft'
import IconButton from '../components/IconButton'
import Pagination from '../components/Pagination'
import Panel from '../components/Panel'
import { useConfirm } from '../hooks/useConfirm'
import { usePageSize } from '../hooks/usePageSize'
import { usePageTitle } from '../hooks/usePageTitle'
import './UnitsPage.css'

/** Tanpa `unit`: tambah. `eselon1Id`: unit kerja yang dipilih lebih dulu untuk satuan kerja baru. */
type Editing = { level: 1; unit?: Eselon1 } | { level: 2; unit?: Eselon2; eselon1Id?: string }

function UnitForm({ editing, units, onClose }: { editing: Editing; units: Eselon1[]; onClose: () => void }) {
  const queryClient = useQueryClient()
  const [codeError, setCodeError] = useState('')
  const [code, setCode] = useState(editing.unit?.code ?? '')
  const [parentId, setParentId] = useState(editing.level === 2 ? (editing.unit?.eselon1_id ?? editing.eselon1Id ?? '') : '')
  const parent = units.find((unit) => unit.id === parentId)
  const codePattern = editing.level === 1 ? /^[0-9]{2}$/ : /^[0-9]{2}(\.[0-9]{2})?$/
  const displayCode = parent && codePattern.test(code.trim()) ? formatEselon2Code(parent.code, code.trim()) : ''
  const codeHelp = editing.level === 1 ? 'Gunakan dua digit, misalnya 01.' : 'Gunakan dua digit atau kode lengkap, misalnya 02 atau 01.02.'
  const save = useMutation({
    mutationFn: (form: FormData): Promise<unknown> => {
      const text = (name: string) => String(form.get(name) ?? '').trim()
      const input = { code: text('code'), name: text('name') }
      return editing.level === 1
        ? saveEselon1(input, editing.unit?.id)
        : saveEselon2({ ...input, eselon1_id: text('eselon1_id') }, editing.unit?.id)
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: UNITS_KEY })
      onClose()
    },
  })
  const noun = editing.level === 1 ? 'unit kerja' : 'satuan kerja'

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    if (!codePattern.test(String(form.get('code') ?? '').trim())) {
      setCodeError(codeHelp)
      return
    }
    if (!save.isPending) save.mutate(form)
  }

  return (
    <Panel title={`${editing.unit ? 'Ubah' : 'Tambah'} ${noun}`} onClose={onClose}>
      <form className="formulir" onSubmit={submit}>
        {editing.level === 2 && (
          <div className="field">
            <label htmlFor="eselon1_id">Unit kerja (Eselon I)</label>
            <select id="eselon1_id" name="eselon1_id" required value={parentId} onChange={(event) => setParentId(event.target.value)}>
              <option value="" disabled>Pilih unit kerja</option>
              {units.map((unit) => <option key={unit.id} value={unit.id}>{unit.code} — {unit.name}</option>)}
            </select>
          </div>
        )}
        <div className="field">
          <label htmlFor="code">Kode</label>
          <input id="code" name="code" className="kode" inputMode={editing.level === 1 ? 'numeric' : 'decimal'}
            maxLength={50} required value={code} onChange={(event) => { setCode(event.target.value); setCodeError('') }}
            aria-invalid={!!codeError} aria-describedby="unit-code-help" />
          <small id="unit-code-help">
            {codeHelp} {editing.level === 2 ? 'Kode harus unik di unit kerjanya.' : 'Kode harus unik.'}
            {displayCode && <> Kode di daftar <strong className="kode">{displayCode}</strong>.</>}
          </small>
          {codeError && <p className="pesan-error" role="alert">{codeError}</p>}
        </div>
        <div className="field">
          <label htmlFor="name">Nama</label>
          <input id="name" name="name" maxLength={255} required defaultValue={editing.unit?.name} />
        </div>
        {editing.unit && <p className="redup">Akun Satuan Kerja dan baris Master RO dengan {noun} ini ikut diperbarui.</p>}
        {save.isError && <p className="pesan-error" role="alert">{errorMessage(save.error)}</p>}
        <div className="aksi">
          <button className="button button-primary" disabled={save.isPending}>Simpan</button>
        </div>
      </form>
    </Panel>
  )
}

export default function UnitsPage() {
  usePageTitle('Satuan kerja')
  const queryClient = useQueryClient()
  const units = useQuery({ queryKey: UNITS_KEY, queryFn: listUnits })
  const [confirmDialog, confirm] = useConfirm()
  const remove = useMutation({
    mutationFn: (target: { level: 1 | 2; id: string }) => (target.level === 1 ? deleteEselon1(target.id) : deleteEselon2(target.id)),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: UNITS_KEY }),
  })
  async function confirmDelete(level: 1 | 2, unit: Eselon1 | Eselon2, code = unit.code) {
    const noun = level === 1 ? 'unit kerja' : 'satuan kerja'
    if (await confirm({
      title: `Hapus ${noun}?`,
      message: <p><strong>{code} – {unit.name}</strong> dihapus permanen. {noun[0].toUpperCase() + noun.slice(1)} yang masih dipakai akun atau Master RO tidak bisa dihapus.</p>,
      confirmLabel: 'Hapus', danger: true,
    })) remove.mutate({ level, id: unit.id })
  }
  const [editing, setEditing] = useState<Editing | undefined>(undefined)
  const [search, setSearch] = useState('')
  const [expanded, setExpanded] = useState<Record<string, boolean>>({})
  const [offset, setOffset] = useState(0)
  const filter = useFilterDraft({ search })
  const [pageSize, setPageSize] = usePageSize('satuan-kerja')
  const list = units.data ?? []

  const needle = search.trim().toLowerCase()
  const matches = (unit: Eselon1 | Eselon2) => unit.code.toLowerCase().includes(needle) || unit.name.toLowerCase().includes(needle)
  const childrenFor = (unit: Eselon1) => !needle || matches(unit) ? unit.eselon2 : unit.eselon2.filter(
    (child) => matches(child) || formatEselon2Code(unit.code, child.code).toLowerCase().includes(needle),
  )
  const shown = list.filter((unit) => matches(unit) || childrenFor(unit).length > 0)
  const pageOffset = Math.min(offset, Math.max(0, Math.ceil(shown.length / pageSize) - 1) * pageSize)
  const page = shown.slice(pageOffset, pageOffset + pageSize)
  const isExpanded = (unit: Eselon1) => expanded[unit.id] ?? Boolean(needle)
  function applySearch(value: string) {
    setSearch(value)
    setExpanded({})
    setOffset(0)
  }

  return (
    <>
      <div className="kepala">
        <div>
          <h1>Satuan kerja</h1>
          <p>Unit kerja (Eselon I) dan satuan kerja (Eselon II) di bawahnya. Dipakai saat membuat akun Satuan Kerja dan mengisi Master RO.</p>
        </div>
        <div className="aksi">
          <button type="button" className="button" onClick={() => setEditing({ level: 1 })}>Tambah unit kerja</button>
          <button type="button" className="button button-primary" disabled={!list.length} onClick={() => setEditing({ level: 2 })}>
            Tambah satuan kerja
          </button>
        </div>
      </div>

      {units.isError && <p className="pesan-error" role="alert">{errorMessage(units.error)}</p>}
      {remove.isError && <p className="pesan-error" role="alert">{errorMessage(remove.error)}</p>}
      {units.isPending && <p className="redup">Memuat satuan kerja…</p>}
      {units.isSuccess && !list.length && <p className="kosong">Belum ada unit kerja. Mulai dengan “Tambah unit kerja”.</p>}

      {list.length > 0 && (
        <FilterPanel
          title="satuan kerja" active={!!search} changed={filter.changed}
          onApply={() => applySearch(filter.draft.search)}
          onClear={() => { applySearch(''); filter.reset({ search: '' }) }}
        >
          <div className="field">
            <label htmlFor="cari-unit">Cari kode atau nama</label>
            <input id="cari-unit" type="search" value={filter.draft.search} onChange={(event) => filter.set({ search: event.target.value })} />
          </div>
        </FilterPanel>
      )}
      {list.length > 0 && !shown.length && <p className="kosong">Tidak ada unit yang cocok dengan pencarian.</p>}

      {page.length > 0 && (
        <DataTable
          numbered offset={pageOffset} rows={page} rowKey={(unit) => unit.id}
          rowDetail={(unit) => isExpanded(unit) && childrenFor(unit).length > 0 && (
            <ul className="unit-children" aria-label={`Satuan kerja di ${unit.name}`}>
              {childrenFor(unit).map((child) => {
                const code = formatEselon2Code(unit.code, child.code)
                return (
                  <li key={child.id} className="unit-child">
                    <span className="kode">{code}</span>
                    <span>{child.name}</span>
                    <div className="aksi aksi-ikon">
                      <IconButton icon="ubah" label={`Ubah ${child.name}`} onClick={() => setEditing({ level: 2, unit: child })} />
                      <IconButton icon="hapus" label={`Hapus ${child.name}`} danger disabled={remove.isPending} onClick={() => confirmDelete(2, child, code)} />
                    </div>
                  </li>
                )
              })}
            </ul>
          )}
          columns={[
            {
              id: 'kode1', header: 'Kode UKE I', className: 'kode', sortValue: (unit) => unit.code,
              cell: (unit) => childrenFor(unit).length > 0
                ? <button type="button" className="button unit-expand kode" aria-expanded={isExpanded(unit)}
                    aria-label={`${unit.code} — Satuan kerja di ${unit.name}`}
                    onClick={() => setExpanded((current) => ({ ...current, [unit.id]: !isExpanded(unit) }))}>
                    <span aria-hidden="true">{isExpanded(unit) ? '▾' : '▸'}</span> {unit.code}
                  </button>
                : unit.code,
            },
            { id: 'unit', header: 'Unit kerja (Eselon I)', sortValue: (unit) => unit.name, cell: (unit) => unit.name },
            {
              id: 'satker', header: 'Satuan kerja (Eselon II)',
              cell: (unit) => childrenFor(unit).length > 0
                ? `${childrenFor(unit).length} satuan kerja`
                : <span className="redup">Belum ada satuan kerja</span>,
            },
            {
              id: 'aksi', header: 'Tindakan',
              cell: (unit) => (
                <div className="aksi aksi-ikon">
                  <IconButton icon="ubah" label={`Ubah unit kerja ${unit.name}`} tooltip="Ubah Eselon I"
                    onClick={() => setEditing({ level: 1, unit })} />
                  <IconButton icon="tambah" label={`Tambah satuan kerja di ${unit.name}`} onClick={() => setEditing({ level: 2, eselon1Id: unit.id })} />
                  <IconButton
                    icon="hapus" label={`Hapus unit kerja ${unit.name}`} danger disabled={remove.isPending || unit.eselon2.length > 0}
                    title={unit.eselon2.length ? 'Hapus semua satuan kerjanya lebih dulu' : undefined} onClick={() => confirmDelete(1, unit)}
                  />
                </div>
              ),
            },
          ]}
        />
      )}
      <Pagination
        offset={pageOffset} shown={page.length} total={shown.length} pageSize={pageSize} onChange={setOffset}
        onPageSize={(size) => { setPageSize(size); setOffset(0) }}
      />

      {confirmDialog}
      {editing && <UnitForm key={editing.unit?.id ?? `baru-${editing.level}`} editing={editing} units={list} onClose={() => setEditing(undefined)} />}
    </>
  )
}
