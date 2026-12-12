import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import {
  DRAFTS_KEY, appendFiles, deleteDraft, fetchDraftDocumentUrl, listDrafts, revisionDraftKey, saveDraft, storedFile, submitDraft,
  type DocumentKind, type RequestDraft,
} from '../api/drafts'
import { errorMessage } from '../api/errors'
import { DECISION_LABEL } from '../api/results'
import {
  MAX_FILE_MB, getRequest, getVersions,
  resubmitRequest, roCode, type ReviewRequest,
} from '../api/reviewRequests'
import CategoryOptions from '../components/CategoryOptions'
import FileUploader from '../components/FileUploader'
import IconButton, { IconLink } from '../components/IconButton'
import Panel from '../components/Panel'
import PipelineProgress from '../components/PipelineProgress'
import UploadProgress from '../components/UploadProgress'
import RequestStatusMark from '../components/RequestStatusMark'
import { ukuranFile, waktu } from '../format'
import { useAuth } from '../hooks/useAuth'
import { useCategories, useCategoryLabel } from '../hooks/useCategories'
import { useConfirm } from '../hooks/useConfirm'
import CategoryDescription from '../components/CategoryDescription'
import { useOpenDocument } from '../hooks/useOpenDocument'
import { usePageTitle } from '../hooks/usePageTitle'
import TableScroll from '../components/TableScroll'

function pair(code?: string | null, name?: string | null) {
  return code || name ? <><span className="kode">{code}</span> {name}</> : '–'
}

function Documents({ request }: { request: ReviewRequest }) {
  const { open: openDocument, error } = useOpenDocument()
  const open = (kind: 'tor' | 'rab') => openDocument(request.id, kind)

  return (
    <>
      <table className="table tabel-berkas">
        <tbody>
          {(['tor', 'rab'] as const).map((kind) => (
            <tr key={kind}>
              <td className="kode">{kind.toUpperCase()}</td>
              <td>{request[`${kind}_filename`]} <span className="redup">({ukuranFile(request[`${kind}_size_bytes`])})</span></td>
              <td className="kolom-ikon"><IconButton icon="mata" label={`Buka ${kind.toUpperCase()}`} onClick={() => open(kind)} /></td>
            </tr>
          ))}
        </tbody>
      </table>
      {error && <p className="pesan-error" role="alert">{error}</p>}
    </>
  )
}

type Hint = { tone: 'info' | 'ok'; text: string; link?: { to: string; label: string }; revise?: boolean }

/** Langkah berikutnya bagi Satker, ditaruh di atas supaya tidak perlu menggulir ke bawah. */
function satkerHint(request: ReviewRequest, { isLatest, latestId, owner }: { isLatest: boolean; latestId?: string; owner: boolean }): Hint | null {
  if (!isLatest && latestId) {
    return { tone: 'info', text: 'Versi ini sudah direvisi.', link: { to: `/pengajuan/${latestId}`, label: 'Lihat versi terbaru' } }
  }
  const result = { to: `/pengajuan/${request.id}/hasil`, label: 'Lihat hasil reviu' }
  switch (request.status) {
    case 'menunggu_review':
    case 'dalam_proses':
      return { tone: 'info', text: 'Reviu otomatis sedang berjalan. Hasilnya tampil di sini begitu reviu selesai.' }
    case 'siap_diverifikasi':
      return { tone: 'info', text: 'Reviu otomatis selesai. Hasilnya belum diverifikasi ROCAN dan dapat berubah.', link: result }
    case 'gagal':
      return { tone: 'info', text: 'Reviu otomatis mengalami kendala. ROCAN akan menjalankannya ulang; Anda tidak perlu mengirim ulang.' }
    case 'selesai_revisi':
      if (!owner) return null
      return { tone: 'info', text: 'Perlu revisi. Periksa hasil reviu, lalu kirim TOR dan RAB yang diperbaiki.', link: result, revise: true }
    case 'selesai_disetujui':
      return { tone: 'ok', text: 'Usulan disetujui.', link: result }
    default:
      return null
  }
}

