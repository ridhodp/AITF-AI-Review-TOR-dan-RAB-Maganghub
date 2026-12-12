import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Controller, useForm } from 'react-hook-form'
import {
  APPLIES_TO_LABEL, createItem, deleteItem, INSPECTION_LABEL, listItems, setItemStatus, updateItem,
  type AppliesTo, type ChecklistItemsView, type ItemWrite, type TableItem,
} from '../api/checklistItems'
import { AI_METHODS, METHOD_LABEL, type InspectionType } from '../api/checklists'
import { errorMessage } from '../api/errors'
import { checkCode } from '../checklistCode'
import { compareCodes } from '../checklistOrder'
import FilterPanel from '../components/FilterPanel'
import IconButton from '../components/IconButton'
import MultiSelect from '../components/MultiSelect'
import Pagination from '../components/Pagination'
import Panel from '../components/Panel'
import StatusMark from '../components/StatusMark'
import Switch from '../components/Switch'
import { useAuth } from '../hooks/useAuth'
import { useConfirm } from '../hooks/useConfirm'
import { useReferenceTypes, useTorSections } from '../hooks/useEvidenceOptions'
import { useFilterDraft } from '../hooks/useFilterDraft'
import { usePageSize } from '../hooks/usePageSize'
import { usePageTitle } from '../hooks/usePageTitle'
import { suggestCode } from '../suggestCode'
import TableScroll from '../components/TableScroll'

const QUERY_KEY = ['checklist-items']
// Kategorisasi (Screening 2) dikelola di halaman Kategori.
const FILTER_TYPES = Object.entries(INSPECTION_LABEL).filter(([value]) => value !== 'categorization')

type SortKey = 'display_code' | 'criterion' | 'pass_criteria' | 'applies_to' | 'inspection_type' | 'enabled'
const ALL_COLUMNS: [SortKey, string][] = [
  ['display_code', 'Kode'], ['criterion', 'Pertanyaan Pemeriksaan'], ['pass_criteria', 'Kriteria Lolos'],
  ['applies_to', 'Dokumen Diperiksa'], ['inspection_type', 'Jenis Pemeriksaan'], ['enabled', 'Status'],
]
// Satuan Kerja hanya melihat item aktif, jadi kolom Status tidak ada baginya.
const READ_ONLY_COLUMNS = ALL_COLUMNS.filter(([key]) => key !== 'enabled')
type Sort = { key: SortKey; dir: 1 | -1 } | null
// Bawaannya urut kode (I.A.1, I.B.1, …, II.A.1, …), sama dengan urutan tersimpan dan urutan di hasil reviu.
const BY_CODE: Sort = { key: 'display_code', dir: 1 }

type Filters = { q: string; applies_to: '' | AppliesTo; type: '' | InspectionType; status: '' | 'aktif' | 'nonaktif' }
// Bawaannya hanya item aktif: item yang tidak dipakai lagi tidak memenuhi tabel.
const DEFAULT_FILTERS: Filters = { q: '', applies_to: '', type: '', status: 'aktif' }

const isOn = (item: TableItem) => item.enabled !== false

const name = (item: TableItem) => item.display_code || item.criterion

function cell(item: TableItem, key: SortKey): string {
  if (key === 'applies_to') return item.applies_to ? APPLIES_TO_LABEL[item.applies_to] : '–'
  if (key === 'inspection_type') return INSPECTION_LABEL[item.inspection_type]
  if (key === 'enabled') return isOn(item) ? 'Aktif' : 'Nonaktif'
  return item[key] ?? ''
}

function visibleRows(items: TableItem[], filters: Filters, sort: Sort): TableItem[] {
  const q = filters.q.trim().toLowerCase()
  const rows = items.filter((item) =>
    (!q || [item.display_code, item.criterion, item.pass_criteria, item.section].some((text) => text?.toLowerCase().includes(q)))
    && (!filters.applies_to || item.applies_to === filters.applies_to)
    && (!filters.type || item.inspection_type === filters.type)
    && (!filters.status || isOn(item) === (filters.status === 'aktif')))
  const { key, dir } = sort ?? BY_CODE!
  const byCode = (a: TableItem, b: TableItem) => compareCodes(a.display_code, b.display_code)
  // Kolom lain: nilai yang sama tetap urut kode.
  return [...rows].sort((a, b) => key === 'display_code'
    ? dir * byCode(a, b)
    : dir * cell(a, key).localeCompare(cell(b, key), 'id', { numeric: true }) || byCode(a, b))
}

