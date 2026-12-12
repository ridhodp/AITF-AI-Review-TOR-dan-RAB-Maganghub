import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

type Props = {
  message: string
  onClose: () => void
  /** Lama tampil sebelum naik dan hilang sendiri, dalam milidetik. */
  duration?: number
}

/** Lama animasi keluar; sama dengan `.toast-keluar` di index.css. */
export const TOAST_EXIT_MS = 200

/** Satu wadah di atas layar untuk semua pemberitahuan: beberapa sekaligus ditumpuk ke bawah, tidak saling menutupi. */
function toastArea(): HTMLElement {
  let area = document.querySelector<HTMLElement>('.toast-area')
  if (!area) {
    area = document.createElement('div')
    area.className = 'toast-area'
    document.body.appendChild(area)
  }
  return area
}

/** Pemberitahuan singkat yang turun dari atas layar, lalu naik dan hilang sendiri; tidak menghalangi pekerjaan. */
export default function Toast({ message, onClose, duration = 5000 }: Props) {
  // Disimpan di ref agar fungsi baru dari setiap render induk tidak mengulang hitungan waktu.
  const close = useRef(onClose)
  useEffect(() => {
    close.current = onClose
  })
  const [leaving, setLeaving] = useState(false)
  useEffect(() => {
    const timer = window.setTimeout(() => setLeaving(true), duration)
    return () => window.clearTimeout(timer)
  }, [duration])
  // Ditutup setelah animasi keluar selesai. Memakai waktu, bukan animationend, agar tetap tertutup
  // walau animasi dimatikan (prefers-reduced-motion) atau tidak berjalan.
  useEffect(() => {
    if (!leaving) return
    const timer = window.setTimeout(() => close.current(), TOAST_EXIT_MS)
    return () => window.clearTimeout(timer)
  }, [leaving])

  return createPortal(
    <div className={leaving ? 'toast toast-keluar' : 'toast'} role="status">
      <span>{message}</span>
      <button type="button" className="toast-tutup" aria-label="Tutup pemberitahuan" onClick={() => setLeaving(true)}>×</button>
    </div>,
    toastArea(),
  )
}
