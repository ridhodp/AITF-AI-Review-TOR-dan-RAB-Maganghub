import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { errorMessage } from '../api/errors'
import { MAX_REFERENCE_FILE_MB } from '../api/referenceDocuments'
import {
  activeFor, canDelete, candidateFor, checkName, describeTable, isBusy, listReferenceTables, tableName, tableSource, tableStatus,
  uploadReferenceTable, type ReferenceTable, type TableType,
} from '../api/referenceTables'
import DataTable from '../components/DataTable'
import FileUploader from '../components/FileUploader'
import { useAuth } from '../hooks/useAuth'
import IconButton from '../components/IconButton'
import Panel from '../components/Panel'
import StatusMark from '../components/StatusMark'
import UploadProgress from '../components/UploadProgress'
import { tanggal } from '../format'
import { TABLES_KEY, useReferenceTableActions, useTablePdf } from './referenceTableActions'

const tablePath = (id: string) => `/dokumen-acuan/tabel/${id}`

/** Kotak merah di form unggah: tabel yang akan diganti dokumen baru, dan unggahan sebelumnya yang ikut dihapus. */
function ReplaceNotice({ current, candidate, name }: { current?: ReferenceTable; candidate?: ReferenceTable; name: string }) {
  if (!current && !candidate) return null
  if (candidate && isBusy(candidate)) {
    return (
      <div className="pesan-error kotak-ganti" role="status">
        <strong>{describeTable(candidate)} masih diproses.</strong> Tunggu sampai selesai sebelum mengunggah dokumen {name} lagi.
      </div>
    )
  }
  return (
    <div className="pesan-error kotak-ganti" role="status">
      {current && (
        <p>
          <strong>{name} sudah ada: {tableSource(current)}.</strong>{' '}
          Dokumen ini akan menggantikannya untuk pemeriksaan {checkName(current.table_type)}
          {current.fiscal_year ? ` TA ${current.fiscal_year}` : ''} setelah Anda memeriksa dan mengaktifkannya.
          {!current.is_builtin && ' Dokumen lama lalu dihapus.'}
        </p>
      )}
      {candidate && (
        <p>
          {candidate.status === 'failed' ? 'Unggahan' : 'Draf'} {describeTable(candidate)}
          {candidate.status === 'failed' ? ' yang gagal diproses' : ' yang belum diaktifkan'} akan dihapus.
        </p>
      )}
    </div>
  )
}

function UploadForm({ tables, onUploaded, onDuplicate }: {
  tables: ReferenceTable[]; onUploaded: () => void; onDuplicate: (id: string | null) => void
}) {
  const queryClient = useQueryClient()
  const [type, setType] = useState<TableType>('sbm')
  const [year, setYear] = useState(String(new Date().getFullYear() + 1))
  const key = { table_type: type, fiscal_year: type === 'sbm' ? Number(year) || null : null }
  const current = activeFor(tables, key)
  const candidate = candidateFor(tables, key)
  const waiting = candidate !== undefined && isBusy(candidate)
  const [file, setFile] = useState<File | null>(null)
  const [fileError, setFileError] = useState('')
  const [progress, setProgress] = useState<number | null>(null)
  const upload = useMutation({
    mutationFn: (body: FormData) => {
      setProgress(null)
      return uploadReferenceTable(body, setProgress)
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: TABLES_KEY })
      onUploaded()
    },
    onError: (err) => {
      const response = (err as { response?: { status?: number; data?: { id?: string } } }).response
      onDuplicate(response?.status === 409 ? response.data?.id ?? null : null)
    },
  })
  const duplicate = (upload.error as { response?: { status?: number } } | null)?.response?.status === 409

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (upload.isPending || waiting) return
    if (!file) return setFileError('Pilih PDF yang akan diunggah.')
    setFileError('')
    onDuplicate(null)
    const fields = new FormData(event.currentTarget)
    const body = new FormData()
    body.set('file', file)
    body.set('table_type', type)
    body.set('legal_basis', String(fields.get('legal_basis') ?? '').trim())
    if (type === 'sbm') body.set('fiscal_year', year)
    upload.mutate(body)
  }

  return (
    <form className="formulir" onSubmit={submit}>
      <div className="dua-kolom">
        <div className="field">
          <label htmlFor="table_type">Jenis tabel</label>
          <select id="table_type" value={type} onChange={(event) => setType(event.target.value as TableType)}>
            <option value="sbm">SBM (Standar Biaya Masukan)</option>
            <option value="bas">BAS (Bagan Akun Standar)</option>
          </select>
        </div>
        {type === 'sbm' && (
          <div className="field">
            <label htmlFor="fiscal_year">Tahun anggaran</label>
            <input id="fiscal_year" name="fiscal_year" type="number" required min={2000} max={2100} value={year}
              onChange={(event) => setYear(event.target.value)} />
          </div>
        )}
        <div className="field">
          <label htmlFor="legal_basis">Dasar hukum</label>
          <input id="legal_basis" name="legal_basis" required maxLength={255}
            placeholder={type === 'sbm' ? 'mis. KMK 296/2026' : 'mis. KEP-331/PB/2021'} />
        </div>
      </div>
      {(type === 'bas' || key.fiscal_year) && <ReplaceNotice current={current} candidate={candidate} name={tableName(key)} />}
      <FileUploader label="Berkas PDF" accept=".pdf" maxSizeMb={MAX_REFERENCE_FILE_MB} file={file} onChange={setFile} />
      <p className="redup">
        {type === 'sbm'
          ? 'Unggah PMK/KMK Standar Biaya Masukan yang memuat lampiran tarif.'
          : 'Unggah KEP Dirjen Perbendaharaan tentang kodefikasi segmen akun; yang dibaca adalah Penjelasan Uraian Segmen Akun Belanja.'}
        {' '}Hasil ekstraksi disimpan sebagai draf. Tabel baru dipakai setelah Anda memeriksa dan mengaktifkannya.
      </p>
      {fileError && <p className="pesan-error" role="alert">{fileError}</p>}
      {upload.isError && (
        <p className="pesan-error" role="alert">
          {duplicate ? 'PDF ini sudah pernah diunggah untuk tabel yang sama.' : errorMessage(upload.error)}
        </p>
      )}
      {upload.isPending && <UploadProgress value={progress} />}
      <div className="aksi"><button className="button button-primary" disabled={upload.isPending || waiting}>Unggah dokumen</button></div>
    </form>
  )
}