type PanelState = { mode: 'view'; item: TableItem } | { mode: 'edit'; item: TableItem } | { mode: 'new' }

export default function ChecklistPage() {
  usePageTitle('Checklist')
  // Satuan Kerja hanya membaca (GET /checklist/items terbuka untuk mereka, item aktif saja); mengubah khusus ROCAN.
  const canEdit = useAuth((state) => state.user?.role) === 'rocan'
  const COLUMNS = canEdit ? ALL_COLUMNS : READ_ONLY_COLUMNS
  const queryClient = useQueryClient()
  const items = useQuery({ queryKey: QUERY_KEY, queryFn: listItems })
  const [filters, setFilters] = useState<Filters>(DEFAULT_FILTERS)
  const [sort, setSort] = useState<Sort>(BY_CODE)
  const [pageSize, setPageSize] = usePageSize('checklist', 20)
  const [offset, setOffset] = useState(0)
  const [panel, setPanel] = useState<PanelState | null>(null)
  const [confirmDialog, confirm] = useConfirm()

  const saved = (view: ChecklistItemsView) => queryClient.setQueryData(QUERY_KEY, view)
  const status = useMutation({ mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) => setItemStatus(id, enabled), onSuccess: saved })
  const remove = useMutation({ mutationFn: (id: string) => deleteItem(id), onSuccess: saved })

  const view = items.data
  const all = view?.items ?? []
  const rows = visibleRows(all, filters, sort)
  const hiddenOff = filters.status === 'aktif' ? all.filter((item) => !isOn(item)).length : 0

  const filter = (patch: Partial<Filters>) => { setFilters({ ...filters, ...patch }); setOffset(0) }
  const draft = useFilterDraft(filters)
  const filtering = (Object.keys(DEFAULT_FILTERS) as (keyof Filters)[]).some((key) => filters[key] !== DEFAULT_FILTERS[key])
  // Klik kedua membalik arah, klik ketiga kembali ke urutan kode.
  const sortBy = (key: SortKey) => setSort(sort?.key === key ? (sort.dir === 1 ? { key, dir: -1 } : BY_CODE) : { key, dir: 1 })
  // Menonaktifkan perlu konfirmasi; mengaktifkan kembali tidak.
  const toggle = async (item: TableItem) => {
    if (isOn(item) && !(await confirm({
      title: 'Nonaktifkan item?',
      message: <><p><strong>{item.display_code ?? 'Item'}</strong> — {item.criterion}</p><p>Item ini tidak diperiksa saat reviu sampai diaktifkan lagi.</p></>,
      confirmLabel: 'Nonaktifkan', danger: true,
    }))) return
    status.mutate({ id: item.item_id, enabled: !isOn(item) })
  }
  const confirmDelete = async (item: TableItem) => {
    if (await confirm({
      title: 'Hapus item?',
      message: <><p><strong>{item.display_code ?? 'Item'}</strong> — {item.criterion}</p><p>Item dihapus dari checklist yang berlaku dan tidak bisa dikembalikan. Hasil reviu yang sudah berjalan tidak berubah.</p></>,
      confirmLabel: 'Hapus', danger: true,
    })) remove.mutate(item.item_id)
  }

  return (
    <>
      <div className="kepala">
        <div>
          <h1>Checklist</h1>
          <p>
            {canEdit
              ? 'Daftar pemeriksaan yang dipakai reviu otomatis. Item yang tidak dipakai cukup dinonaktifkan.'
              : 'Daftar pemeriksaan yang dipakai reviu otomatis pada pengajuan Anda. Halaman ini hanya untuk dibaca.'}
          </p>
        </div>
        {canEdit && (
          <div className="aksi">
            <button type="button" className="button button-primary" onClick={() => setPanel({ mode: 'new' })}>Tambah item</button>
          </div>
        )}
      </div>

      {view && !view.is_active && (
        <p className="pesan-info" role="status">Checklist belum dipakai reviu{canEdit ? `: ${view.missing.join('; ')}` : ''}.</p>
      )}
      {[items, status, remove].filter((item) => item.isError).map((item, index) => (
        <p key={index} className="pesan-error" role="alert">{errorMessage(item.error)}</p>
      ))}
      {items.isPending && <p className="redup">Memuat checklist…</p>}
      {items.isSuccess && all.length === 0 && (
        <div className="kosong"><p>{canEdit ? 'Belum ada item. Tambahkan item pertama dengan "Tambah item".' : 'Belum ada item checklist yang dipakai.'}</p></div>
      )}

      {all.length > 0 && (
        <>
          {hiddenOff > 0 && (
            <p className="redup catatan-saring">
              {hiddenOff} item nonaktif disembunyikan.{' '}
              <button type="button" className="button-polos" onClick={() => filter({ status: '' })}>Tampilkan semua</button>
            </p>
          )}
          <FilterPanel
            title="checklist" active={filtering} changed={draft.changed}
            onApply={() => filter(draft.draft)}
            onClear={() => { filter(DEFAULT_FILTERS); draft.reset(DEFAULT_FILTERS) }}
          >
            <div className="field">
              <label htmlFor="cari-checklist">Cari</label>
              <input id="cari-checklist" type="search" value={draft.draft.q} onChange={(event) => draft.set({ q: event.target.value })} />
            </div>
            <div className="field">
              <label htmlFor="saring-berlaku">Dokumen yang diperiksa</label>
              <select id="saring-berlaku" value={draft.draft.applies_to} onChange={(event) => draft.set({ applies_to: event.target.value as Filters['applies_to'] })}>
                <option value="">Semua</option>
                {Object.entries(APPLIES_TO_LABEL).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </div>
            <div className="field">
              <label htmlFor="saring-jenis">Jenis pemeriksaan</label>
              <select id="saring-jenis" value={draft.draft.type} onChange={(event) => draft.set({ type: event.target.value as Filters['type'] })}>
                <option value="">Semua</option>
                {FILTER_TYPES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </div>
            {canEdit && <div className="field">
              <label htmlFor="saring-status">Status</label>
              <select id="saring-status" value={draft.draft.status} onChange={(event) => draft.set({ status: event.target.value as Filters['status'] })}>
                <option value="">Semua</option>
                <option value="aktif">Aktif</option>
                <option value="nonaktif">Nonaktif</option>
              </select>
            </div>}
          </FilterPanel>

          <TableScroll>
            <table className="table">
              <thead>
                <tr>
                  {COLUMNS.map(([key, label]) => (
                    <th key={key} aria-sort={sort?.key === key ? (sort.dir === 1 ? 'ascending' : 'descending') : undefined}>
                      <button type="button" className="urut" onClick={() => sortBy(key)}>{label}</button>
                    </th>
                  ))}
                  <th>{canEdit ? 'Aksi' : 'Rincian'}</th>
                </tr>
              </thead>
              <tbody>
                {rows.slice(offset, offset + pageSize).map((item) => (
                  <tr key={item.item_id}>
                    <td className="kode">{item.display_code ?? '–'}</td>
                    <td>{item.criterion}</td>
                    <td>{item.pass_criteria ?? '–'}</td>
                    <td>{cell(item, 'applies_to')}</td>
                    <td>{cell(item, 'inspection_type')}</td>
                    {canEdit && <td><StatusMark tone={isOn(item) ? 'ok' : 'idle'} label={cell(item, 'enabled')} /></td>}
                    <td>
                      <div className="aksi aksi-ikon">
                        {canEdit && <Switch checked={isOn(item)} label={`Aktif: ${name(item)}`} disabled={status.isPending} onChange={() => toggle(item)} />}
                        <IconButton icon="mata" label={`Lihat ${name(item)}`} onClick={() => setPanel({ mode: 'view', item })} />
                        {canEdit && <IconButton
                          icon="ubah" label={`Ubah ${name(item)}`} disabled={item.builtin}
                          title={item.builtin ? 'Pemeriksaan bawaan tidak bisa diubah, hanya dinonaktifkan' : undefined}
                          onClick={() => setPanel({ mode: 'edit', item })}
                        />}
                        {canEdit && <IconButton
                          icon="hapus" label={`Hapus ${name(item)}`} danger disabled={item.builtin || remove.isPending}
                          title={item.builtin ? 'Pemeriksaan bawaan tidak bisa dihapus, hanya dinonaktifkan' : undefined}
                          onClick={() => confirmDelete(item)}
                        />}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableScroll>
          {rows.length === 0 && <p className="redup">Tidak ada item yang cocok dengan filter.</p>}
          <Pagination
            offset={offset} shown={Math.max(0, Math.min(pageSize, rows.length - offset))} total={rows.length} pageSize={pageSize}
            onChange={setOffset} onPageSize={(size) => { setPageSize(size); setOffset(0) }}
          />
        </>
      )}

      {confirmDialog}
      {panel?.mode === 'view' && <ItemDetail item={panel.item} readOnly={!canEdit} onClose={() => setPanel(null)} />}
      {canEdit && panel && panel.mode !== 'view' && (
        <ItemForm
          item={panel.mode === 'edit' ? panel.item : null}
          items={all}
          onSaved={(next) => { saved(next); setPanel(null) }} onClose={() => setPanel(null)}
        />
      )}
    </>
  )
}

function ItemDetail({ item, readOnly, onClose }: { item: TableItem; readOnly: boolean; onClose: () => void }) {
  const labels = new Map((useTorSections().data ?? []).map((option) => [option.key, option.label]))
  const sections = (item.evidence_requirements?.tor_sections ?? []).map((key) => labels.get(key) ?? key)
  const typeLabels = new Map((useReferenceTypes().data ?? []).map((option) => [option.key, option.label]))
  const referenceTypes = (item.evidence_requirements?.reference_types ?? []).map((key) => typeLabels.get(key) ?? key)
  const rows: [string, string][] = [
    ['Kode butir', item.display_code ?? '-'],
    ['Kelompok checklist', item.section ?? '-'],
    ['Pertanyaan pemeriksaan', item.criterion],
    ['Kriteria lolos', item.pass_criteria ?? '-'],
    ['Dokumen yang diperiksa', cell(item, 'applies_to')],
    ['Bagian yang diperiksa', sections.length ? sections.join(', ') : '-'],
    ['Cara memeriksa', item.method ? METHOD_LABEL[item.method] : '-'],
    ...(item.method === 'llm_rag' ? [['Data acuan', referenceTypes.length ? referenceTypes.join(', ') : 'Semua kategori'] as [string, string]] : []),
    ['Jenis pemeriksaan', cell(item, 'inspection_type')],
    // Hanya ada pada pemeriksaan bawaan dan item lama; item baru tidak mengisinya.
    ...(item.instructions ? [['Petunjuk pemeriksaan', item.instructions] as [string, string]] : []),
    ...(item.source ? [['Sumber aturan', item.source] as [string, string]] : []),
    ...(readOnly ? [] : [['Status', cell(item, 'enabled')] as [string, string]]),
  ]
  return (
    <Panel title={`Item ${name(item)}`} onClose={onClose}>
      {item.builtin && !readOnly && <p className="pesan-info">Pemeriksaan bawaan: isinya tetap, hanya bisa diaktifkan atau dinonaktifkan.</p>}
      <dl className="rincian">
        {rows.map(([label, value]) => [<dt key={`t${label}`}>{label}</dt>, <dd key={`d${label}`}>{value}</dd>])}
      </dl>
    </Panel>
  )
}

type FormValues = Omit<Record<keyof ItemWrite, string>, 'tor_sections' | 'reference_types'> & { tor_sections: string[]; reference_types: string[] }

function ItemForm({ item, items, onSaved, onClose }: {
  item: TableItem | null; items: TableItem[]; onSaved: (view: ChecklistItemsView) => void; onClose: () => void
}) {
  const knownSections = [...new Set(items.map((entry) => entry.section).filter((value): value is string => !!value))]
  const sectionOptions = useTorSections()
  const typeOptions = useReferenceTypes()
  const { register, control, handleSubmit, watch, setValue, formState: { errors, isSubmitting } } = useForm<FormValues>({
    defaultValues: {
      display_code: item?.display_code ?? '',
      section: item?.section ?? '',
      // Data lama bisa memakai cara yang tidak lagi boleh dipilih: harus dipilih ulang.
      method: item?.method && AI_METHODS.includes(item.method) ? item.method : '',
      applies_to: item?.applies_to ?? '',
      criterion: item?.criterion ?? '',
      // Petunjuk pemeriksaan sudah tidak diisi terpisah; isi lama digabung agar tidak hilang saat disimpan ulang.
      pass_criteria: [item?.pass_criteria, item?.instructions && `Petunjuk: ${item.instructions}`].filter(Boolean).join('\n\n'),
      tor_sections: item?.evidence_requirements?.tor_sections ?? [],
      reference_types: item?.evidence_requirements?.reference_types ?? [],
    },
  })
  const appliesTo = watch('applies_to')
  const method = watch('method')
  const sectionValue = watch('section')
  const codeValue = watch('display_code')
  // Usulan hanya untuk item baru atau item lama yang belum berkode; item berkode tidak ditawari kode lain.
  const suggestion = !item?.display_code && !codeValue.trim() ? suggestCode(sectionValue, items) : ''
  const clash = checkCode(codeValue, items, item?.item_id)
  const chosenTypes = watch('reference_types')
  const typeData = typeOptions.data
  const noReferenceDocuments = !!typeData && typeData.every((option) => option.documents !== undefined) && typeData
    .filter((option) => !chosenTypes.length || chosenTypes.includes(option.key))
    .every((option) => !option.documents)
  const save = useMutation({
    mutationFn: (body: ItemWrite) => (item ? updateItem(item.item_id, body) : createItem(body)),
    onSuccess: onSaved,
  })
  const submit = handleSubmit((values) => save.mutateAsync({
    display_code: values.display_code.trim(),
    section: values.section.trim(),
    method: values.method as ItemWrite['method'],
    applies_to: values.applies_to as AppliesTo,
    criterion: values.criterion.trim(),
    pass_criteria: values.pass_criteria.trim(),
    tor_sections: values.applies_to === 'rab' ? [] : values.tor_sections,
    reference_types: values.method === 'llm_rag' ? values.reference_types : [],
  }).then(() => {}, () => {}))
  const required = (message: string) => ({ validate: (value: string) => !!value.trim() || message })
  const problem = (key: keyof FormValues) => errors[key] && <p className="pesan-error" role="alert">{errors[key]?.message as string}</p>

  return (
    <Panel title={item ? `Ubah ${name(item)}` : 'Tambah item'} onClose={onClose}>
      <form className="formulir" onSubmit={submit}>
        <div className="field">
          <label htmlFor="item-kode">Kode butir</label>
          <input
            id="item-kode" className="kode" maxLength={100} placeholder="Misalnya: II.C.1"
            aria-invalid={!!errors.display_code || clash?.kind === 'same'} data-peringatan={clash?.kind === 'similar' || undefined}
            aria-describedby={clash ? 'item-kode-bentrok' : undefined}
            {...register('display_code', required('Kode butir wajib diisi.'))}
          />
          <p className="redup">Penanda butir di prompt AI dan hasil review. Tidak boleh sama dengan butir lain.</p>
          {suggestion && (
            <p className="redup">
              Usulan untuk kelompok ini: <button type="button" className="button-polos" onClick={() => setValue('display_code', suggestion, { shouldValidate: true })}>{suggestion}</button>
            </p>
          )}
          {clash && (
            <p id="item-kode-bentrok" className={clash.kind === 'same' ? 'pesan-error' : 'pesan-info'} role={clash.kind === 'same' ? 'alert' : 'status'}>
              {clash.message}
            </p>
          )}
          {!clash && problem('display_code')}
        </div>
        <div className="field">
          <label htmlFor="item-bagian">Kelompok checklist</label>
          <input
            id="item-bagian" list="item-bagian-pilihan" maxLength={255} placeholder="Misalnya: II. Kualitas program" aria-invalid={!!errors.section}
            {...register('section', required('Kelompok checklist wajib diisi.'))}
          />
          <datalist id="item-bagian-pilihan">{knownSections.map((value) => <option key={value} value={value} />)}</datalist>
          <p className="redup">Judul kelompok tempat butir ini ditampilkan. Pilih yang sudah ada atau ketik yang baru.</p>
          {problem('section')}
        </div>
        <div className="field">
          <label htmlFor="item-checklist">Pertanyaan pemeriksaan</label>
          <textarea id="item-checklist" placeholder="Misalnya: Apakah TOR menjelaskan dasar hukum kegiatan?" aria-invalid={!!errors.criterion} {...register('criterion', required('Pertanyaan pemeriksaan wajib diisi.'))} />
          {problem('criterion')}
        </div>
        <div className="field">
          <label htmlFor="item-lolos">Kriteria lolos</label>
          <p className="redup">
            Rubrik yang dibaca AI: tulis apa yang dianggap memenuhi dan apa yang tidak, sebaiknya dengan contoh.
            Arahan tambahan (mis. tabel atau bagian yang harus dicermati) juga ditulis di sini.
          </p>
          <textarea
            id="item-lolos" placeholder="Lolos bila ... Tidak lolos bila ..." aria-invalid={!!errors.pass_criteria}
            {...register('pass_criteria', required('Kriteria lolos wajib diisi.'))}
          />
          {problem('pass_criteria')}
        </div>
        <div className="field">
          <label htmlFor="item-berlaku">Dokumen yang diperiksa</label>
          <select id="item-berlaku" aria-invalid={!!errors.applies_to} {...register('applies_to', required('Pilih dokumen yang diperiksa.'))}>
            <option value="">Pilih</option>
            {Object.entries(APPLIES_TO_LABEL).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
          {problem('applies_to')}
        </div>
        {appliesTo !== 'rab' && (
          <div className="field">
            <label id="item-tor-label" htmlFor="item-tor">Bagian yang diperiksa</label>
            <p className="redup">
              Bagian TOR yang dikirim ke AI sebagai bukti; boleh lebih dari satu. Judul bagian di TOR yang berbeda penulisan dikenali otomatis;
              bila tidak ada yang cocok, seluruh TOR dikirim. Teks yang lebih dari 16.000 karakter dipotong.
            </p>
            {sectionOptions.isError
              ? <p className="pesan-error" role="alert">Daftar bagian TOR gagal dimuat. Muat ulang halaman ini.</p>
              : (
                <Controller
                  control={control} name="tor_sections"
                  rules={{ validate: (value) => appliesTo === 'rab' || value.length > 0 || 'Pilih minimal satu bagian TOR.' }}
                  render={({ field }) => (
                    <MultiSelect
                      id="item-tor" labelledBy="item-tor-label" invalid={!!errors.tor_sections}
                      placeholder={sectionOptions.isPending ? 'Memuat pilihan...' : 'Pilih bagian TOR'}
                      options={sectionOptions.data ?? []} value={field.value} onChange={field.onChange}
                    />
                  )}
                />
              )}
            {problem('tor_sections')}
          </div>
        )}
        <div className="field">
          <label htmlFor="item-cara">Cara memeriksa</label>
          <select id="item-cara" aria-invalid={!!errors.method} {...register('method', { validate: (value: string) => {
            if (!value.trim()) return 'Pilih cara memeriksa.'
            return value === 'llm_rag' && appliesTo === 'rab' ? 'Data acuan hanya untuk item yang memeriksa TOR.' : true
          } })}>
            <option value="">Pilih</option>
            {AI_METHODS.map((value) => (
              <option key={value} value={value} disabled={value === 'llm_rag' && appliesTo === 'rab'}>{METHOD_LABEL[value]}</option>
            ))}
          </select>
          {appliesTo === 'rab' && <p className="redup">Pemeriksaan dengan data acuan mencari acuan dari isi TOR, jadi tidak tersedia untuk RAB saja.</p>}
          {problem('method')}
        </div>
        {method === 'llm_rag' && (
          <div className="field">
            <label id="item-acuan-label" htmlFor="item-acuan">Data acuan</label>
            <p className="redup">
              Kategori dokumen acuan yang dicari sebagai rujukan: hanya potongan dokumen dari kategori yang dipilih yang dibaca AI.
              Boleh lebih dari satu; kosongkan untuk mencari di semua kategori.
            </p>
            {typeOptions.isError
              ? <p className="pesan-error" role="alert">Daftar data acuan gagal dimuat. Muat ulang halaman ini.</p>
              : (
                <Controller
                  control={control} name="reference_types"
                  render={({ field }) => (
                    <MultiSelect
                      id="item-acuan" labelledBy="item-acuan-label"
                      placeholder={typeOptions.isPending ? 'Memuat pilihan...' : 'Semua kategori'}
                      options={(typeOptions.data ?? []).map((option) => (
                        { key: option.key, label: option.label, note: option.documents === undefined ? undefined : `(${option.documents} dokumen)` }
                      ))}
                      value={field.value} onChange={field.onChange}
                    />
                  )}
                />
              )}
            {noReferenceDocuments && (
              <p className="pesan-info" role="status">Belum ada dokumen acuan aktif untuk pilihan ini: AI hanya menilai dari TOR, tanpa rujukan.</p>
            )}
          </div>
        )}
        {save.isError && <p className="pesan-error" role="alert">{errorMessage(save.error)}</p>}
        <div className="aksi">
          <button type="submit" className="button button-primary" disabled={isSubmitting || save.isPending || clash?.kind === 'same'}>Simpan</button>
          <button type="button" className="button" onClick={onClose}>Batal</button>
        </div>
      </form>
    </Panel>
  )
}
