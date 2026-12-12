import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { errorMessage } from '../api/errors'
import {
  canActivate, canDelete, checkName, getReferenceTable, isBusy, listReferenceTables,
  listTableRows, tableName, tableStatus, type ReferenceTable, type TableRow, type TableWarning,
} from '../api/referenceTables'
import DataTable, { type Column } from '../components/DataTable'
import Pagination from '../components/Pagination'
import StatusMark from '../components/StatusMark'
import { useAuth } from '../hooks/useAuth'
import { usePageSize } from '../hooks/usePageSize'
import { usePageTitle } from '../hooks/usePageTitle'
import { TABLES_KEY, useReferenceTableActions, useTablePdf } from './referenceTableActions'

const SHOWN_PLACES = 3

function places(warning: TableWarning): string {
  const first = warning.lokasi.slice(0, SHOWN_PLACES).join('; ')
  const more = warning.jumlah - Math.min(warning.jumlah, SHOWN_PLACES)
  const pages = warning.halaman.length ? ` · halaman ${warning.halaman.join(', ')}` : ''
  return `${first}${more > 0 ? `; dan ${more} lainnya` : ''}${pages}`
}

function Warnings({ table }: { table: ReferenceTable }) {
  if (!table.warnings.length) {
    return (
      <p className="pesan-ok">
        <span aria-hidden="true">✓ </span>Tidak ada masalah yang terdeteksi. Tetap cocokkan beberapa {table.table_type === 'sbm' ? 'tarif' : 'kode akun'} secara acak dengan PDF sebelum mengaktifkan.
      </p>
    )
  }
  return (
    <ul className="peringatan-tabel">
      {table.warnings.map((warning) => (
        <li key={warning.kode}>
          <h3><span aria-hidden="true">⚠ </span>{warning.judul}{warning.jumlah > 1 ? ` (${warning.jumlah})` : ''}</h3>
          {(warning.lokasi.length > 0 || warning.halaman.length > 0) && <p className="redup">{places(warning)}</p>}
          <p>{warning.penjelasan}</p>
          {warning.lokasi.length > SHOWN_PLACES && (
            <details>
              <summary>Lihat semua ({warning.jumlah})</summary>
              <ul>{warning.lokasi.map((place) => <li key={place}>{place}</li>)}</ul>
              {warning.jumlah > warning.lokasi.length && <p className="redup">Ditampilkan {warning.lokasi.length} yang pertama.</p>}
            </details>
          )}
        </li>
      ))}
    </ul>
  )
}

const page = (row: TableRow) => row.source_page ?? '–'
const SBM_COLUMNS: Column<TableRow>[] = [
  { id: 'no', header: 'No SBM', className: 'kode', cell: (row) => row.values.no },
  { id: 'uraian', header: 'Uraian', cell: (row) => row.values.uraian },
  { id: 'satuan', header: 'Satuan', cell: (row) => row.values.satuan || '–' },
  { id: 'besaran', header: 'Besaran (Rp)', className: 'kode', cell: (row) => row.values.besaran },
  { id: 'hal', header: 'Hal.', className: 'kode', cell: page },
]
const BAS_COLUMNS: Column<TableRow>[] = [
  { id: 'kode', header: 'Kode akun', className: 'kode', cell: (row) => row.values.kode_akun },
  { id: 'uraian', header: 'Uraian', cell: (row) => row.values.uraian },
  { id: 'hal', header: 'Hal.', className: 'kode', cell: page },
]

function Rows({ table }: { table: ReferenceTable }) {
  const [draft, setDraft] = useState('')
  const [search, setSearch] = useState('')
  const [offset, setOffset] = useState(0)
  const [pageSize, setPageSize] = usePageSize('tabel-acuan')
  const rows = useQuery({
    queryKey: [...TABLES_KEY, table.id, 'rows', search, offset, pageSize],
    queryFn: () => listTableRows(table.id, { search, limit: pageSize, offset }),
    placeholderData: keepPreviousData,
  })
  function submit(event: FormEvent) {
    event.preventDefault()
    setSearch(draft.trim())
    setOffset(0)
  }
  const list = rows.data?.rows ?? []
  return (
    <>
      <form className="saring cari-sebaris" role="search" onSubmit={submit}>
        <div className="field">
          <label htmlFor="cari-isi">Cari {table.table_type === 'sbm' ? 'nomor, uraian, atau besaran' : 'kode atau uraian'}</label>
          <input id="cari-isi" type="search" maxLength={200} value={draft} onChange={(event) => setDraft(event.target.value)} />
        </div>
        <button type="submit" className="button">Cari</button>
      </form>
      {rows.isError && <p className="pesan-error" role="alert">{errorMessage(rows.error)}</p>}
      {rows.isSuccess && list.length === 0 && <p className="kosong">{search ? 'Tidak ada baris yang cocok.' : 'Tabel ini kosong.'}</p>}
      {list.length > 0 && (
        <DataTable
          rows={list} rowKey={(row) => `${row.values.no ?? row.values.kode_akun}-${row.values.uraian}-${row.source_page}`}
          columns={table.table_type === 'sbm' ? SBM_COLUMNS : BAS_COLUMNS}
        />
      )}
      <Pagination
        offset={offset} shown={list.length} total={rows.data?.total ?? null} pageSize={pageSize} onChange={setOffset}
        onPageSize={(size) => { setPageSize(size); setOffset(0) }}
      />
    </>
  )
}

