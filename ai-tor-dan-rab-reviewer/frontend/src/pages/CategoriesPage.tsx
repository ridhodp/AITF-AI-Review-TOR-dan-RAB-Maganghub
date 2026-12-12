import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Controller, useFieldArray, useForm } from 'react-hook-form'
import {
  categoryDisplayCode, createCategory, deleteCategory, isFallback, listCategories, setCategoryStatus, updateCategory,
  type CategoryRow, type CategoryWrite,
} from '../api/categories'
import { errorMessage } from '../api/errors'
import CategoryOrderEditor from '../components/CategoryOrderEditor'
import DataTable from '../components/DataTable'
import IconButton from '../components/IconButton'
import MultiSelect from '../components/MultiSelect'
import Panel from '../components/Panel'
import StatusMark from '../components/StatusMark'
import Switch from '../components/Switch'
import { useAuth } from '../hooks/useAuth'
import { CATEGORY_QUERY_KEY } from '../hooks/useCategories'
import { useConfirm } from '../hooks/useConfirm'
import { useReferenceTypes } from '../hooks/useEvidenceOptions'
import { usePageTitle } from '../hooks/usePageTitle'

type PanelState = { mode: 'view' | 'edit'; code: CategoryRow['code'] } | { mode: 'create' }

const FALLBACK_NOTE = 'RO Non-Strategis selalu berada di urutan terakhir dan tetap aktif.'

