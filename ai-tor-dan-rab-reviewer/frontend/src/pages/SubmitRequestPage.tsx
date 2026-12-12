import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import {
  DRAFTS_KEY, appendFiles, draftKey, deleteDraft, fetchDraftDocumentUrl, getDraft, saveDraft, storedFile, submitDraft,
  type DocumentKind, type RequestDraft,
} from '../api/drafts'
import { errorMessage } from '../api/errors'
import { getActivities, getKros, getPrograms, getRos, type CodeLabel } from '../api/masterData'
import { MAX_FILE_MB, createRequest, type Category } from '../api/reviewRequests'
import CategoryDescription from '../components/CategoryDescription'
import CategoryOptions from '../components/CategoryOptions'
import FileUploader from '../components/FileUploader'
import UploadProgress from '../components/UploadProgress'
import { useAuth } from '../hooks/useAuth'
import { useCategories } from '../hooks/useCategories'
import { useConfirm } from '../hooks/useConfirm'
import { useFiscalYear } from '../hooks/useFiscalYear'
import { useOpenDocument } from '../hooks/useOpenDocument'
import { usePageTitle } from '../hooks/usePageTitle'

type Level = { program: string; activity: string; kro: string; rowId: string }
const EMPTY: Level = { program: '', activity: '', kro: '', rowId: '' }
const ORDER = ['program', 'activity', 'kro', 'rowId'] as const
const KINDS = ['tor', 'rab'] as const
const SAVED_NOTE = 'Draf tersimpan. Lanjutkan kapan saja dari daftar pengajuan.'

function Options({ items }: { items?: CodeLabel[] }) {
  return items?.map((item) => <option key={item.code} value={item.code}>{item.code} – {item.name}</option>)
}

/** `/pengajuan/baru` atau `/pengajuan/draf/:id`. Draf dibuka pada tahun anggarannya sebelum formulirnya dipasang. */
export default function SubmitRequestPage() {
  const { id } = useParams()
  usePageTitle(id ? 'Lanjutkan draf pengajuan' : 'Ajukan reviu')
  const draft = useQuery({ queryKey: draftKey(id ?? ''), queryFn: () => getDraft(id!), enabled: !!id })
  const { year, options, setYear, settled } = useFiscalYear()
  const wanted = draft.data?.fiscal_year ?? undefined
  const switchYear = wanted !== undefined && options.includes(wanted) && year !== wanted
  useEffect(() => {
    if (switchYear) setYear(wanted)
  }, [switchYear, wanted, setYear])

  if (id && draft.isError) {
    return (
      <>
        <p className="pesan-error" role="alert">{errorMessage(draft.error)}</p>
        <Link to="/pengajuan">Kembali ke daftar</Link>
      </>
    )
  }
  if (id && (draft.isPending || !settled || switchYear)) return <p className="redup">Memuat draf…</p>
  return <SubmitForm key={id ?? 'baru'} draft={draft.data ?? null} />
}

