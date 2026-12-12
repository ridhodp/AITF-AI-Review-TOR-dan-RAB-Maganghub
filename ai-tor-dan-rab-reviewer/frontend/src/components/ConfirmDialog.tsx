import { useEffect, useId, useRef, type ReactNode } from 'react'

export type ConfirmOptions = {
  title: string
  message: ReactNode
  /** Label tombol yang menjalankan aksi, mis. "Nonaktifkan". */
  confirmLabel: string
  /** Aksi yang menghapus atau mematikan sesuatu: tombolnya merah. */
  danger?: boolean
}

/**
 * Dialog modal bawaan browser: fokus masuk ke dialog, halaman di belakang tidak bisa disentuh,
 * dan Esc berarti batal. Fokus awal di "Batal" agar Enter yang tidak sengaja tidak menjalankan aksi.
 */
export default function ConfirmDialog({ title, message, confirmLabel, danger, onAnswer }: ConfirmOptions & { onAnswer: (ok: boolean) => void }) {
  const ref = useRef<HTMLDialogElement>(null)
  const cancel = useRef<HTMLButtonElement>(null)
  const titleId = useId()
  const messageId = useId()

  useEffect(() => {
    const dialog = ref.current
    // StrictMode menjalankan efek dua kali; showModal pada dialog terbuka melempar error.
    if (dialog && !dialog.open) dialog.showModal()
    cancel.current?.focus()
  }, [])

  return (
    <dialog
      ref={ref} className="konfirmasi" role="alertdialog" aria-labelledby={titleId} aria-describedby={messageId}
      onCancel={(event) => { event.preventDefault(); onAnswer(false) }}
    >
      <h2 id={titleId}>{title}</h2>
      <div id={messageId} className="konfirmasi-isi">{message}</div>
      <div className="aksi">
        <button ref={cancel} type="button" className="button" onClick={() => onAnswer(false)}>Batal</button>
        <button type="button" className={danger ? 'button button-danger-solid' : 'button button-primary'} onClick={() => onAnswer(true)}>
          {confirmLabel}
        </button>
      </div>
    </dialog>
  )
}