export default function CategoriesPage() {
  usePageTitle('Kategori')
  const queryClient = useQueryClient()
  const categories = useQuery({ queryKey: CATEGORY_QUERY_KEY, queryFn: listCategories })
  const [panel, setPanel] = useState<PanelState | null>(null)
  const [ordering, setOrdering] = useState(false)
  // Satuan Kerja hanya membaca (GET /categories terbuka untuk semua peran); mengubah khusus ROCAN.
  const canEdit = useAuth((state) => state.user?.role) === 'rocan'
  const [confirmDialog, confirm] = useConfirm()

  const rows = categories.data ?? []
  const saved = (row: CategoryRow) =>
    queryClient.setQueryData<CategoryRow[]>(CATEGORY_QUERY_KEY, (old) => old?.map((item) => (item.code === row.code ? row : item)))
  const status = useMutation({
    mutationFn: ({ code, active }: { code: CategoryRow['code']; active: boolean }) => setCategoryStatus(code, active),
    onSuccess: saved,
  })

  const remove = useMutation({
    mutationFn: (row: CategoryRow) => deleteCategory(row.code),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: CATEGORY_QUERY_KEY }),
  })
  const confirmDelete = async (row: CategoryRow) => {
    const code = categoryDisplayCode(row)
    if (await confirm({
      title: `Hapus ${code}?`,
      message: <p><strong>{code} – {row.name}</strong> dihapus permanen dan nomor kategori sesudahnya bergeser. Kategori yang sudah dipakai pengajuan tidak bisa dihapus; nonaktifkan saja.</p>,
      confirmLabel: 'Hapus', danger: true,
    })) remove.mutate(row)
  }

  // Menonaktifkan perlu konfirmasi.
  const toggle = async (row: CategoryRow) => {
    if (row.is_active) {
      const code = categoryDisplayCode(row)
      const ok = await confirm({
        title: `Nonaktifkan ${code}?`,
        message: (
          <>
            <p><strong>{code} – {row.name}</strong> tidak bisa dipilih Satuan Kerja di pengajuan baru.</p>
            <p>Reviu baru hanya memeriksa kategori aktif.</p>
          </>
        ),
        confirmLabel: 'Nonaktifkan', danger: true,
      })
      if (!ok) return
    }
    status.mutate({ code: row.code, active: !row.is_active })
  }

  const open = panel && panel.mode !== 'create' && rows.find((row) => row.code === panel.code)

  return (
    <>
      <div className="kepala">
        <div>
          <h1>Kategori</h1>
          <p>
            {canEdit
              ? 'Kategori RO yang diklaim Satuan Kerja dan diperiksa AI pada pengecekan kategori, beserta cirinya.'
              : 'Arti setiap kategori dan ciri yang dipakai AI untuk memeriksa kategori yang Anda klaim.'}
          </p>
        </div>
        {canEdit && (
          <div className="aksi">
            <button type="button" className="button" disabled={ordering || rows.filter((row) => !isFallback(row)).length < 2}
              onClick={() => setOrdering(true)}>Atur urutan</button>
            <button type="button" className="button button-primary" disabled={ordering || categories.isPending || categories.isError}
              onClick={() => setPanel({ mode: 'create' })}>Tambah kategori</button>
          </div>
        )}
      </div>

      {[categories, status, remove].filter((item) => item.isError).map((item, index) => (
        <p key={index} className="pesan-error" role="alert">{errorMessage(item.error)}</p>
      ))}
      {categories.isPending && <p className="redup">Memuat kategori…</p>}

      {canEdit && ordering && <CategoryOrderEditor rows={rows} confirm={confirm} onDone={() => setOrdering(false)} />}

      {rows.length > 0 && !ordering && (
        <DataTable
          rows={rows} rowKey={(row) => row.code}
          columns={[
            // Nomor tampilan mengikuti urutan katalog (kategori cadangan selalu terakhir), bukan kode tersimpan.
            { id: 'kode', header: 'Kode', className: 'kode', sortValue: categoryDisplayCode, cell: categoryDisplayCode },
            { id: 'nama', header: 'Kategori', sortValue: (row) => row.name, cell: (row) => row.name },
            { id: 'deskripsi', header: 'Penjelasan', cell: (row) => row.description || <span className="redup">Belum diisi</span> },
            {
              id: 'ciri', header: 'Ciri', sortValue: (row) => row.traits?.length ?? 0,
              cell: (row) => isFallback(row) ? <span className="redup">Tidak diperiksa AI</span>
                : row.traits?.length ? `${row.traits.length} ciri` : <span className="redup">Belum ada</span>,
            },
            {
              id: 'status', header: 'Status', sortValue: (row) => (row.is_active ? 0 : 1),
              cell: (row) => <StatusMark tone={row.is_active ? 'ok' : 'idle'} label={row.is_active ? 'Aktif' : 'Nonaktif'} />,
            },
            {
              id: 'aksi', header: 'Aksi',
              cell: (row) => (
                <div className="aksi aksi-ikon">
                  {canEdit && (
                    <Switch
                      checked={row.is_active} label={`Aktif: ${categoryDisplayCode(row)}`} disabled={status.isPending || isFallback(row)}
                      title={isFallback(row) ? FALLBACK_NOTE : undefined} onChange={() => toggle(row)}
                    />
                  )}
                  <IconButton icon="mata" label={`Lihat ${categoryDisplayCode(row)}`} onClick={() => setPanel({ mode: 'view', code: row.code })} />
                  {canEdit && (
                    <>
                      <IconButton icon="ubah" label={`Ubah ${categoryDisplayCode(row)}`} onClick={() => setPanel({ mode: 'edit', code: row.code })} />
                      <IconButton
                        icon="hapus" label={`Hapus ${categoryDisplayCode(row)}`} danger disabled={remove.isPending || isFallback(row)}
                        title={isFallback(row) ? 'Kategori cadangan tidak bisa dihapus' : undefined} onClick={() => confirmDelete(row)}
                      />
                    </>
                  )}
                </div>
              ),
            },
          ]}
        />
      )}
      {canEdit && rows.length > 0 && !ordering && <p className="redup catatan-tabel">{FALLBACK_NOTE}</p>}

      {confirmDialog}
      {canEdit && panel?.mode === 'create' && (
        <CategoryForm onSaved={async () => {
          await queryClient.invalidateQueries({ queryKey: CATEGORY_QUERY_KEY })
          setPanel(null)
        }} onClose={() => setPanel(null)} />
      )}
      {open && panel.mode === 'view' && <CategoryDetail row={open} onClose={() => setPanel(null)} />}
      {open && canEdit && panel.mode === 'edit' && (
        <CategoryForm row={open} onSaved={(row) => { saved(row); setPanel(null) }} onClose={() => setPanel(null)} />
      )}
    </>
  )
}