/** Formulir revisi beserta draf revisinya (bila ada); formulir dipasang setelah draf dimuat. */
function Resubmit({ request }: { request: ReviewRequest }) {
  const drafts = useQuery({ queryKey: revisionDraftKey(request.id), queryFn: () => listDrafts(request.id) })
  if (drafts.isPending) return <p className="redup">Memuat formulir revisi…</p>
  const draft = drafts.data?.[0] ?? null
  return (
    <>
      {drafts.isError && <p className="pesan-error" role="alert">Draf revisi tidak dapat dimuat: {errorMessage(drafts.error)}</p>}
      <ResubmitForm key={draft?.id ?? 'baru'} request={request} draft={draft} />
    </>
  )
}

/** PDF draf revisi tidak pernah dilepas; PDF baru menggantikannya. */
const KEEP_STORED = { tor: true, rab: true }

function ResubmitForm({ request, draft }: { request: ReviewRequest; draft: RequestDraft | null }) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const formRef = useRef<HTMLFormElement>(null)
  const [confirmDialog, confirm] = useConfirm()
  const documents = useOpenDocument(fetchDraftDocumentUrl)
  const categories = useCategories()
  const [saved, setSaved] = useState<RequestDraft | null>(draft)
  const [files, setFiles] = useState<Record<DocumentKind, File | null>>({ tor: null, rab: null })
  const [fileError, setFileError] = useState('')
  const [savedNote, setSavedNote] = useState('')
  const [progress, setProgress] = useState<number | null>(null)
  // Kategori draf yang kini nonaktif tidak bisa dipilih lagi; kembali ke kategori versi ini.
  const draftCategory = draft?.proposal_category
  const usableDraftCategory = draftCategory && (draftCategory === request.proposal_category
    || categories.find((row) => row.code === draftCategory)?.is_active)
  const initialCategory = usableDraftCategory ? draftCategory : request.proposal_category

  const stored = (kind: DocumentKind) => storedFile(saved, kind)
  const hasFile = (kind: DocumentKind) => !!files[kind] || !!stored(kind)
  const refreshDrafts = () => {
    void queryClient.invalidateQueries({ queryKey: revisionDraftKey(request.id) })
    void queryClient.invalidateQueries({ queryKey: DRAFTS_KEY, exact: true })
  }

  /** Isi simpan draf: judul, deskripsi, kategori, dan PDF yang dipilih atau dilepas. */
  function draftBody(): FormData {
    const form = new FormData(formRef.current ?? undefined)
    const body = new FormData()
    if (!saved) body.set('parent_request_id', request.id)
    for (const name of ['title', 'description', 'proposal_category'] as const) {
      const value = String(form.get(name) ?? '').trim()
      if (value) body.set(name, value)
    }
    appendFiles(body, files, saved, KEEP_STORED)
    return body
  }

  function afterSave(result: RequestDraft) {
    setSaved(result)
    setFiles({ tor: null, rab: null })
  }

  const save = useMutation({
    mutationFn: (body: FormData) => {
      setProgress(null)
      return saveDraft(saved?.id ?? null, body, setProgress)
    },
    onSuccess: (result) => {
      afterSave(result)
      // Daftar draf tidak dimuat ulang di sini: formulir yang sedang diisi tidak boleh dipasang ulang.
      void queryClient.invalidateQueries({ queryKey: DRAFTS_KEY, exact: true })
      setSavedNote('Draf revisi tersimpan. Lanjutkan kapan saja dari halaman ini atau daftar pengajuan.')
    },
  })

  const send = useMutation({
    mutationFn: async (body: FormData) => {
      setProgress(null)
      if (!saved) return resubmitRequest(request.id, body, setProgress)
      // Perubahan yang belum disimpan ikut terkirim: draf disimpan dulu, lalu dikirim.
      const latest = await saveDraft(saved.id, body, setProgress)
      afterSave(latest)
      return submitDraft(latest.id)
    },
    onSuccess: (created) => {
      refreshDrafts()
      navigate(`/pengajuan/${created.id}`)
    },
  })

  const remove = useMutation({
    mutationFn: (id: string) => deleteDraft(id),
    // Daftar draf dimuat ulang: formulir dipasang ulang dengan isian versi ini.
    onSuccess: refreshDrafts,
  })
  const busy = send.isPending || send.isSuccess || save.isPending || remove.isPending

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    // Tetap terkunci sesudah berhasil: balasan cepat bisa tiba sebelum klik kedua dari klik ganda.
    if (busy) return
    if (!hasFile('tor') || !hasFile('rab')) return setFileError('Lampirkan PDF TOR dan PDF RAB hasil revisi sebelum mengirim.')
    setFileError('')
    setSavedNote('')
    if (saved) return send.mutate(draftBody())
    const body = new FormData(event.currentTarget)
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
      title: 'Hapus draf revisi?', message: 'Isian dan PDF di draf revisi ini dihapus dan tidak bisa dikembalikan.',
      confirmLabel: 'Hapus draf', danger: true,
    })
    if (ok) remove.mutate(saved.id)
  }

  const uploader = (kind: DocumentKind) => (
    <FileUploader
      label={`PDF ${kind.toUpperCase()} revisi`} maxSizeMb={MAX_FILE_MB} file={files[kind]}
      onChange={(file) => setFiles((current) => ({ ...current, [kind]: file }))}
      stored={stored(kind)}
      onOpenStored={saved ? () => documents.open(saved.id, kind) : undefined}
    />
  )

  return (
    <form ref={formRef} className="formulir formulir-penuh" onSubmit={submit}>
      {confirmDialog}
      <p>Unggah TOR dan RAB yang sudah diperbaiki. Versi ini tetap tersimpan sebagai riwayat.</p>
      {saved && <p className="pesan-info" role="status">Melanjutkan draf revisi yang tersimpan.</p>}
      {uploader('tor')}
      {uploader('rab')}
      <div className="field">
        <label htmlFor="title">Judul usulan</label>
        <input id="title" name="title" required defaultValue={draft?.title ?? request.title} />
      </div>
      <div className="field">
        <label htmlFor="description">Deskripsi</label>
        <textarea id="description" name="description" required defaultValue={draft?.description ?? request.description} />
      </div>
      <div className="field">
        <label htmlFor="proposal_category">Kategori usulan</label>
        <select id="proposal_category" name="proposal_category" defaultValue={initialCategory}>
          <CategoryOptions activeOnly keep={request.proposal_category} />
        </select>
      </div>
      {fileError && <p className="pesan-error" role="alert">{fileError}</p>}
      {documents.error && <p className="pesan-error" role="alert">{documents.error}</p>}
      {[send, save, remove].map((mutation, index) => mutation.isError && (
        <p key={index} className="pesan-error" role="alert">{errorMessage(mutation.error)}</p>
      ))}
      {savedNote && <p className="pesan-info" role="status">{savedNote}</p>}
      {(send.isPending || save.isPending) && <UploadProgress value={progress} />}
      <div className="aksi">
        {saved && <button type="button" className="button button-danger" disabled={busy} onClick={discard}>Hapus draf</button>}
        <button type="button" className="button" disabled={busy} onClick={saveAsDraft}>Simpan draf</button>
        <button className="button button-primary" disabled={busy}>Kirim revisi</button>
      </div>
    </form>
  )
}

