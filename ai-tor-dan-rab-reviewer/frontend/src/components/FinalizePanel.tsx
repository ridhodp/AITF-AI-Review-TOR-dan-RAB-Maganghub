import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { errorMessage } from '../api/errors'
import { DECISION_LABEL, finalize, type Decision } from '../api/results'
import type { Category } from '../api/reviewRequests'
import { useCategoryLabel, type CategorySnapshot } from '../hooks/useCategories'
import { useConfirm } from '../hooks/useConfirm'
import Panel from './Panel'

const DECISIONS: Decision[] = ['selesai_disetujui', 'selesai_revisi']

type Props = { id: string; category: Category | null; snapshot?: CategorySnapshot; onClose: () => void }

/**
 * Keputusan akhir ROCAN. Kategori tidak dipilih lagi di sini: yang dipakai kategori final yang disimpan saat verifikasi
 * (bagian Kategori). Keputusan dipilih dengan dua tombol, lalu dikonfirmasi sekali lagi sebelum dikirim:
 * setelah ini hasil terlihat oleh Satker dan tidak dapat diubah lagi.
 */
export default function FinalizePanel({ id, category, snapshot, onClose }: Props) {
  const navigate = useNavigate()
  const categoryLabel = useCategoryLabel()
  const queryClient = useQueryClient()
  const [decision, setDecision] = useState<Decision | null>(null)
  const [missing, setMissing] = useState(false)
  const [noteMissing, setNoteMissing] = useState(false)
  const [confirmDialog, confirm] = useConfirm()
  const send = useMutation({
    mutationFn: (body: Parameters<typeof finalize>[1]) => finalize(id, body),
    onSuccess: (result) => {
      queryClient.setQueryData(['request', id, 'result'], result)
      queryClient.invalidateQueries({ queryKey: ['request', id], exact: true })
      queryClient.invalidateQueries({ queryKey: ['requests'] })
      // `stamped` memicu animasi cap satu kali di halaman pengajuan.
      navigate(`/pengajuan/${id}`, { state: { stamped: true } })
    },
  })

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    // Tetap terkunci sesudah berhasil: balasan cepat bisa tiba sebelum klik kedua dari klik ganda.
    if (send.isPending || send.isSuccess || !category) return
    const note = String(new FormData(event.currentTarget).get('note') ?? '').trim()
    setMissing(!decision)
    setNoteMissing(!note)
    if (!decision || !note) return
    const ok = await confirm({
      title: 'Finalisasi hasil reviu?',
      message: (
        <>
          <p>Keputusan <strong>{DECISION_LABEL[decision]}</strong> dengan kategori final <strong>{categoryLabel(category, snapshot)}</strong>.</p>
          <p>Hasil langsung terlihat oleh Satuan Kerja dan tidak dapat diubah lagi.</p>
        </>
      ),
      confirmLabel: 'Ya, finalisasi',
    })
    if (ok && !send.isPending && !send.isSuccess) send.mutate({ decision, note })
  }

  return (
    <Panel title="Finalisasi" onClose={onClose}>
      <form className="formulir" onSubmit={submit} noValidate>
        <p>Setelah difinalisasi, hasil dapat dilihat Satuan Kerja dan tidak dapat diubah lagi.</p>
        <fieldset className="pilih-keputusan">
          <legend>Keputusan</legend>
          <div className="pilih-tombol pilih-tombol-besar" role="group" aria-label="Keputusan">
            {DECISIONS.map((value) => (
              <button
                key={value} type="button" aria-pressed={decision === value}
                className={value === 'selesai_disetujui' ? 'pilih-ok' : 'pilih-bad'}
                onClick={() => { setDecision(value); setMissing(false) }}
              >
                <span aria-hidden="true" className="pilih-ikon">{value === 'selesai_disetujui' ? '✓' : '↺'}</span>
                {DECISION_LABEL[value]}
              </button>
            ))}
          </div>
          {missing && <small className="pesan-wajib" role="alert">Pilih keputusan terlebih dahulu.</small>}
          <small className="redup">“Perlu revisi” meminta Satuan Kerja mengunggah TOR dan RAB yang diperbaiki.</small>
        </fieldset>
        <dl className="rincian">
          <dt>Kategori final</dt>
          <dd>{category ? categoryLabel(category, snapshot) : 'Belum ditetapkan'}</dd>
        </dl>
        {!category && (
          <p className="pesan-info" role="alert">Tetapkan kategori final di bagian Kategori, lalu simpan draf.</p>
        )}
        <div className="field">
          <label htmlFor="note" className="wajib">Catatan finalisasi</label>
          <textarea
            id="note" name="note" maxLength={5000} required aria-invalid={noteMissing || undefined}
            aria-describedby="note-keterangan" onChange={(event) => { if (event.target.value.trim()) setNoteMissing(false) }}
          />
          {noteMissing && <small className="pesan-wajib" role="alert">Tulis catatan finalisasi terlebih dahulu.</small>}
          <small id="note-keterangan">Wajib diisi. Terlihat oleh Satuan Kerja dan verifikator setelah finalisasi.</small>
        </div>
        {send.isError && <p className="pesan-error" role="alert">{errorMessage(send.error)}</p>}
        <div className="aksi"><button className="button button-primary" disabled={!category || send.isPending || send.isSuccess}>Finalisasi hasil</button></div>
      </form>
      {confirmDialog}
    </Panel>
  )
}