const AI_NOTE = 'AI mencari ciri setiap kategori di TOR. Kategori pertama sesuai urutan daftar yang cirinya terbukti menjadi '
  + 'rekomendasi; bila tidak ada, rekomendasinya RO Non-Strategis.'
const FALLBACK_AI_NOTE = 'Kategori cadangan tidak diperiksa AI: dipilih bila tidak ada kategori lain yang cirinya terbukti di TOR.'

function CategoryDetail({ row, onClose }: { row: CategoryRow; onClose: () => void }) {
  const typeLabels = new Map((useReferenceTypes().data ?? []).map((option) => [option.key, option.label]))
  const types = (row.reference_types ?? []).map((key) => typeLabels.get(key) ?? key)
  const traits = row.traits ?? []
  return (
    <Panel title={`${categoryDisplayCode(row)} – ${row.name}`} onClose={onClose}>
      <dl className="rincian">
        <dt>Status</dt><dd>{row.is_active ? 'Aktif' : 'Nonaktif'}</dd>
        <dt>Penjelasan untuk Satuan Kerja</dt><dd className="teks-baris">{row.description || '–'}</dd>
        {!isFallback(row) && (
          <>
            <dt>Contoh RO</dt><dd className="teks-baris">{row.example || '–'}</dd>
            <dt>Dokumen acuan</dt><dd>{types.length ? types.join(', ') : 'Tanpa dokumen acuan'}</dd>
          </>
        )}
      </dl>
      {isFallback(row) ? (
        <p className="redup">{FALLBACK_AI_NOTE}</p>
      ) : (
        <>
          <h3>Ciri kategori</h3>
          {traits.length === 0 && <p className="redup">Belum ada ciri. AI belum bisa memeriksa kategori ini.</p>}
          <ol className="daftar-kriteria">
            {traits.map((trait, index) => <li key={index}><p>{trait}</p></li>)}
          </ol>
        </>
      )}
    </Panel>
  )
}

type FormValues = { name: string; description: string; example: string; reference_types: string[]; traits: { value: string }[] }

/**
 * Formulir kategori untuk ROCAN. Isiannya sama dengan yang dibaca AI di prompt pengecekan kategori
 * (``<nama>: <ciri>. Contoh: <contoh>``), ditambah dokumen acuan yang dicari dan penjelasan untuk Satker.
 * Kategori cadangan tidak diperiksa AI, jadi hanya nama dan penjelasannya yang diisi.
 */
