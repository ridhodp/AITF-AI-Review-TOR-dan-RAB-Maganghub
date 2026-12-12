import { useMutation, useMutationState, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import type { IngestionStatus } from '../api/referenceDocuments'
import { errorMessage } from '../api/errors'
import DataTable from '../components/DataTable'
import FilterPanel from '../components/FilterPanel'
import { useFilterDraft } from '../hooks/useFilterDraft'
import IconButton from '../components/IconButton'
import Pagination from '../components/Pagination'
import Panel from '../components/Panel'
import {
  DOC_TYPES, MAX_REFERENCE_FILE_MB, VALIDITY_LABEL, deleteReferenceDocument, fetchReferenceFileUrl, ingestionStatus, listReferenceDocuments, reingest, setActive,
  updateReferenceDocument, uploadReferenceDocument, type ReferenceDocument, type ReferenceDocumentInput, type Validity,
} from '../api/referenceDocuments'
import FileUploader from '../components/FileUploader'
import UploadProgress from '../components/UploadProgress'
import StatusMark from '../components/StatusMark'
import Switch from '../components/Switch'
import { tanggal } from '../format'
import { useConfirm } from '../hooks/useConfirm'
import { usePageSize } from '../hooks/usePageSize'
import { useAuth } from '../hooks/useAuth'
import { usePageTitle } from '../hooks/usePageTitle'
import ReferenceDocumentsReadOnly from './ReferenceDocumentsReadOnly'
import ReferenceTablesSection from './ReferenceTablesSection'

const KEY = ['reference-documents']
const TOGGLE = ['reference-document-toggle']
const VALIDITIES = Object.keys(VALIDITY_LABEL) as Validity[]

/** Field metadata, dipakai form unggah dan form ubah; `doc` mengisi nilai awalnya. */
function MetadataFields({ doc }: { doc?: ReferenceDocument }) {
  return (
    <>
      <div className="field">
        <label htmlFor="title">Judul</label>
        <input id="title" name="title" required maxLength={500} defaultValue={doc?.title} />
      </div>
      <div className="dua-kolom">
        <div className="field">
          <label htmlFor="doc_type">Jenis dokumen</label>
          <select id="doc_type" name="doc_type" required defaultValue={doc?.doc_type ?? ''}>
            <option value="" disabled>Pilih jenis</option>
            {Object.entries(DOC_TYPES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </div>
        <div className="field">
          <label htmlFor="validity">Status keberlakuan</label>
          <select id="validity" name="validity" defaultValue={doc?.validity ?? 'berlaku'}>
            {VALIDITIES.map((value) => <option key={value} value={value}>{VALIDITY_LABEL[value]}</option>)}
          </select>
        </div>
        <div className="field">
          <label htmlFor="number">Nomor</label>
          <input id="number" name="number" maxLength={255} defaultValue={doc?.number ?? ''} />
        </div>
        <div className="field">
          <label htmlFor="effective_year">Tahun berlaku</label>
          <input id="effective_year" name="effective_year" type="number" min={1945} max={2100} defaultValue={doc?.effective_year ?? ''} />
        </div>
      </div>
    </>
  )
}

function UploadForm({ onUploaded, onDuplicate }: { onUploaded: () => void; onDuplicate: (id: string | null) => void }) {
  const queryClient = useQueryClient()
  const [file, setFile] = useState<File | null>(null)
  const [fileError, setFileError] = useState('')
  const [progress, setProgress] = useState<number | null>(null)

  const upload = useMutation({
    mutationFn: (body: FormData) => {
      setProgress(null)
      return uploadReferenceDocument(body, setProgress)
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: KEY })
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
    if (upload.isPending) return
    if (!file) return setFileError('Pilih berkas yang akan diunggah.')
    setFileError('')
    onDuplicate(null)
    const fields = new FormData(event.currentTarget)
    const body = new FormData()
    body.set('file', file)
    for (const key of ['title', 'doc_type', 'validity', 'number', 'effective_year']) {
      const value = String(fields.get(key) ?? '').trim()
      // Field opsional yang kosong tidak dikirim: backend menolak string kosong untuk tahun.
      if (value) body.set(key, value)
    }
    upload.mutate(body)
  }

  return (
    <form className="formulir" onSubmit={submit}>
      <FileUploader label="Berkas" accept=".pdf,.docx,.xlsx" maxSizeMb={MAX_REFERENCE_FILE_MB} file={file} onChange={setFile} />
      <MetadataFields />
      {fileError && <p className="pesan-error" role="alert">{fileError}</p>}
      {upload.isError && (
        <p className="pesan-error" role="alert">
          {duplicate ? 'Dokumen ini sudah pernah diunggah.' : errorMessage(upload.error)}
        </p>
      )}
      {upload.isPending && <UploadProgress value={progress} />}
      <div className="aksi"><button className="button button-primary" disabled={upload.isPending}>Unggah dokumen</button></div>
    </form>
  )
}

function EditForm({ doc, onSaved }: { doc: ReferenceDocument; onSaved: () => void }) {
  const queryClient = useQueryClient()
  const save = useMutation({
    mutationFn: (input: ReferenceDocumentInput) => updateReferenceDocument(doc.id, input),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: KEY })
      onSaved()
    },
  })

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (save.isPending) return
    const fields = new FormData(event.currentTarget)
    const text = (key: string) => String(fields.get(key) ?? '').trim()
    save.mutate({
      title: text('title'), doc_type: text('doc_type'), validity: text('validity') as Validity,
      // Nomor dan tahun yang dikosongkan dihapus.
      number: text('number') || null, effective_year: text('effective_year') ? Number(text('effective_year')) : null,
    })
  }

  return (
    <form className="formulir" onSubmit={submit}>
      <MetadataFields doc={doc} />
      <p className="redup">
        Perubahan langsung dipakai. Judul dan tahun juga tertulis di vektor pencarian; bila keduanya diubah, tombol
        Proses ulang muncul pada dokumen aktif untuk memperbarui vektornya. Mengubah jenis ke atau dari {DOC_TYPES.sbm_bas} memproses ulang dokumen secara otomatis. Dokumen yang tertahan Menunggu juga bisa diproses ulang.
      </p>
      {save.isError && <p className="pesan-error" role="alert">{errorMessage(save.error)}</p>}
      <div className="aksi"><button className="button button-primary" disabled={save.isPending}>Simpan perubahan</button></div>
    </form>
  )
}

