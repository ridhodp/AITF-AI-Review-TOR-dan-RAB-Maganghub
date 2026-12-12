import { useLayoutEffect, useRef, useState, type ReactNode } from 'react'

type Props = { children: ReactNode }

/** Perangkat dengan mouse/touchpad. Di layar sentuh tabel lebar digulir dengan jari seperti biasa (tanpa judul menempel). */
const finePointer = () => window.matchMedia?.('(pointer: fine)').matches ?? true

/**
 * Wadah tabel (`.gulung`) yang judul kolomnya tetap terlihat saat halaman digulir ke bawah, dengan `position: sticky`
 * bawaan browser (mulus, tanpa skrip saat scroll).
 *
 * Wadah ini sengaja bukan wadah gulir (`overflow: clip`): wadah gulir membuat sticky menempel ke wadahnya, bukan ke
 * halaman. Tabel yang lebih lebar dari wadahnya (`.lebar`) digeser ke samping lewat bilah gulir sendiri di bawahnya
 * (menempel di bawah layar selama tabel terlihat); geser dua jari di touchpad dan Shift+roda mouse diteruskan ke bilah
 * itu. Kolom Aksi (`.kol-aksi`) tetap di tepi kanan wadah.
 */
export default function TableScroll({ children }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const bar = useRef<HTMLDivElement>(null)
  const [size, setSize] = useState({ content: 0, view: 0 })
  const wide = size.content > size.view + 1 && finePointer()

  // Ukur lebar tabel dan wadahnya; berubah bila jendela, isi tabel, atau kolomnya berubah.
  useLayoutEffect(() => {
    const element = box.current
    const table = element?.querySelector('table')
    if (!element || !table) return
    const measure = () => setSize((current) => {
      const next = { content: table.offsetWidth, view: element.clientWidth }
      return next.content === current.content && next.view === current.view ? current : next
    })
    measure()
    if (typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(measure)
    observer.observe(element)
    observer.observe(table)
    return () => observer.disconnect()
  }, [])

  // Posisi geser ke samping, sebagai variabel CSS (tanpa render ulang React).
  useLayoutEffect(() => {
    const element = box.current
    const scroller = bar.current
    if (!element) return
    const place = () => {
      const left = wide && scroller ? Math.min(scroller.scrollLeft, size.content - size.view) : 0
      element.style.setProperty('--geser', `${-left}px`)
      element.style.setProperty('--geser-aksi', `${wide ? left + size.view - size.content : 0}px`)
    }
    place()
    if (!wide || !scroller) return
    // Geser mendatar di atas tabel (touchpad, Shift+roda mouse) diteruskan ke bilah gulir.
    const wheel = (event: WheelEvent) => {
      const sideways = event.shiftKey ? event.deltaY || event.deltaX : Math.abs(event.deltaX) > Math.abs(event.deltaY) ? event.deltaX : 0
      if (!sideways) return
      event.preventDefault()
      scroller.scrollLeft += sideways
    }
    scroller.addEventListener('scroll', place, { passive: true })
    element.addEventListener('wheel', wheel, { passive: false })
    return () => {
      scroller.removeEventListener('scroll', place)
      element.removeEventListener('wheel', wheel)
    }
  }, [wide, size])

  return (
    <div ref={box} className={wide ? 'gulung lebar' : 'gulung'}>
      {children}
      {wide && (
        // Wadah gulir bawaan: bisa difokus dan digeser dengan tombol panah.
        <div ref={bar} className="gulung-geser" tabIndex={0} role="region" aria-label="Gulir tabel ke samping">
          <div style={{ width: size.content }} />
        </div>
      )}
    </div>
  )
}
