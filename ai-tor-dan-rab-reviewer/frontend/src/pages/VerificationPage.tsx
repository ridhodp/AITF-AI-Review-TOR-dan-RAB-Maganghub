import { useQuery } from '@tanstack/react-query'
import { useLayoutEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { getChecklist } from '../api/checklists'
import { errorMessage } from '../api/errors'
import { DECISION_LABEL, ERROR_STATUS, getResult, runHeading, sectionRuns, type Evidence } from '../api/results'
import { getRequest } from '../api/reviewRequests'
import FinalizePanel from '../components/FinalizePanel'
import RequestStatusMark from '../components/RequestStatusMark'
import Toast from '../components/Toast'
import { waktu } from '../format'
import { useConfirm } from '../hooks/useConfirm'
import { usePageTitle } from '../hooks/usePageTitle'
import { aiDefault, itemAnchor, needsNote, shownAssessment, tally } from './verification/assessment'
import DocumentPane, { type DocumentView } from './verification/DocumentPane'
import { evidenceView, useReleaseDocuments } from './verification/documents'
import ItemRow from './verification/ItemRow'
import ItemTable from './verification/ItemTable'
import SaveBar from './verification/SaveBar'
import Screening2Section from './verification/Screening2Section'
import { AiFailures, AssessmentProgress, ManualChecks, Tally } from './verification/Summary'
import { isConflict, useVerificationDrafts } from './verification/useVerificationDrafts'
import './VerificationPage.css'

// v2: tampilan awal menjadi Tabel; pilihan "daftar" yang tersimpan dengan kunci lama tidak dipakai lagi.
const LAYOUT_KEY = 'verifikasi-tampilan-v2'
type Layout = 'daftar' | 'tabel'

function readLayout(): Layout {
  try {
    return localStorage.getItem(LAYOUT_KEY) === 'daftar' ? 'daftar' : 'tabel'
  } catch {
    return 'tabel'
  }
}

/** Halaman verifikasi ROCAN: hasil AI (baca saja) dan penilaian ROCAN per item, kategori final, lalu finalisasi. */
export default function VerificationPage() {
  const id = useParams().id!
  const request = useQuery({ queryKey: ['request', id], queryFn: () => getRequest(id) })
  const result = useQuery({ queryKey: ['request', id, 'result'], queryFn: () => getResult(id), retry: false })
  // Teks kriteria tidak ikut di hasil; diambil dari versi checklist yang dipakai. Gagal memuat tidak menghalangi.
  const versionId = result.data?.checklist_version_id
  const checklistQuery = useQuery({ queryKey: ['checklists', 'versi', versionId], queryFn: () => getChecklist(versionId!), enabled: !!versionId, retry: false })

  usePageTitle(request.data ? `Verifikasi – ${request.data.title}` : 'Verifikasi')
  const [view, setView] = useState<DocumentView>({ kind: 'tor' })
  // Item yang buktinya diklik di tabel: setelah pindah ke tampilan daftar, halaman digulir ke item itu.
  const scrollTo = useRef<string | null>(null)
  const [finalising, setFinalising] = useState(false)
  const [onlyPending, setOnlyPending] = useState(false)
  const [layout, setLayoutState] = useState<Layout>(readLayout)
  // Posisi gulir terakhir di tampilan tabel: dipulihkan saat kembali ke tabel (mis. sesudah membuka bukti di dokumen).
  const tableScroll = useRef<number | null>(null)
  function setLayout(next: Layout) {
    if (layout === 'tabel' && next !== 'tabel') tableScroll.current = window.scrollY
    setLayoutState(next)
    try {
      localStorage.setItem(LAYOUT_KEY, next)
    } catch {
      // Penyimpanan tidak tersedia: pilihan berlaku sampai halaman ditutup.
    }
  }
  useLayoutEffect(() => {
    if (layout === 'daftar' && scrollTo.current) {
      document.getElementById(itemAnchor(scrollTo.current))?.scrollIntoView?.({ block: 'center', inline: 'nearest' })
      scrollTo.current = null
    }
    if (layout === 'tabel' && tableScroll.current !== null) {
      window.scrollTo?.(0, tableScroll.current)
      tableScroll.current = null
    }
  }, [layout])
  // PDF yang sudah diunduh untuk penampil dilepas saat halaman ini ditutup.
  useReleaseDocuments(id)
  const [confirmDialog, confirm] = useConfirm()
  const draft = useVerificationDrafts({ id, result: result.data, reload: () => result.refetch(), confirm })

  // Tinggi kepala yang menempel, agar dokumen dan judul kolom tabel menempel tepat di bawahnya.
  const pageRef = useRef<HTMLDivElement>(null)
  const headRef = useRef<HTMLDivElement>(null)
  const loaded = !!result.data && !!request.data
  useLayoutEffect(() => {
    const page = pageRef.current
    const head = headRef.current
    if (!page || !head) return
    const update = () => page.style.setProperty('--tinggi-kepala', `${head.offsetHeight}px`)
    update()
    if (typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(update)
    observer.observe(head)
    return () => observer.disconnect()
  }, [loaded])

  if (result.isPending || request.isPending) return <p className="redup">Memuat hasil reviu…</p>
  if (result.isError || request.isError) {
    return (
      <>
        <p className="pesan-error" role="alert">{errorMessage(result.error ?? request.error)}</p>
        <p><Link to={`/pengajuan/${id}`}>Kembali ke pengajuan</Link></p>
      </>
    )
  }

  const data = result.data
  const final = data.hasil_final
  const { drafts } = draft
  const editable = request.data.status === 'siap_diverifikasi'
  const aiById = new Map((data.hasil_ai?.items ?? []).map((item) => [item.item_id, item]))
  const criteria = new Map((checklistQuery.data?.screening_1_items ?? []).map((item) => [item.item_id, item.criterion]))
  const screening2 = data.hasil_ai?.screening_2
  const missingNote = final.items.filter((item) => needsNote(item, aiById.get(item.item_id), drafts[item.item_id]))
  // Penilaian awal mengikuti hasil AI; yang wajib dinilai ROCAN hanya item yang gagal dinilai AI.
  const aiFailed = final.items.filter((item) => !aiDefault(aiById.get(item.item_id)))
  const pending = aiFailed.filter((item) => !shownAssessment(item, aiById.get(item.item_id), drafts[item.item_id]))
  const shown = onlyPending ? pending : final.items
  // Satker tidak boleh menerima "Gagal diperiksa": item yang gagal dinilai AI wajib dinilai ROCAN dulu.
  const failedByAi = final.items.filter((item) => item.status === ERROR_STATUS)

  // Item yang tidak diubah ROCAN difinalisasi dengan hasil AI (penilaian awalnya); item yang gagal dinilai AI
  // wajib dinilai lebih dulu (tombol Finalisasi nonaktif, lihat SaveBar).
  const startFinalising = () => setFinalising(true)

  const showEvidence = (entry: Evidence, itemId?: string) => {
    // Dokumen tampil di samping daftar: bukti yang diklik di tabel membuka tampilan Daftar + dokumen di item yang sama.
    if (layout === 'tabel') {
      setLayout('daftar')
      scrollTo.current = itemId ?? null
    }
    setView((shown) => evidenceView(entry, shown))
  }

  return (
    <>
      {confirmDialog}
      <div className="halaman-verifikasi" ref={pageRef}>
        <p className="redup jejak"><Link to="/pengajuan">Pengajuan</Link> / <Link to={`/pengajuan/${id}`}>{request.data.title}</Link></p>
        {/* Menempel saat digulir: pilihan tampilan selalu terjangkau. */}
        <div className="kepala kepala-menempel" ref={headRef}>
          <h1>Verifikasi hasil reviu</h1>
          <div className="aksi">
            <div className="pilih-tampilan" role="group" aria-label="Tampilan">
              <button type="button" aria-pressed={layout === 'tabel'} onClick={() => setLayout('tabel')}>Tabel</button>
              <button type="button" aria-pressed={layout === 'daftar'} onClick={() => setLayout('daftar')}>Daftar + dokumen</button>
            </div>
            <span className="kode redup">Revisi {final.revision}</span>
            <RequestStatusMark request={request.data} />
          </div>
        </div>

        <div className={layout === 'tabel' ? 'verifikasi verifikasi-tabel' : 'verifikasi'}>
          {layout === 'daftar' && <DocumentPane id={id} view={view} onKind={(kind) => setView((shown) => ({ kind, reference: shown.reference }))} />}

          <div className="lembar-periksa">
            <div className="rekap-baris">
              <Tally label="AI" counts={tally((data.hasil_ai?.items ?? []).map((item) => item.status))} />
              <Tally label="Verifikator" counts={tally(final.items.map((item) => shownAssessment(item, aiById.get(item.item_id), drafts[item.item_id])))} />
            </div>
            {editable && final.items.length > 0 && (
              <AssessmentProgress
                assessed={aiFailed.length - pending.length} total={aiFailed.length}
                onlyPending={onlyPending} onOnlyPending={setOnlyPending}
              />
            )}
            {/* Sudah difinalisasi: keputusan dan catatan finalisasi, sama seperti yang dilihat Satker. */}
            {data.decision && (
              <dl className="rincian keputusan-final">
                <dt>Keputusan</dt>
                <dd>{DECISION_LABEL[data.decision]} <span className="redup">({waktu(data.finalized_at)})</span></dd>
                <dt>Catatan finalisasi</dt>
                <dd className="catatan-finalisasi">{data.finalization_note || <span className="redup">Tanpa catatan.</span>}</dd>
              </dl>
            )}
            <AiFailures items={data.hasil_ai?.items ?? []} />
            <ManualChecks items={data.hasil_ai?.items ?? []} />
            {layout === 'tabel' && (
              <section className="bagian hasil-checklist" aria-labelledby="checklist-judul">
                <h2 id="checklist-judul">Checklist</h2>
                <ItemTable
                  items={shown} aiById={aiById} criteria={criteria} drafts={drafts} editable={editable}
                  onEdit={draft.edit} onEvidence={showEvidence}
                />
              </section>
            )}

            {/* Urut kode seperti tampilan tabel (I, II, ...); judul kelompok sekali, lalu satu kartu per item checklist. */}
            {layout === 'daftar' && sectionRuns(shown).map((run, runIndex) => (
              <section key={`${runIndex}-${run.section}`} className="kelompok kelompok-butir">
                {runHeading(run, (item) => criteria.get(item.item_id)) && <h2>{run.section}</h2>}
                <ul className="daftar-butir">
                  {run.items.map((item) => (
                    <ItemRow
                      key={item.item_id} item={item} ai={aiById.get(item.item_id)} criterion={criteria.get(item.item_id)}
                      draft={drafts[item.item_id]} editable={editable} onEdit={(patch) => draft.edit(item, patch)} onEvidence={showEvidence}
                    />
                  ))}
                </ul>
              </section>
            ))}
            {final.items.length === 0 && <p className="kosong">Hasil reviu tidak memuat item pemeriksaan.</p>}
            {final.items.length > 0 && shown.length === 0 && <p className="kosong">Semua item yang perlu dinilai sudah dinilai.</p>}

            <Screening2Section
              screening2={screening2} claimed={screening2?.claimed_category ?? request.data.proposal_category}
              finalCategory={draft.category ?? final.final_category} categoryNote={draft.categoryNote ?? final.category_note ?? ''}
              editable={editable} onFinalCategory={draft.chooseCategory} onCategoryNote={draft.writeCategoryNote} onEvidence={showEvidence}
              snapshot={request.data.category_snapshot}
              stacked={layout === 'daftar'}
            />

            <SaveBar
              editable={editable} changes={draft.changes} saving={draft.save.isPending}
              saveError={draft.save.isError ? draft.save.error : null} conflict={isConflict(draft.save.error)}
              missingNote={missingNote} failedByAi={failedByAi} onSave={draft.submit} onFinalise={startFinalising}
            />

          </div>
        </div>
      </div>

      {draft.restored > 0 && editable && (
        <Toast
          message={`${draft.restored} perubahan yang belum disimpan dipulihkan. Tekan Simpan draf untuk menyimpannya.`}
          onClose={draft.dismissRestored}
        />
      )}
      {editable && finalising && <FinalizePanel id={id} category={final.final_category} snapshot={request.data?.category_snapshot} onClose={() => setFinalising(false)} />}
    </>
  )
}