const FINAL_STATUSES = ['selesai_revisi', 'selesai_disetujui']
const READY_FOR_ROCAN = ['siap_diverifikasi', ...FINAL_STATUSES]

/**
 * Riwayat per tahap (pola "Histori Dokumen" AIREN): rantai resubmisi usulan ini, terlama dulu
 * (pengajuan awal lalu tiap perbaikan lewat Revisi baru), dengan berkas,
 * tanggal, dan statusnya. Tanggal keputusan memakai updated_at versi yang sudah difinalisasi
 * (backend belum mengirim waktu finalisasi per versi).
 */
function VersionHistory({ chain, currentId, isSatker }: { chain: ReviewRequest[]; currentId: string; isSatker: boolean }) {
  const documents = useOpenDocument()
  if (!chain.length) return null
  return (
    <>
      <TableScroll>
        <table className="table">
          <thead>
            <tr><th>Tahap</th><th>Dokumen</th><th>Diajukan</th><th>Keputusan</th><th>Status</th><th>Tindakan</th></tr>
          </thead>
          <tbody>
            {chain.map((version, index) => {
              const stage = index === 0 ? 'Pengajuan awal' : `Perbaikan ${index}`
              const current = version.id === currentId
              return (
                <tr key={version.id} className={current ? 'dipilih' : undefined}>
                  <td>{stage}<small>Versi {index + 1}{current ? ' (ini)' : ''}</small></td>
                  <td>
                    <div className="dokumen-tautan">
                      {(['tor', 'rab'] as const).map((kind) => (
                        <button key={kind} type="button" className="button-polos" title={version[`${kind}_filename`]} onClick={() => documents.open(version.id, kind)}>
                          <span className="kode">{kind.toUpperCase()}</span> <span className="dokumen-nama">{version[`${kind}_filename`]}</span>
                        </button>
                      ))}
                    </div>
                  </td>
                  <td className="nowrap">{waktu(version.submitted_at)}</td>
                  <td className="nowrap">{FINAL_STATUSES.includes(version.status) ? waktu(version.updated_at) : '–'}</td>
                  <td><RequestStatusMark request={version} /></td>
                  <td>
                    <div className="aksi aksi-ikon">
                      {/* Satu tombol per tahap. Bila hasilnya ada: Hasil reviu (ROCAN ke halaman verifikasi, Satker ke halaman
                          hasil reviu; hasil AI sejak siap diverifikasi). Bila belum: buka halaman tahap itu. */}
                      {READY_FOR_ROCAN.includes(version.status) ? (isSatker ? (
                        <Link className="button button-kecil" to={`/pengajuan/${version.id}/hasil`} aria-label={`Hasil reviu ${stage}`}>
                          Hasil reviu
                        </Link>
                      ) : (
                        <Link className="button button-kecil" to={`/pengajuan/${version.id}/verifikasi`} aria-label={`Hasil reviu ${stage}`}>
                          {version.status === 'siap_diverifikasi' ? 'Verifikasi' : 'Hasil reviu'}
                        </Link>
                      )) : !current && <IconLink icon="mata" to={`/pengajuan/${version.id}`} label={`Buka ${stage}`} />}
                    </div>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </TableScroll>
      {documents.error && <p className="pesan-error" role="alert">{documents.error}</p>}
    </>
  )
}

export default function RequestDetailPage() {
  const id = useParams().id!
  const categoryLabel = useCategoryLabel()
  const user = useAuth((state) => state.user)
  // Diisi FinalizePanel: cap dijatuhkan sekali, tepat setelah finalisasi.
  const location = useLocation()
  const stamped = (location.state as { stamped?: boolean } | null)?.stamped === true
  const request = useQuery({ queryKey: ['request', id], queryFn: () => getRequest(id) })
  const versions = useQuery({ queryKey: ['request', id, 'versions'], queryFn: () => getVersions(id) })
  const data = request.data
  usePageTitle(data?.title)
  const isSatker = user?.role === 'satker'
  // Formulir revisi berupa panel; tautan "Lanjutkan" draf revisi (…#kirim-revisi) langsung membukanya.
  const [revising, setRevising] = useState(location.hash === '#kirim-revisi')
  useEffect(() => {
    if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView?.()
  }, [location.hash, request.isSuccess, versions.isSuccess])

  if (request.isPending) return <p className="redup">Memuat pengajuan…</p>
  if (request.isError || !data) {
    return (
      <>
        <p className="pesan-error" role="alert">{errorMessage(request.error)}</p>
        <p><Link to="/pengajuan">Kembali ke daftar</Link></p>
      </>
    )
  }

  const h = data.hierarchy_snapshot ?? {}
  const chain = versions.data ?? []
  const isLatest = chain.at(-1)?.id === data.id
  // Riwayat = rantai resubmisi usulan ini (pengajuan baru untuk RO yang sama adalah usulan tersendiri).
  // Jumlah revisi tidak dibatasi (permintaan ROCAN).
  const versionIndex = chain.findIndex((version) => version.id === data.id)
  const mayResubmit = isSatker && data.satker_id === user?.id && data.status === 'selesai_revisi' && isLatest
  // Menunggu riwayat versi: versi terbaru dihitung dari sana.
  const hint = isSatker && versions.isSuccess
    ? satkerHint(data, { isLatest, latestId: chain.at(-1)?.id, owner: data.satker_id === user?.id })
    : null

  return (
    <>
      <div className="kepala">
        <div>
          <p className="redup"><Link to="/pengajuan">Pengajuan</Link>{versionIndex >= 0 && ` / Versi ${versionIndex + 1}`}</p>
          <h1>{data.title}</h1>
        </div>
        {data.status === 'selesai_disetujui' || data.status === 'selesai_revisi' ? (
          <span role="img" aria-label={`Keputusan: ${DECISION_LABEL[data.status]}`} className={stamped ? 'cap cap-jatuh' : 'cap'}>
            {DECISION_LABEL[data.status]}
          </span>
        ) : (
          <RequestStatusMark request={data} />
        )}
      </div>

      {hint && (
        <p className={`${hint.tone === 'ok' ? 'pesan-ok' : 'pesan-info'} langkah${hint.revise && mayResubmit ? ' langkah-aksi' : ''}`} role="status">
          <span>
            {hint.text}{' '}
            {hint.link && (hint.link.to.startsWith('#')
              ? <a href={hint.link.to}>{hint.link.label}</a>
              : <Link to={hint.link.to}>{hint.link.label}</Link>)}
          </span>
          {hint.revise && mayResubmit && (
            <button type="button" className="button button-primary button-kecil" onClick={() => setRevising(true)}>Revisi baru</button>
          )}
        </p>
      )}

      <dl className="rincian">
        <dt>Kode RO</dt><dd className="kode">{roCode(data)}</dd>
        <dt>Program</dt><dd>{pair(h.program_code, h.program_name)}</dd>
        <dt>Kegiatan</dt><dd>{pair(h.activity_code, h.activity_name)}</dd>
        <dt>KRO</dt><dd>{pair(h.kro_code, h.kro_name)}</dd>
        <dt>RO</dt><dd>{pair(h.ro_code, h.ro_name)}</dd>
        <dt>Unit Eselon I</dt><dd>{h.unit_eselon1_name ?? '–'}</dd>
        <dt>Unit Eselon II</dt><dd>{h.unit_eselon2_name ?? '–'}</dd>
        <dt>Tahun anggaran</dt><dd className="kode">{data.fiscal_year}</dd>
        <dt>Kategori usulan</dt><dd>{categoryLabel(data.proposal_category, data.category_snapshot)}<CategoryDescription code={data.proposal_category} /></dd>
        <dt>Deskripsi</dt><dd>{data.description}</dd>
        <dt>Diajukan</dt><dd>{waktu(data.submitted_at)}</dd>
      </dl>

      <section className="bagian">
        <h2>Progres reviu</h2>
        <PipelineProgress request={data} />
      </section>

      <section className="bagian">
        <h2>Berkas</h2>
        <Documents request={data} />
      </section>

      <section className="bagian">
        <h2>Riwayat dokumen</h2>
        {versions.isError && <p className="pesan-error" role="alert">{errorMessage(versions.error)}</p>}
        <VersionHistory chain={chain} currentId={data.id} isSatker={isSatker} />
      </section>

      {revising && mayResubmit && (
        <Panel title="Kirim revisi" onClose={() => setRevising(false)}>
          <Resubmit request={data} />
        </Panel>
      )}
    </>
  )
}