function StatusCell({ table, replaces }: { table: ReferenceTable; replaces?: ReferenceTable }) {
  const pending = table.warnings.length
  return (
    <>
      <StatusMark {...tableStatus(table.status)} />
      {table.status === 'failed' && table.error_message && <small>{table.error_message}</small>}
      {table.status === 'draft' && (
        <small>{pending ? `${pending} hal perlu Anda periksa sebelum diaktifkan.` : 'Periksa isinya sebelum diaktifkan.'}</small>
      )}
      {replaces && table.status !== 'active' && <small>Akan menggantikan {describeTable(replaces)}.</small>}
    </>
  )
}

/** Tabel SBM/BAS yang dibaca pemeriksaan IV.B dan IV.C: satu per jenis dan tahun, dan calon penggantinya bila ada.
 *  Satuan Kerja hanya menerima tabel yang sedang dipakai dan tidak melihat tombol kelola. */
export default function ReferenceTablesSection() {
  const manage = useAuth((state) => state.user?.role) === 'rocan'
  const [adding, setAdding] = useState(false)
  const [highlight, setHighlight] = useState<string | null>(null)
  const tables = useQuery({
    queryKey: TABLES_KEY,
    queryFn: listReferenceTables,
    // Pantau sampai tidak ada lagi tabel yang sedang diekstrak.
    refetchInterval: (query) => query.state.status !== 'error' && query.state.data?.some(isBusy) ? 5000 : false,
  })
  const list = tables.data ?? []
  const actions = useReferenceTableActions(list)
  const pdf = useTablePdf()

  return (
    <section className="bagian" aria-labelledby="tabel-sbm-bas">
      <div className="bagian-kepala">
        <div>
          <h2 id="tabel-sbm-bas">Tabel SBM &amp; BAS</h2>
          <p className="redup">
            Dipakai pemeriksaan IV.B (kode akun BAS) dan IV.C (harga satuan SBM). SBM satu per tahun anggaran, BAS satu untuk semua tahun
            {manage ? '; dokumen baru menggantikan yang lama setelah Anda memeriksa dan mengaktifkannya.' : '. Daftar ini hanya untuk dibaca.'}
          </p>
        </div>
        {manage && <button type="button" className="button button-primary" onClick={() => setAdding(true)}>Tambah dokumen SBM/BAS</button>}
      </div>

      {tables.isError && <p className="pesan-error" role="alert">{errorMessage(tables.error)}</p>}
      {actions.error && <p className="pesan-error" role="alert">{actions.error}</p>}
      {pdf.error && <p className="pesan-error" role="alert">{pdf.error}</p>}
      {tables.isPending && <p className="redup">Memuat tabel…</p>}

      {list.length > 0 && (
        <DataTable
          rows={list} rowKey={(table) => table.id}
          rowClassName={(table) => (table.id === highlight ? 'dipilih' : undefined)}
          columns={[
            {
              id: 'tabel', header: 'Tabel', sortValue: (table) => tableName(table),
              cell: (table) => <>{tableName(table)}<small>{[table.legal_basis, table.filename].filter(Boolean).join(', ')}</small></>,
            },
            { id: 'status', header: 'Status', sortValue: (table) => tableStatus(table.status).label, cell: (table) => <StatusCell table={table} replaces={activeFor(list, table)} /> },
            {
              id: 'baris', header: 'Baris', className: 'kode', sortValue: (table) => table.row_count,
              cell: (table) => (isBusy(table) || table.status === 'failed' ? '–' : table.row_count.toLocaleString('id-ID')),
            },
            {
              id: 'unggah', header: 'Diunggah', sortValue: (table) => table.uploaded_at,
              cell: (table) => (table.uploaded_at ? tanggal(table.uploaded_at) : 'Bawaan sistem'),
            },
            {
              id: 'aksi', header: 'Tindakan',
              cell: (table) => (
                <div className="aksi aksi-ikon">
                  {!isBusy(table) && table.status !== 'failed' && (
                    <Link className="button-polos" to={tablePath(table.id)} aria-label={`Lihat tabel ${describeTable(table)}`}>
                      Lihat tabel
                    </Link>
                  )}
                  {!table.is_builtin && !isBusy(table) && (
                    <IconButton icon="mata" label={`Lihat PDF ${describeTable(table)}`} onClick={() => pdf.open(table.id)} />
                  )}
                  {manage && canDelete(table) && (
                    <IconButton icon="hapus" danger label={`Hapus ${describeTable(table)}`} disabled={actions.busy}
                      onClick={() => actions.remove(table)} />
                  )}
                </div>
              ),
            },
          ]}
        />
      )}

      {manage && adding && (
        <Panel title="Tambah dokumen SBM/BAS" onClose={() => setAdding(false)}>
          <UploadForm tables={list} onUploaded={() => setAdding(false)} onDuplicate={setHighlight} />
        </Panel>
      )}
      {actions.dialog}
    </section>
  )
}