function CategoryForm({ row, onSaved, onClose }: { row?: CategoryRow; onSaved: (row: CategoryRow) => void | Promise<void>; onClose: () => void }) {
  const fallback = !!row && isFallback(row)
  const { register, control, handleSubmit, formState: { errors, isSubmitting } } = useForm<FormValues>({
    defaultValues: {
      name: row?.name ?? '',
      description: row?.description ?? '',
      example: row?.example ?? '',
      reference_types: row?.reference_types ?? [],
      traits: (row?.traits ?? []).map((value) => ({ value })),
    },
  })
  const { fields, append, remove } = useFieldArray({
    control, name: 'traits',
    rules: { validate: (value) => fallback || value.length > 0 || 'Tambahkan minimal satu ciri: AI memeriksa kategori dari cirinya.' },
  })
  const typeOptions = useReferenceTypes()
  const save = useMutation({ mutationFn: (body: CategoryWrite) => row ? updateCategory(row.code, body) : createCategory(body), onSuccess: onSaved })
  const submit = handleSubmit((values) => save.mutateAsync({
    name: values.name.trim(),
    description: values.description.trim(),
    traits: fallback ? [] : values.traits.map((item) => item.value.trim()),
    example: fallback ? '' : values.example.trim(),
    reference_types: fallback ? [] : values.reference_types,
  }).then(() => {}, () => {}))
  const required = (message: string) => ({ validate: (value: string) => !!value.trim() || message })

  return (
    <Panel title={row ? `Ubah ${categoryDisplayCode(row)}` : 'Tambah kategori'} onClose={onClose}>
      <form className="formulir formulir-penuh" onSubmit={submit}>
        <div className="field">
          <label htmlFor="kategori-nama">Nama kategori</label>
          <input id="kategori-nama" maxLength={255} readOnly={fallback} aria-invalid={!!errors.name} {...register('name', required('Nama kategori wajib diisi.'))} />
          {errors.name && <p className="pesan-error" role="alert">{errors.name.message}</p>}
        </div>

        {fallback ? (
          <p className="pesan-info">{FALLBACK_AI_NOTE}</p>
        ) : (
          <>
            <fieldset>
              <legend>Ciri kategori</legend>
              <p className="redup">
                {AI_NOTE} Tulis satu ciri per kotak, spesifik dan bisa dibuktikan dari isi TOR. Contoh baik:
                {' '}<em>RO menjalankan amanat Perpres yang disebut di Dasar Hukum.</em> Hindari ciri umum seperti <em>RO penting</em>.
              </p>
              {fields.map((field, index) => (
                <div key={field.id} className="field">
                  <label htmlFor={`ciri-${index}`}>Ciri {index + 1}</label>
                  <textarea
                    id={`ciri-${index}`} maxLength={2000} aria-invalid={!!errors.traits?.[index]?.value}
                    {...register(`traits.${index}.value`, required('Ciri wajib diisi.'))}
                  />
                  {errors.traits?.[index]?.value && <p className="pesan-error" role="alert">{errors.traits[index].value.message}</p>}
                  <div>
                    <button type="button" className="button-polos" aria-label={`Hapus ciri ${index + 1}`} onClick={() => remove(index)}>Hapus ciri</button>
                  </div>
                </div>
              ))}
              {errors.traits?.root && <p className="pesan-error" role="alert">{errors.traits.root.message}</p>}
              <div>
                <button type="button" className="button" onClick={() => append({ value: '' })}>Tambah ciri</button>
              </div>
            </fieldset>
            <div className="field">
              <label htmlFor="kategori-contoh">Contoh RO (opsional)</label>
              <small className="redup">Contoh RO yang termasuk kategori ini, mis. <em>pemeliharaan rutin server pusat data yang sudah beroperasi</em>.</small>
              <textarea id="kategori-contoh" maxLength={2000} {...register('example')} />
            </div>
            <div className="field">
              <label id="kategori-acuan-label" htmlFor="kategori-acuan">Dokumen acuan (opsional)</label>
              <small className="redup">Jenis dokumen acuan yang dicari AI sebagai pembanding, mis. PKPN untuk RO wajib.</small>
              {typeOptions.isError
                ? <p className="pesan-error" role="alert">Daftar dokumen acuan gagal dimuat. Muat ulang halaman ini.</p>
                : (
                  <Controller
                    control={control} name="reference_types"
                    render={({ field }) => (
                      <MultiSelect
                        id="kategori-acuan" labelledBy="kategori-acuan-label"
                        placeholder={typeOptions.isPending ? 'Memuat pilihan...' : 'Tanpa dokumen acuan'}
                        options={(typeOptions.data ?? []).map((option) => (
                          { key: option.key, label: option.label, note: option.documents === undefined ? undefined : `(${option.documents} dokumen)` }
                        ))}
                        value={field.value} onChange={field.onChange}
                      />
                    )}
                  />
                )}
            </div>
          </>
        )}

        <div className="field">
          <label htmlFor="kategori-deskripsi">Penjelasan untuk Satuan Kerja (opsional)</label>
          <small className="redup">Ditampilkan ke Satuan Kerja saat memilih kategori. Tidak dibaca AI.</small>
          <textarea id="kategori-deskripsi" {...register('description')} />
        </div>

        {save.isError && <p className="pesan-error" role="alert">{errorMessage(save.error)}</p>}
        <div className="aksi">
          <button type="submit" className="button button-primary" disabled={isSubmitting || save.isPending}>Simpan</button>
          <button type="button" className="button" onClick={onClose}>Batal</button>
        </div>
      </form>
    </Panel>
  )
}
