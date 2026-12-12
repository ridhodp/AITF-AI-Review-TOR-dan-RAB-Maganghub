import { useEffect, useId, useRef, type ReactNode } from 'react'

type Props = { title: string; onClose: () => void; children: ReactNode }

/**
 * Panel samping sebagai dialog modal bawaan browser: fokus masuk ke panel,
 * Esc menutup, isi halaman di belakangnya tidak bisa disentuh, fokus kembali ke pembuka.
 */
export default function Panel({ title, onClose, children }: Props) {
  const ref = useRef<HTMLDialogElement>(null)
  const titleId = useId()

  useEffect(() => {
    const dialog = ref.current
    // StrictMode menjalankan efek dua kali; showModal pada dialog terbuka melempar error.
    if (dialog && !dialog.open) dialog.showModal()
  }, [])

  return (
    <dialog ref={ref} className="panel" aria-labelledby={titleId} onClose={onClose}>
      <div className="kepala">
        <h2 id={titleId}>{title}</h2>
        <button type="button" className="button-polos" onClick={() => ref.current?.close()}>Tutup</button>
      </div>
      {children}
    </dialog>
  )
}
