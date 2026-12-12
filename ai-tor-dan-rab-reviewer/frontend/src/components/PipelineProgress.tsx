import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { errorMessage, isMissingEndpoint } from '../api/errors'
import { startWithoutAi } from '../api/results'
import { getProgress, PIPELINE_STAGES, retryReview, type ReviewRequest, type StageStatus } from '../api/reviewRequests'
import { waktu } from '../format'
import { useAuth } from '../hooks/useAuth'
import { useConfirm } from '../hooks/useConfirm'
import StatusMark, { type Tone } from './StatusMark'
import WaitingForBackend from './WaitingForBackend'

const STAGE_STATUS: Record<StageStatus, { tone: Tone; label: string }> = {
  menunggu: { tone: 'idle', label: 'Menunggu' },
  berjalan: { tone: 'wait', label: 'Berjalan' },
  selesai: { tone: 'ok', label: 'Selesai' },
  gagal: { tone: 'bad', label: 'Gagal' },
  dilewati: { tone: 'idle', label: 'Dilewati' },
}

const RUNNING = ['menunggu_review', 'dalam_proses']

type StageItem = { status: StageStatus; started_at?: string | null; finished_at?: string | null }

/** Waktu yang sesuai status: tahap gagal tidak "selesai", tahap yang dilewati tidak punya waktu. */
function StageTime({ item }: { item?: StageItem }) {
  if (!item || item.status === 'dilewati') return null
  if (item.finished_at) return <small>{item.status === 'gagal' ? 'Gagal' : 'Selesai'} {waktu(item.finished_at)}</small>
  if (item.started_at) return <small>Mulai {waktu(item.started_at)}</small>
  return null
}

/** Progres T1–T8; diperbarui tiap 5 detik selama reviu belum selesai (PRD FR-PRG-01). */
export default function PipelineProgress({ request }: { request: ReviewRequest }) {
  const queryClient = useQueryClient()
  const isRocan = useAuth((state) => state.user?.role) === 'rocan'
  const key = ['request', request.id, 'progress']
  const progress = useQuery({
    queryKey: key,
    queryFn: () => getProgress(request.id),
    retry: false,
    // Berhenti bertanya bila endpoint gagal (mis. belum ada di backend); jangan memanggil berulang tanpa akhir.
    refetchInterval: (query) =>
      query.state.status !== 'error' && RUNNING.includes(query.state.data?.request_status ?? request.status) ? 5000 : false,
  })
  const retry = useMutation({
    mutationFn: () => retryReview(request.id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['request', request.id], exact: true })
      queryClient.invalidateQueries({ queryKey: key })
    },
  })
  const navigate = useNavigate()
  const [confirmDialog, confirm] = useConfirm()
  // Alternatif "Coba ulang reviu": ROCAN menilai sendiri semua item, lalu langsung ke halaman verifikasi.
  const withoutAi = useMutation({
    mutationFn: () => startWithoutAi(request.id),
    onSuccess: (result) => {
      queryClient.setQueryData(['request', request.id, 'result'], result)
      queryClient.invalidateQueries({ queryKey: ['request', request.id], exact: true })
      queryClient.invalidateQueries({ queryKey: ['requests'] })
      navigate(`/pengajuan/${request.id}/verifikasi`)
    },
  })
  async function startWithoutAiReview() {
    const ok = await confirm({
      title: 'Verifikasi tanpa AI?',
      message: (
        <p>
          Reviu AI tidak akan dijalankan lagi untuk pengajuan ini. Semua item dinilai sendiri oleh ROCAN, dan setiap
          item wajib dinilai sebelum finalisasi.
        </p>
      ),
      confirmLabel: 'Mulai verifikasi',
    })
    if (ok) withoutAi.mutate()
  }
  const busy = retry.isPending || retry.isSuccess || withoutAi.isPending || withoutAi.isSuccess

  // Status berpindah (mis. siap diverifikasi): muat ulang rincian pengajuan, riwayat versinya (tombol Verifikasi), dan daftar.
  const reported = progress.data?.request_status
  useEffect(() => {
    if (!reported || reported === request.status) return
    queryClient.invalidateQueries({ queryKey: ['request', request.id], exact: true })
    queryClient.invalidateQueries({ queryKey: ['request', request.id, 'versions'] })
    queryClient.invalidateQueries({ queryKey: ['requests'] })
  }, [reported, request.status, request.id, queryClient])

  if (progress.isError && isMissingEndpoint(progress.error)) return <WaitingForBackend what="progres reviu" />
  if (progress.isError) return <p className="pesan-error" role="alert">{errorMessage(progress.error)}</p>
  if (!progress.data) return <p className="redup">Memuat progres…</p>

  const byStage = new Map((progress.data.stages ?? []).map((item) => [item.stage, item]))
  return (
    <>
      {!progress.data.run_id && <p className="redup">Reviu belum dimulai. Tahap berjalan otomatis setelah pengajuan masuk antrean.</p>}
      <ol className="progres">
        {PIPELINE_STAGES.map(({ stage, label }, index) => {
          const item = byStage.get(stage)
          const status = STAGE_STATUS[item?.status ?? 'menunggu']
          return (
            <li key={stage} className={`progres-${item?.status ?? 'menunggu'}`}>
              <span className="progres-nomor" aria-hidden="true">{index + 1}</span>
              <div>
                <strong>{label}</strong>
                <StageTime item={item} />
                {item?.message && <p className="pesan-error">{item.message}</p>}
              </div>
              <StatusMark {...status} />
            </li>
          )
        })}
      </ol>
      {isRocan && request.status === 'gagal' && (
        <div className="aksi" style={{ marginTop: '1rem' }}>
          {confirmDialog}
          <button type="button" className="button button-primary" disabled={busy} onClick={() => retry.mutate()}>Coba ulang reviu</button>
          <button type="button" className="button" disabled={busy} onClick={startWithoutAiReview}>Verifikasi tanpa AI</button>
          {retry.isError && <p className="pesan-error" role="alert">{errorMessage(retry.error)}</p>}
          {withoutAi.isError && <p className="pesan-error" role="alert">{errorMessage(withoutAi.error)}</p>}
        </div>
      )}
    </>
  )
}