const STATUSES: IngestionStatus[] = ['active', 'inactive', 'pending', 'processing', 'failed']

/** ROCAN mengelola dokumen acuan; Satuan Kerja hanya membaca daftar dokumen yang aktif. */
export default function ReferenceDocumentsPage() {
  const role = useAuth((state) => state.user?.role)
  return role === 'rocan' ? <ManageReferenceDocuments /> : <ReferenceDocumentsReadOnly />
}

function ManageReferenceDocuments() {
  usePageTitle('Dokumen acuan')
  const queryClient = useQueryClient()
  const [highlight, setHighlight] = useState<string | null>(null)
  const [adding, setAdding] = useState(false)
  const [editing, setEditing] = useState<ReferenceDocument | null>(null)
  const [confirmDialog, confirm] = useConfirm()
  const [openError, setOpenError] = useState('')

  /** PDF dibuka di tab baru (penampil PDF browser); DOCX/XLSX diunduh dengan nama aslinya. */
  async function openFile(item: ReferenceDocument) {
    setOpenError('')
    const pdf = /\.pdf$/i.test(item.filename)
    // Tab dibuka sebelum menunggu unduhan; setelah await, browser menganggapnya pop-up dan memblokirnya.
    const tab = pdf ? window.open('', '_blank') : null
    try {
      const url = await fetchReferenceFileUrl(item.id)
      if (tab) tab.location.href = url
      else {
        const link = Object.assign(document.createElement('a'), { href: url, download: item.filename })
        link.click()
      }
      setTimeout(() => URL.revokeObjectURL(url), 60_000)
    } catch (err) {
      tab?.close()
      setOpenError(errorMessage(err))
    }
  }
  const [offset, setOffset] = useState(0)
  const [pageSize, setPageSize] = usePageSize('dokumen-acuan')
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState<IngestionStatus | ''>('')
  const filter = useFilterDraft({ search, status: statusFilter })
  const documents = useQuery({
    queryKey: [...KEY, offset, pageSize],
    queryFn: () => listReferenceDocuments({ limit: pageSize, offset }),
    // Pantau sampai tidak ada lagi dokumen yang sedang diproses.
    // Berhenti bertanya bila endpoint gagal (mis. belum ada di backend); jangan memanggil berulang tanpa akhir.
    refetchInterval: (query) =>
      query.state.status !== 'error' &&
      query.state.data?.rows.some((item) => item.status === 'pending' || item.status === 'processing') ? 5000 : false,
  })
  const act = useMutation({
    mutationFn: reingest,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: KEY }),
  })
  const pageKey = [...KEY, offset, pageSize]
  function put(row: ReferenceDocument) {
    queryClient.setQueryData<{ rows: ReferenceDocument[]; total: number | null }>(pageKey, (data) =>
      data && { ...data, rows: data.rows.map((item) => (item.id === row.id ? row : item)) })
  }
  // Sakelar bergeser seketika tanpa memuat ulang daftar, lalu memakai jawaban server; kembali bila ditolak.
  const toggle = useMutation({
    mutationKey: TOGGLE,
    mutationFn: (item: ReferenceDocument) => setActive(item.id, item.status === 'inactive'),
    onMutate: async (item) => {
      await queryClient.cancelQueries({ queryKey: pageKey }) // polling yang sedang berjalan tidak boleh menimpa geseran
      put({ ...item, status: item.status === 'active' ? 'inactive' : 'active' })
    },
    onSuccess: put,
    onError: (_error, item) => put(item),
  })
  // Klik kedua pada dokumen yang permintaannya belum selesai diabaikan, agar aktifkan/nonaktifkan tidak saling balapan.
  const toggling = useMutationState({
    filters: { mutationKey: TOGGLE, status: 'pending' },
    select: (mutation) => (mutation.state.variables as ReferenceDocument).id,
  })
  const remove = useMutation({
    mutationFn: deleteReferenceDocument,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: KEY }),
  })
  async function confirmDelete(item: ReferenceDocument) {
    if (await confirm({
      title: 'Hapus dokumen acuan?',
      message: <p><strong>{item.title}</strong> dihapus beserta berkasnya dan potongan pencariannya, dan tidak bisa dikembalikan.</p>,
      confirmLabel: 'Hapus', danger: true,
    })) remove.mutate(item.id)
  }
  async function confirmReingest(item: ReferenceDocument) {
    if (await confirm({
      title: 'Proses ulang dokumen acuan?',
      message: <p><strong>{item.title}</strong> diekstrak dan di-embed ulang. Potongan pencarian yang lama tetap dipakai sampai pemrosesan baru berhasil.</p>,
      confirmLabel: 'Proses ulang',
    })) act.mutate(item.id)
  }
  const list = documents.data?.rows ?? []
  const needle = search.trim().toLowerCase()
  const shown = list.filter((item) =>
    (!statusFilter || item.status === statusFilter)
    && (!needle || [item.title, item.number, item.filename].some((text) => text?.toLowerCase().includes(needle))))

  return (
    <>
      <div className="kepala">
        <div>
          <h1>Dokumen acuan</h1>
          <p>Tarif SBM dan kode akun BAS untuk pemeriksaan RAB, serta peraturan dan pedoman untuk menilai substansi.</p>
        </div>
      </div>

      <ReferenceTablesSection />

      <section className="bagian" aria-labelledby="dokumen-substansi">
        <div className="bagian-kepala">
          <div>
            <h2 id="dokumen-substansi">Dokumen untuk penilaian substansi</h2>
            <p className="redup">Peraturan dan pedoman yang dirujuk saat menilai substansi. Hanya dokumen aktif yang dipakai.</p>
          </div>
          <button type="button" className="button button-primary" onClick={() => setAdding(true)}>Tambah dokumen</button>
        </div>

        {documents.isError && <p className="pesan-error" role="alert">{errorMessage(documents.error)}</p>}
        {act.isError && <p className="pesan-error" role="alert">{errorMessage(act.error)}</p>}
        {openError && <p className="pesan-error" role="alert">{openError}</p>}
        {toggle.isError && <p className="pesan-error" role="alert">{errorMessage(toggle.error)}</p>}
        {remove.isError && <p className="pesan-error" role="alert">{errorMessage(remove.error)}</p>}
        {documents.isPending && <p className="redup">Memuat dokumen…</p>}
        {documents.isSuccess && list.length === 0 && <p className="kosong">Belum ada dokumen acuan. Tambahkan dokumen pertama dengan "Tambah dokumen".</p>}

        {list.length > 0 && (
          <FilterPanel
            title="dokumen acuan" active={!!search || !!statusFilter} changed={filter.changed}
            onApply={() => { setSearch(filter.draft.search); setStatusFilter(filter.draft.status) }}
            onClear={() => { setSearch(''); setStatusFilter(''); filter.reset({ search: '', status: '' }) }}
          >
            <div className="field">
              <label htmlFor="cari-acuan">Cari judul atau nomor</label>
              <input id="cari-acuan" type="search" value={filter.draft.search} onChange={(event) => filter.set({ search: event.target.value })} />
            </div>
            <div className="field">
              <label htmlFor="saring-pemrosesan">Pemrosesan</label>
              <select id="saring-pemrosesan" value={filter.draft.status} onChange={(event) => filter.set({ status: event.target.value as IngestionStatus | '' })}>
                <option value="">Semua</option>
                {STATUSES.map((value) => <option key={value} value={value}>{ingestionStatus(value).label}</option>)}
              </select>
            </div>
            <p className="redup">Menyaring dokumen di halaman ini.</p>
          </FilterPanel>
        )}
        {list.length > 0 && shown.length === 0 && <p className="kosong">Tidak ada dokumen yang cocok dengan filter di halaman ini.</p>}

        {shown.length > 0 && (
          <DataTable
            numbered offset={offset} rows={shown} rowKey={(item) => item.id}
            rowClassName={(item) => (item.id === highlight ? 'dipilih' : undefined)}
            columns={[
              {
                id: 'judul', header: 'Dokumen', sortValue: (item) => item.title,
                cell: (item) => <>{item.title}<small>{[item.number, item.filename, `diunggah ${tanggal(item.uploaded_at)}`].filter(Boolean).join(', ')}</small></>,
              },
              { id: 'jenis', header: 'Jenis', sortValue: (item) => DOC_TYPES[item.doc_type] ?? item.doc_type, cell: (item) => DOC_TYPES[item.doc_type] ?? item.doc_type },
              { id: 'tahun', header: 'Tahun', className: 'kode', sortValue: (item) => item.effective_year, cell: (item) => item.effective_year ?? '–' },
              { id: 'berlaku', header: 'Keberlakuan', sortValue: (item) => VALIDITY_LABEL[item.validity] ?? item.validity, cell: (item) => VALIDITY_LABEL[item.validity] ?? item.validity },
              {
                id: 'proses', header: 'Pemrosesan', sortValue: (item) => ingestionStatus(item.status).label,
                cell: (item) => (
                  <>
                    <StatusMark {...ingestionStatus(item.status)} />
                    {(item.status === 'failed' || item.status === 'processing') && item.error_message && <small>{item.error_message}</small>}
                    {item.needs_reingest && item.status !== 'failed' && <small>Judul atau tahun berubah; proses ulang agar pencarian memakai yang baru.</small>}
                  </>
                ),
              },
              { id: 'unggah', header: 'Diunggah', sortValue: (item) => item.uploaded_at, cell: (item) => tanggal(item.uploaded_at) },
              {
                id: 'aksi', header: 'Tindakan',
                cell: (item) => (
                  <div className="aksi aksi-ikon">
                    <IconButton
                      icon="mata" label={/\.pdf$/i.test(item.filename) ? `Lihat PDF ${item.title}` : `Unduh ${item.title}`}
                      onClick={() => openFile(item)}
                    />
                    {(item.status === 'active' || item.status === 'inactive') && (
                      <Switch
                        label={`Aktif: ${item.title}`} checked={item.status === 'active'}
                        onChange={() => { if (!toggling.includes(item.id)) toggle.mutate(item) }}
                      />
                    )}
                    {item.status !== 'pending' && item.status !== 'processing' && (
                      <IconButton icon="ubah" label={`Ubah ${item.title}`} onClick={() => setEditing(item)} />
                    )}
                    {/* Proses ulang (reingest) untuk dokumen aktif, gagal, atau menunggu (tugasnya bisa hilang saat deploy). */}
                    {(item.status === 'failed' || item.status === 'active' || item.status === 'pending') && (
                      <IconButton
                        icon="ulang" label={`Proses ulang ${item.title}`} disabled={act.isPending}
                        urgent={item.status === 'failed' || item.needs_reingest}
                        title={item.status === 'failed' ? 'Pemrosesan gagal. Proses ulang dokumen ini.'
                          : item.status === 'pending' ? 'Masih menunggu antrean. Proses ulang bila tertahan terlalu lama.'
                          : item.needs_reingest ? 'Judul atau tahun berubah. Proses ulang agar pencarian memakai yang baru.'
                          : 'Proses ulang dokumen ini (ekstraksi dan embedding ulang).'}
                        onClick={() => confirmReingest(item)}
                      />
                    )}
                    {item.status !== 'pending' && item.status !== 'processing' && (
                      <IconButton icon="hapus" label={`Hapus ${item.title}`} danger disabled={remove.isPending} onClick={() => confirmDelete(item)} />
                    )}
                  </div>
                ),
              },
            ]}
          />
        )}
        <Pagination
          offset={offset} shown={list.length} total={documents.data?.total ?? null} pageSize={pageSize} onChange={setOffset}
          onPageSize={(size) => { setPageSize(size); setOffset(0) }}
        />
      </section>

      {adding && (
        <Panel title="Tambah dokumen acuan" onClose={() => setAdding(false)}>
          {/* Panel tertutup setelah berhasil; dokumen baru tampil di daftar dengan status pemrosesannya. */}
          <UploadForm onUploaded={() => setAdding(false)} onDuplicate={setHighlight} />
        </Panel>
      )}
      {editing && (
        <Panel title="Ubah dokumen acuan" onClose={() => setEditing(null)}>
          <EditForm doc={editing} onSaved={() => setEditing(null)} />
        </Panel>
      )}
      {confirmDialog}
    </>
  )
}