function SubmitForm({ draft }: { draft: RequestDraft | null }) {
  const user = useAuth((state) => state.user)
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const formRef = useRef<HTMLFormElement>(null)
  const [confirmDialog, confirm] = useConfirm()
  const documents = useOpenDocument(fetchDraftDocumentUrl)
  const categories = useCategories()
  // Tahun anggaran dari pemilih di bilah atas; menggantinya mengosongkan hierarki yang sudah dipilih.
  const { year = 0, all, query: years } = useFiscalYear()
  const sameYear = !!draft?.fiscal_year && draft.fiscal_year === year
  const [level, setLevel] = useState<Level>(() => draft?.hierarchy && draft.master_ro_row_id && sameYear
    ? { program: draft.hierarchy.program_code, activity: draft.hierarchy.activity_code, kro: draft.hierarchy.kro_code, rowId: draft.master_ro_row_id }
    : EMPTY)
  const [notices, setNotices] = useState<string[]>(() => draft?.master_ro_row_id && !sameYear
    ? [`Rincian Output di draf ini untuk tahun anggaran ${draft.fiscal_year}, yang tidak tersedia sekarang. Pilih ulang hierarki anggaran.`]
    : [])
  const [saved, setSaved] = useState<RequestDraft | null>(draft)
  const [files, setFiles] = useState<Record<DocumentKind, File | null>>({ tor: null, rab: null })
  const [kept, setKept] = useState<Record<DocumentKind, boolean>>({ tor: true, rab: true })
  const [fileError, setFileError] = useState('')
  const location = useLocation()
  const [savedNote, setSavedNote] = useState((location.state as { savedDraft?: boolean } | null)?.savedDraft ? SAVED_NOTE : '')
  const [progress, setProgress] = useState<number | null>(null)
  const [category, setCategory] = useState<Category | ''>(draft?.proposal_category ?? '')
  const [levelYear, setLevelYear] = useState(year)
  if (levelYear !== year) {
    setLevelYear(year)
    setLevel(EMPTY)
  }

  const programs = useQuery({
    queryKey: ['master-data', 'programs', year],
    queryFn: () => getPrograms(year),
    enabled: !!year,
  })
  const activities = useQuery({
    queryKey: ['master-data', 'activities', year, level.program],
    queryFn: () => getActivities(year, level.program),
    enabled: !!level.program,
  })
  const kros = useQuery({
    queryKey: ['master-data', 'kros', year, level.program, level.activity],
    queryFn: () => getKros(year, level.program, level.activity),
    enabled: !!level.activity,
  })
  const ros = useQuery({
    queryKey: ['master-data', 'ros', year, level.program, level.activity, level.kro],
    queryFn: () => getRos(year, level.program, level.activity, level.kro),
    enabled: !!level.kro,
  })
  const unavailable = years.isError || years.data?.length === 0

  // Isian draf yang tidak berlaku lagi (RO dinonaktifkan, kategori dimatikan) dikosongkan dan diberi tahu.
  const staleRo = !!level.rowId && ros.isSuccess && !ros.data.some((item) => item.id === level.rowId)
  const categoryRow = categories.find((row) => row.code === category)
  const staleCategory = !!category && !!categoryRow && !categoryRow.is_active
  // Disesuaikan saat render (seperti pergantian tahun di atas), bukan di effect: tidak ada render dengan isian basi.
  if (staleRo) {
    setLevel({ ...level, rowId: '' })
    setNotices((current) => [...current, 'Rincian Output di draf ini sudah tidak tersedia. Pilih ulang RO.'])
  }
  if (staleCategory) {
    setCategory('')
    setNotices((current) => [...current, 'Kategori di draf ini sedang tidak dipakai. Pilih kategori lain.'])
  }

  const stored = (kind: DocumentKind) => (kept[kind] ? storedFile(saved, kind) : null)
  const hasFile = (kind: DocumentKind) => !!files[kind] || !!stored(kind)

  /** Isian yang sudah diisi; yang kosong tidak dikirim (di draf berarti belum diisi). */
  function draftBody(): FormData {
    const form = new FormData(formRef.current ?? undefined)
    const body = new FormData()
    if (level.rowId) body.set('master_ro_row_id', level.rowId)
    if (year) body.set('fiscal_year', String(year))
    for (const name of ['title', 'description'] as const) {
      const value = String(form.get(name) ?? '').trim()
      if (value) body.set(name, value)
    }
    if (category) body.set('proposal_category', category)
    appendFiles(body, files, saved, kept)
    return body
  }

  function afterSave(result: RequestDraft) {
    queryClient.setQueryData(draftKey(result.id), result)
    void queryClient.invalidateQueries({ queryKey: DRAFTS_KEY, exact: true })
    setSaved(result)
    setFiles({ tor: null, rab: null })
    setKept({ tor: true, rab: true })
  }

  const save = useMutation({
    mutationFn: (body: FormData) => {
      setProgress(null)
      return saveDraft(saved?.id ?? null, body, setProgress)
    },
    onSuccess: (result) => {
      afterSave(result)
      setSavedNote(SAVED_NOTE)
      // Draf baru mendapat alamatnya sendiri agar bisa dibuka lagi; formulir dipasang ulang dari data draf.
      if (!draft) navigate(`/pengajuan/draf/${result.id}`, { replace: true, state: { savedDraft: true } })
    },
  })

  const send = useMutation({
    mutationFn: async (body: FormData) => {
      setProgress(null)
      if (!saved) return createRequest(body, setProgress)
      // Perubahan yang belum disimpan ikut terkirim: draf disimpan dulu, lalu dikirim.
      const latest = await saveDraft(saved.id, body, setProgress)
      afterSave(latest)
      return submitDraft(latest.id)
    },
    onSuccess: (created) => {
      if (saved) {
        queryClient.removeQueries({ queryKey: draftKey(saved.id) })
        void queryClient.invalidateQueries({ queryKey: DRAFTS_KEY, exact: true })
      }
      navigate(`/pengajuan/${created.id}`)
    },
  })

  const remove = useMutation({
    mutationFn: (id: string) => deleteDraft(id),
    onSuccess: (_, id) => {
      queryClient.removeQueries({ queryKey: draftKey(id) })
      void queryClient.invalidateQueries({ queryKey: DRAFTS_KEY, exact: true })
      navigate('/pengajuan')
    },
  })
  const busy = send.isPending || send.isSuccess || save.isPending || remove.isPending || remove.isSuccess

  /** Mengubah satu tingkat mengosongkan semua tingkat di bawahnya. */
  function choose(key: (typeof ORDER)[number], value: string) {
    const keptLevels = Object.fromEntries(ORDER.slice(0, ORDER.indexOf(key)).map((item) => [item, level[item]]))
    setLevel({ ...EMPTY, ...keptLevels, [key]: value })
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    // Tetap terkunci sesudah berhasil: balasan cepat bisa tiba sebelum klik kedua dari klik ganda.
    if (busy) return
    if (!hasFile('tor') || !hasFile('rab')) return setFileError('Lampirkan PDF TOR dan PDF RAB sebelum mengirim.')
    setFileError('')
    setSavedNote('')
    if (saved) return send.mutate(draftBody())
    // Unit tidak dikirim: backend menurunkannya dari baris Master RO.
    const form = new FormData(event.currentTarget)
    const body = new FormData()
    body.set('master_ro_row_id', level.rowId)
    body.set('fiscal_year', String(year))
    body.set('title', String(form.get('title')).trim())
    body.set('description', String(form.get('description')).trim())
    body.set('proposal_category', String(form.get('proposal_category')))
    body.set('tor_file', files.tor as File)
    body.set('rab_file', files.rab as File)
    send.mutate(body)
  }

  function saveAsDraft() {
    if (busy) return
    setFileError('')
    setSavedNote('')
    save.mutate(draftBody())
  }

  async function discard() {
    if (!saved || busy) return
    const ok = await confirm({
      title: 'Hapus draf?', message: 'Isian dan PDF di draf ini dihapus dan tidak bisa dikembalikan.', confirmLabel: 'Hapus draf', danger: true,
    })
    if (ok) remove.mutate(saved.id)
  }

  /** Kosongkan formulir; isian teks dikosongkan oleh tombol type="reset" bawaan browser. */
  function reset() {
    setLevel(EMPTY)
    setCategory('')
    setFiles({ tor: null, rab: null })
    setKept({ tor: false, rab: false })
    setFileError('')
    setSavedNote('')
  }

  const uploader = (kind: DocumentKind, label: string) => (
    <FileUploader
      label={label} required maxSizeMb={MAX_FILE_MB} file={files[kind]}
      onChange={(file) => setFiles((current) => ({ ...current, [kind]: file }))}
      stored={stored(kind)}
      onOpenStored={saved ? () => documents.open(saved.id, kind) : undefined}
    />
  )

  return (
    <>
      {confirmDialog}
      <div className="kepala">
        <div>
          <h1>{saved ? 'Draf pengajuan' : 'Ajukan reviu'}</h1>
          <p>Reviu berjalan otomatis setelah pengajuan dikirim. Hasilnya tampil setelah diverifikasi ROCAN.</p>
        </div>
        <Link to="/pengajuan">Kembali ke daftar</Link>
      </div>

      <form ref={formRef} className="formulir formulir-penuh" onSubmit={submit} onReset={reset}>
        {unavailable && (
          <p className="pesan-info" role="status">
            Data Master RO belum tersedia. Pengajuan dapat dikirim setelah ROCAN mengaktifkan data Master RO.
          </p>
        )}
        {notices.map((notice) => <p key={notice} className="pesan-info" role="status">{notice}</p>)}

        <fieldset disabled={unavailable}>
          <legend>A. Hierarki anggaran</legend>
          {all && <p className="pesan-info" role="status">Pengajuan dibuat untuk satu tahun anggaran. Pilih tahunnya di bilah atas.</p>}
          <div className="field">
            <label htmlFor="program" className="wajib">Program</label>
            <select id="program" required disabled={!year} value={level.program} onChange={(event) => choose('program', event.target.value)}>
              <option value="">Pilih program</option>
              <Options items={programs.data} />
            </select>
          </div>
          <div className="field">
            <label htmlFor="kegiatan" className="wajib">Kegiatan</label>
            <select id="kegiatan" required disabled={!level.program} value={level.activity} onChange={(event) => choose('activity', event.target.value)}>
              <option value="">Pilih kegiatan</option>
              <Options items={activities.data} />
            </select>
          </div>
          <div className="field">
            <label htmlFor="kro" className="wajib">Klasifikasi Rincian Output (KRO)</label>
            <select id="kro" required disabled={!level.activity} value={level.kro} onChange={(event) => choose('kro', event.target.value)}>
              <option value="">Pilih KRO</option>
              <Options items={kros.data} />
            </select>
          </div>
          <div className="field">
            <label htmlFor="ro" className="wajib">Rincian Output (RO)</label>
            <select id="ro" required disabled={!level.kro} value={level.rowId} onChange={(event) => choose('rowId', event.target.value)}>
              <option value="">Pilih RO</option>
              {ros.data?.map((item) => <option key={item.id} value={item.id}>{item.ro.code} – {item.ro.name}</option>)}
            </select>
            {[programs, activities, kros, ros].some((query) => query.isError) && (
              <p className="pesan-error" role="alert">Pilihan tidak dapat dimuat. Muat ulang halaman lalu coba lagi.</p>
            )}
          </div>
          <div className="dua-kolom">
            <div className="field"><span>Unit Eselon I</span><output>{user?.unit_eselon1_name}</output></div>
            <div className="field"><span>Unit Eselon II</span><output>{user?.unit_eselon2_name}</output></div>
          </div>
        </fieldset>

        <fieldset disabled={unavailable}>
          <legend>B. Usulan dan kategori</legend>
          <div className="field">
            <label htmlFor="title" className="wajib">Judul usulan</label>
            <input id="title" name="title" required defaultValue={draft?.title ?? ''} />
          </div>
          <div className="field">
            <label htmlFor="description" className="wajib">Deskripsi</label>
            <textarea id="description" name="description" required defaultValue={draft?.description ?? ''} />
          </div>
          <div className="field">
            <label htmlFor="proposal_category" className="wajib">Kategori usulan</label>
            <select id="proposal_category" name="proposal_category" required value={category} onChange={(event) => setCategory(event.target.value as Category)}>
              <option value="" disabled>Pilih kategori</option>
              <CategoryOptions activeOnly />
            </select>
            <small>Kategori ini akan diperiksa terhadap isi TOR dan RAB.</small>
            <CategoryDescription code={category} placeholder="Deskripsi kategori tampil setelah kategori dipilih." />
          </div>
        </fieldset>

        <fieldset disabled={unavailable}>
          <legend>C. Berkas dokumen</legend>
          {KINDS.map((kind) => <div key={kind}>{uploader(kind, `PDF ${kind.toUpperCase()}`)}</div>)}
        </fieldset>

        {fileError && <p className="pesan-error" role="alert">{fileError}</p>}
        {documents.error && <p className="pesan-error" role="alert">{documents.error}</p>}
        {[send, save, remove].map((mutation, index) => mutation.isError && (
          <p key={index} className="pesan-error" role="alert">{errorMessage(mutation.error)}</p>
        ))}
        {savedNote && <p className="pesan-info" role="status">{savedNote}</p>}
        {(send.isPending || save.isPending) && <UploadProgress value={progress} />}
        <div className="aksi">
          <Link to="/pengajuan" className="button">Batal</Link>
          {saved && <button type="button" className="button button-danger" disabled={busy} onClick={discard}>Hapus draf</button>}
          <button type="reset" className="button" disabled={busy}>Kosongkan</button>
          <button type="button" className="button" disabled={unavailable || busy} onClick={saveAsDraft}>Simpan draf</button>
          <button className="button button-primary" disabled={unavailable || !year || years.isPending || busy}>Kirim pengajuan</button>
        </div>
      </form>
    </>
  )
}