/** Periksa draf tabel SBM/BAS (peringatan ekstraksi dan isinya) lalu aktifkan; juga untuk melihat versi lain.
 *  Satuan Kerja hanya membaca isi tabel yang sedang dipakai dan PDF-nya, tanpa peringatan ekstraksi dan tombol hapus;
 *  tombol aktifkan memang hanya untuk draf, yang tidak pernah dikirim server ke Satuan Kerja. */
export default function ReferenceTableDetailPage() {
  const manage = useAuth((state) => state.user?.role) === 'rocan'
  const { id = '' } = useParams()
  const navigate = useNavigate()
  const detail = useQuery({
    queryKey: [...TABLES_KEY, id],
    queryFn: () => getReferenceTable(id),
    refetchInterval: (query) => (query.state.data && isBusy(query.state.data) ? 5000 : false),
  })
  // Daftar semua tabel hanya dibutuhkan konfirmasi aktivasi ROCAN ("menggantikan ...").
  const all = useQuery({ queryKey: TABLES_KEY, queryFn: listReferenceTables, enabled: manage })
  const actions = useReferenceTableActions(all.data ?? [], () => navigate('/dokumen-acuan'))
  const pdf = useTablePdf()
  const table = detail.data
  usePageTitle(table ? `${tableName(table)} ${table.legal_basis}` : 'Tabel acuan')

  return (
    <>
      <p><Link to="/dokumen-acuan">← Kembali ke dokumen acuan</Link></p>
      {detail.isError && <p className="pesan-error" role="alert">{errorMessage(detail.error)}</p>}
      {detail.isPending && <p className="redup">Memuat tabel…</p>}
      {table && (
        <>
          <div className="kepala">
            <div>
              <h1>{tableName(table)} · {table.legal_basis}</h1>
              <p>
                {table.is_builtin ? 'Tabel bawaan sistem' : `Diekstrak dari ${table.filename}`}
                {!isBusy(table) && table.status !== 'failed' && ` · ${table.row_count.toLocaleString('id-ID')} ${table.table_type === 'sbm' ? 'tarif' : 'kode akun'}`}
                {` · dipakai pemeriksaan ${checkName(table.table_type)}`}
              </p>
            </div>
            <StatusMark {...tableStatus(table.status)} />
          </div>
          {actions.error && <p className="pesan-error" role="alert">{actions.error}</p>}
          {pdf.error && <p className="pesan-error" role="alert">{pdf.error}</p>}
          {table.status === 'failed' && <p className="pesan-error" role="alert">{table.error_message}</p>}
          {isBusy(table) && <p className="redup">PDF sedang diekstrak. Halaman ini diperbarui otomatis.</p>}

          {manage && !table.is_builtin && !isBusy(table) && table.status !== 'failed' && (
            <section className="bagian" aria-labelledby="perlu-diperiksa">
              <h2 id="perlu-diperiksa">Perlu Anda periksa{table.warnings.length ? ` (${table.warnings.length})` : ''}</h2>
              <Warnings table={table} />
            </section>
          )}

          {!isBusy(table) && table.status !== 'failed' && (
            <section className="bagian" aria-labelledby="isi-tabel">
              <h2 id="isi-tabel">Isi tabel</h2>
              <Rows table={table} />
            </section>
          )}

          <div className="aksi aksi-bawah">
            {!table.is_builtin && <button type="button" className="button" onClick={() => pdf.open(id)}>Lihat PDF</button>}
            {manage && canDelete(table) && (
              <button type="button" className="button button-danger" disabled={actions.busy} onClick={() => actions.remove(table)}>
                {table.status === 'draft' ? 'Hapus draf' : 'Hapus'}
              </button>
            )}
            {canActivate(table) && (
              <button type="button" className="button button-primary" disabled={actions.busy || all.isPending} onClick={() => actions.activate(table)}>
                Aktifkan tabel ini
              </button>
            )}
          </div>
        </>
      )}
      {actions.dialog}
    </>
  )
}
