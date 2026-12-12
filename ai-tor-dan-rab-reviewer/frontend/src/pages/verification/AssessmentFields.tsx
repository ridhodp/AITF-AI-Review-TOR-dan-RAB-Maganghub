import { useLayoutEffect, useRef } from 'react'
import { ROCAN_STATUSES, resultStatus, type ResultItem } from '../../api/results'
import { needsNote, noteOf, shownAssessment, type AssessmentSource, type Draft } from './assessment'

/**
 * Tanda hanya untuk item yang belum punya penilaian sama sekali (AI gagal menilai dan ROCAN belum memilih).
 * Apakah pilihan dibuat ROCAN atau mengikuti AI tidak ditandai: perbandingannya dengan AI ada di bawah tombol.
 */
export function AssessmentTag({ source }: { source: AssessmentSource }) {
  return source === 'none' ? <span className="tanda-nilai tanda-nilai-belum">Belum dinilai</span> : null
}

/** Ikon kecil di tombol penilaian: centang dalam lingkaran (Sesuai) dan silang dalam lingkaran (Tidak sesuai). */
function ChoiceIcon({ ok }: { ok: boolean }) {
  return (
    <svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2.2} strokeLinecap="round" strokeLinejoin="round">
      <circle cx="12" cy="12" r="9.5" />
      <path d={ok ? 'M8 12.5l2.7 2.7L16 9.8' : 'M9 9l6 6M15 9l-6 6'} />
    </svg>
  )
}

export type AssessProps = { idPrefix: string; item: ResultItem; ai?: ResultItem; draft?: Draft; onEdit: (patch: Draft) => void }

/**
 * Dua tombol penilaian ROCAN berdampingan, terpilih sesuai hasil AI sampai ROCAN mengubahnya. Di bawahnya keterangan
 * apakah pilihan itu sama dengan penilaian AI.
 */
export function AssessmentChoice({ item, ai, draft, onEdit }: AssessProps) {
  const assessment = shownAssessment(item, ai, draft)
  const code = item.display_code ?? ''
  const aiStatus = ai && ROCAN_STATUSES.find((status) => status === ai.status)
  const comparison = !assessment || !aiStatus
    ? null
    : assessment === aiStatus
      ? 'Sama dengan penilaian AI'
      : `Berbeda dari penilaian AI (${resultStatus(aiStatus).label})`
  return (
    <div className="pilih-nilai">
      <div className="pilih-tombol pilih-pil" role="group" aria-label={`Penilaian verifikator ${code}`.trim()}>
        {ROCAN_STATUSES.map((status) => {
          const { tone, label } = resultStatus(status)
          return (
            <button
              key={status} type="button" aria-pressed={assessment === status}
              className={tone === 'ok' ? 'pilih-ok' : 'pilih-bad'}
              onClick={() => { if (assessment !== status) onEdit({ status }) }}
            >
              <ChoiceIcon ok={tone === 'ok'} />{label}
            </button>
          )
        })}
      </div>
      {comparison && (
        <small className={aiStatus && assessment !== aiStatus ? 'banding-ai banding-ai-beda' : 'banding-ai'}>{comparison}</small>
      )}
    </div>
  )
}

/** Kotak Catatan ROCAN; di tabel labelnya hanya untuk pembaca layar karena sudah ada judul kolom. */
export function NoteField({ idPrefix, item, ai, draft, onEdit, compact }: AssessProps & { compact?: boolean }) {
  const missing = needsNote(item, ai, draft)
  const value = noteOf(item, draft)
  // Kotak membesar mengikuti isinya (tanpa pegangan tarik di pojok); tinggi minimum diatur CSS.
  const box = useRef<HTMLTextAreaElement>(null)
  useLayoutEffect(() => {
    const element = box.current
    if (!element) return
    element.style.height = 'auto'
    const border = element.offsetHeight - element.clientHeight
    element.style.height = `${element.scrollHeight + border}px`
  }, [value])
  return (
    <div className="field catatan-rocan">
      <label htmlFor={`${idPrefix}-catatan`} className={compact ? 'sr-only' : undefined}>Catatan verifikator</label>
      {/* Nama untuk pembaca layar memuat kode item agar setiap kotak bisa dibedakan; diawali teks label yang terlihat. */}
      <textarea
        ref={box} id={`${idPrefix}-catatan`} aria-label={`Catatan verifikator ${item.display_code ?? ''}`.trim()} value={value}
        required={missing} aria-invalid={missing || undefined} maxLength={5000}
        placeholder={missing ? 'Tulis alasan penilaian Anda…' : 'Catatan untuk Satker (opsional)'}
        onChange={(event) => onEdit({ rocan_note: event.target.value })}
      />
      {missing && <small>Wajib diisi karena penilaian Anda berbeda dari AI.</small>}
    </div>
  )
}
