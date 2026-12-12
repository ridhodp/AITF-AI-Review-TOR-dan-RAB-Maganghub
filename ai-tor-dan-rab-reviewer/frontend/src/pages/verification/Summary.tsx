import { ERROR_STATUS, RESULT_STATUSES, resultStatus, type ResultItem, type ResultStatus } from '../../api/results'
import { itemAnchor } from './assessment'

/** Ringkasan per status (AI atau ROCAN) di atas lembar periksa. "Gagal diperiksa" hanya muncul bila ada. */
export function Tally({ label, counts }: { label: string; counts: Record<ResultStatus, number> }) {
  return (
    <div className="rekap" role="group" aria-label={`Rekap ${label}`}>
      <span className="rekap-judul">{label}</span>
      <span className="rekap-angka">
        {RESULT_STATUSES.filter((status) => status !== ERROR_STATUS || counts[status] > 0).map((status) => (
          <span key={status} className={`rekap-${resultStatus(status).tone}`}>
            <strong>{counts[status]}</strong> {resultStatus(status).label}
          </span>
        ))}
      </span>
    </div>
  )
}

type ProgressProps = { assessed: number; total: number; onlyPending: boolean; onOnlyPending: (value: boolean) => void }

/**
 * Penilaian awal mengikuti hasil AI, jadi yang wajib dinilai ROCAN hanya item yang gagal dinilai AI:
 * "N dari M item yang gagal dinilai AI sudah dinilai" beserta filter item yang masih perlu dinilai.
 */
export function AssessmentProgress({ assessed, total, onlyPending, onOnlyPending }: ProgressProps) {
  if (total === 0) {
    return <p className="progres-periksa redup" role="status">Penilaian awal mengikuti hasil AI. Ubah pilihan pada item yang Anda nilai berbeda.</p>
  }
  return (
    <div className="progres-periksa">
      <span role="status"><strong>{assessed}</strong> dari {total} item yang gagal dinilai AI sudah dinilai</span>
      <progress max={total} value={assessed} aria-hidden="true" />
      <label className="centang">
        <input type="checkbox" checked={onlyPending} onChange={(event) => onOnlyPending(event.target.checked)} />
        Hanya yang perlu dinilai
      </label>
    </div>
  )
}

function goTo(itemId: string) {
  const target = document.getElementById(itemAnchor(itemId))
  if (!target) return
  target.scrollIntoView({ behavior: 'smooth', block: 'center' })
  target.focus({ preventScroll: true })
}

type ReasonGroupsProps = { reasons: Map<string, ResultItem[]>; label: string; title: (total: number) => string }

/** Kotak terlipat: alasan beserta kode itemnya (bisa diklik untuk melompat ke item). */
function ReasonGroups({ reasons, label, title }: ReasonGroupsProps) {
  if (reasons.size === 0) return null
  const total = [...reasons.values()].reduce((sum, list) => sum + list.length, 0)
  return (
    <details className="pesan-info gagal-ai" role="note" aria-label={label}>
      <summary><strong>{title(total)}</strong> ({reasons.size} alasan)</summary>
      <ul className="gagal-ai-daftar">
        {[...reasons].map(([reason, list]) => (
          <li key={reason}>
            <span className="gagal-ai-alasan">{reason}</span>
            <span className="gagal-ai-kode">
              {list.map((item) => (
                <button
                  key={item.item_id} type="button" className="button-polos kode"
                  aria-label={`Lihat ${item.display_code ?? item.item_id}`} onClick={() => goTo(item.item_id)}
                >
                  {item.display_code ?? item.item_id}
                </button>
              ))}
            </span>
          </li>
        ))}
      </ul>
    </details>
  )
}

function groupBy(items: ResultItem[], reasonOf: (item: ResultItem) => string | null): Map<string, ResultItem[]> {
  const reasons = new Map<string, ResultItem[]>()
  for (const item of items) {
    const reason = reasonOf(item)
    if (reason !== null) reasons.set(reason, [...(reasons.get(reason) ?? []), item])
  }
  return reasons
}

/**
 * Item yang gagal dinilai AI, dikelompokkan per alasan. Terlipat bila banyak; di item sendiri cukup ditulis "–".
 */
export function AiFailures({ items }: { items: ResultItem[] }) {
  const reasons = groupBy(items, (item) => (item.status === ERROR_STATUS ? item.error_reason || 'Tanpa keterangan.' : null))
  return <ReasonGroups reasons={reasons} label="Item yang gagal dinilai AI" title={(total) => `${total} item gagal dinilai AI`} />
}

/**
 * Item yang hasil AI-nya dipakai tetapi perlu diperiksa ROCAN (mis. "Sesuai" tanpa bukti kutipan di TOR).
 * Tidak wajib dinilai sebelum finalisasi; penanda yang sama ada di item itu sendiri.
 */
export function ManualChecks({ items }: { items: ResultItem[] }) {
  const reasons = groupBy(items, (item) => (item.status !== ERROR_STATUS && item.needs_check ? item.needs_check : null))
  return <ReasonGroups reasons={reasons} label="Item yang perlu diperiksa manual" title={(total) => `${total} item perlu diperiksa manual`} />
}
