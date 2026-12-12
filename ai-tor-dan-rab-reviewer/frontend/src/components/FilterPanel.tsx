import type { FormEvent, ReactNode } from 'react'

type Props = {
  title: string
  /** Ada filter yang sedang berlaku. */
  active?: boolean
  /** Isian berbeda dari filter yang berlaku (belum diterapkan). */
  changed?: boolean
  onApply: () => void
  onClear?: () => void
  children: ReactNode
}

/**
 * Panel "Filter pencarian …" yang bisa dilipat (pola AIREN). Isiannya draf: daftar baru berubah setelah
 * "Terapkan" atau Enter. Terbuka sejak awal bila ada filter aktif, supaya filter yang sedang berlaku tidak tersembunyi.
 */
export default function FilterPanel({ title, active = false, changed = false, onApply, onClear, children }: Props) {
  function submit(event: FormEvent) {
    event.preventDefault()
    onApply()
  }
  return (
    <details className="saring-lanjut panel-saring" open={active || undefined}>
      <summary>Filter pencarian {title}</summary>
      <form className="saring" role="search" aria-label={`Filter ${title}`} onSubmit={submit}>
        {children}
        <div className="saring-aksi">
          <button type="submit" className="button button-primary" disabled={!changed}>Terapkan</button>
          {(active || changed) && onClear && <button type="button" className="button" onClick={onClear}>Hapus filter</button>}
        </div>
        {changed && <p className="redup saring-catatan" role="status">Tekan Terapkan untuk memakai filter ini.</p>}
      </form>
    </details>
  )
}
