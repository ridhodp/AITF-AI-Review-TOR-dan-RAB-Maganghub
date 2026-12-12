import { useEffect, useRef, useState } from 'react'
import type { PDFDocumentProxy } from 'pdfjs-dist'
import { findQuote } from '../pdfHighlight'
import { loadPdfJs, type TextItem } from '../pdfText'

type Props = {
  /** Object URL PDF (sudah diunduh dengan token). */
  url: string
  /** Nama untuk judul dan berkas unduhan. */
  name: string
  /** Halaman bukti dari backend (hasil ekstraksi); penampil tidak mencari halaman lain. */
  page?: number
  /** Kutipan bukti yang disorot di halaman itu, bila isinya ditemukan sama di sana. */
  quote?: string | null
  /** Kotak [x0, y0, x1, y1] dalam satuan PDF (asal kiri bawah), bila backend mengirimnya; didahulukan dari kutipan. */
  bbox?: number[] | null
  /** Naik setiap kali bukti diklik: kembali ke ``page`` walau halamannya sama, dan sorotan muncul lagi. */
  jump?: number
  /** Label bukti (mis. "Unit Eselon I/II"): kutipan disorot pada kemunculan pertama sesudah label itu. */
  anchor?: string | null
}


type Rect = { left: number; top: number; width: number; height: number }

const ZOOMS = [0.75, 1, 1.25, 1.5, 2]

/**
 * Penampil PDF bawaan (seperti AIREN): pindah halaman, perbesar, unduh, dan sorotan bukti.
 * Bila pdf.js gagal (mis. browser lama), kembali ke penampil PDF browser.
 */
export default function PdfViewer({ url, name, page, quote, bbox, jump, anchor }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const paneRef = useRef<HTMLDivElement>(null)
  const sheetRef = useRef<HTMLDivElement>(null)
  // Klik bukti yang sudah digulir ke sorotannya: perbesar atau gulir manual sesudahnya tidak ditarik kembali.
  const scrolledFor = useRef<string | null>(null)
  // Lebar area baca; 100% berarti selebar area ini (halaman pas lebar), dan ikut berubah saat panel diubah ukurannya.
  const [paneWidth, setPaneWidth] = useState(0)
  const [doc, setDoc] = useState<PDFDocumentProxy | null>(null)
  const [failed, setFailed] = useState(false)
  const [current, setCurrent] = useState(page ?? 1)
  const [zoom, setZoom] = useState(1)
  // Sorotan beserta kunci halaman/zoom/kutipannya.
  const [marks, setMarks] = useState<{ key: string; rects: Rect[] }>({ key: '', rects: [] })
  const [shown, setShown] = useState({ page, jump })
  // Teks setiap halaman dibaca sekali per dokumen.
  const texts = useRef(new Map<number, Promise<TextItem[]>>())

  // Bukti dipilih (juga bukti yang sama, diklik lagi): pindah ke halamannya (penyesuaian state saat prop berubah, tanpa efek).
  if (page !== shown.page || jump !== shown.jump) {
    setShown({ page, jump })
    if (page) setCurrent(page)
  }

  const textOf = (pdf: PDFDocumentProxy, number: number) => {
    let text = texts.current.get(number)
    if (!text) {
      text = pdf.getPage(number).then((pdfPage) => pdfPage.getTextContent())
        .then((content) => content.items.filter((item): item is typeof item & TextItem => 'str' in item))
      texts.current.set(number, text)
    }
    return text
  }

  useEffect(() => {
    let cancelled = false
    let loaded: PDFDocumentProxy | null = null
    texts.current = new Map()
    loadPdfJs()
      .then((pdfjs) => pdfjs.getDocument(url).promise)
      .then((pdf) => {
        loaded = pdf
        if (cancelled) pdf.destroy()
        else setDoc(pdf)
      })
      .catch(() => { if (!cancelled) setFailed(true) })
    return () => {
      cancelled = true
      loaded?.destroy()
    }
  }, [url])

  useEffect(() => {
    const pane = paneRef.current
    if (!pane) return
    const observer = new ResizeObserver(([entry]) => setPaneWidth(Math.floor(entry.contentRect.width)))
    observer.observe(pane)
    return () => observer.disconnect()
  }, [failed])

  const pages = doc?.numPages ?? 0
  const pageNumber = Math.min(Math.max(1, current), pages || 1)
  // Sorotan hanya di halaman bukti dari backend; di halaman lain tidak ada yang disorot.
  const highlightHere = page !== undefined && page === pageNumber
  const markKey = `${pageNumber}:${zoom}:${paneWidth}:${highlightHere ? quote ?? '' : ''}:${highlightHere ? bbox?.join(',') ?? '' : ''}:${highlightHere ? anchor ?? '' : ''}`

  useEffect(() => {
    if (!doc || !canvasRef.current || !paneWidth) return
    let cancelled = false
    let task: { cancel: () => void } | null = null
    const canvas = canvasRef.current
    ;(async () => {
      const pdfjs = await loadPdfJs()
      const pdfPage = await doc.getPage(pageNumber)
      if (cancelled) return
      const fit = paneWidth / pdfPage.getViewport({ scale: 1 }).width
      const viewport = pdfPage.getViewport({ scale: fit * zoom })
      const ratio = window.devicePixelRatio || 1
      canvas.width = Math.floor(viewport.width * ratio)
      canvas.height = Math.floor(viewport.height * ratio)
      canvas.style.width = `${viewport.width}px`
      canvas.style.height = `${viewport.height}px`
      const context = canvas.getContext('2d')
      if (!context) return
      const render = pdfPage.render({ canvasContext: context, viewport, transform: ratio === 1 ? undefined : [ratio, 0, 0, ratio, 0, 0] })
      task = render
      await render.promise

      let rects: Rect[] = []
      if (highlightHere && bbox?.length === 4) {
        const [x0, y0, x1, y1] = viewport.convertToViewportRectangle(bbox)
        rects = [{ left: Math.min(x0, x1), top: Math.min(y0, y1), width: Math.abs(x1 - x0), height: Math.abs(y1 - y0) }]
      } else if (highlightHere && (quote || anchor)) {
        const items = await textOf(doc, pageNumber)
        // Kutipan tidak ditemukan sama di halaman ini: tidak ada sorotan (halamannya tetap dibuka).
        const match = findQuote(items, quote, anchor)
        rects = (match?.items ?? []).map((index) => {
          const item = items[index]
          const [, , c, d, x, y] = pdfjs.Util.transform(viewport.transform, item.transform)
          const height = Math.hypot(c, d)
          return { left: x, top: y - height, width: item.width * viewport.scale, height }
        })
      }
      if (!cancelled) setMarks({ key: markKey, rects })
    })().catch(() => { /* render dibatalkan karena halaman/zoom berganti */ })
    return () => {
      cancelled = true
      task?.cancel()
    }
  }, [doc, pageNumber, zoom, paneWidth, quote, bbox, anchor, highlightHere, markKey])

  // Sorotan baru dari klik bukti: area baca digulir sampai sorotan berada di sepertiga atasnya.
  useEffect(() => {
    const pane = paneRef.current
    const sheet = sheetRef.current
    if (!pane || !sheet || !highlightHere || marks.key !== markKey || !marks.rects.length) return
    const token = `${jump ?? 0}:${page}:${quote ?? ''}`
    if (scrolledFor.current === token) return
    scrolledFor.current = token
    const offset = sheet.getBoundingClientRect()
    const box = pane.getBoundingClientRect()
    const top = offset.top - box.top + pane.scrollTop + Math.min(...marks.rects.map((rect) => rect.top))
    const left = offset.left - box.left + pane.scrollLeft + Math.min(...marks.rects.map((rect) => rect.left))
    const calm = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    pane.scrollTo?.({ top: Math.max(0, top - pane.clientHeight / 3), left: Math.max(0, left - pane.clientWidth / 4), behavior: calm ? 'auto' : 'smooth' })
  }, [marks, markKey, highlightHere, jump, page, quote])

  if (failed) {
    return <iframe key={`${url}-${page ?? 0}`} title={`Dokumen ${name}`} src={page ? `${url}#page=${page}` : url} />
  }

  const go = (next: number) => setCurrent(Math.min(Math.max(1, next), pages || 1))
  const zoomAt = ZOOMS.indexOf(zoom)
  return (
    <div className="pdf" role="region" aria-label={`Dokumen ${name}`}>
      <div className="pdf-alat">
        <button type="button" className="button" aria-label="Perkecil" disabled={zoomAt <= 0} onClick={() => setZoom(ZOOMS[zoomAt - 1])}>−</button>
        <span className="redup">{Math.round(zoom * 100)}%</span>
        <button type="button" className="button" aria-label="Perbesar" disabled={zoomAt >= ZOOMS.length - 1} onClick={() => setZoom(ZOOMS[zoomAt + 1])}>+</button>
        <span className="pdf-halaman">
          <button type="button" className="button" aria-label="Halaman sebelumnya" disabled={pageNumber <= 1} onClick={() => go(pageNumber - 1)}>‹</button>
          <label>
            <span className="sr-only">Halaman</span>
            <input
              type="number" min={1} max={pages || undefined} value={pageNumber}
              onChange={(event) => { if (Number(event.target.value) >= 1) go(Number(event.target.value)) }}
            />
          </label>
          <span className="redup">/ {pages || '…'}</span>
          <button type="button" className="button" aria-label="Halaman berikutnya" disabled={!pages || pageNumber >= pages} onClick={() => go(pageNumber + 1)}>›</button>
        </span>
        <a className="button" href={url} download={/\.pdf$/i.test(name) ? name : `${name}.pdf`}>Unduh</a>
      </div>
      <div className="pdf-kanvas" ref={paneRef}>
        {!doc && <p className="redup">Membuka PDF…</p>}
        <div className="pdf-lembar" ref={sheetRef}>
          <canvas ref={canvasRef} />
          {marks.key === markKey && marks.rects.map((rect, index) => (
            // Kunci ikut ``jump``: sorotan dibuat ulang, jadi muncul lagi lalu memudar setiap kali bukti diklik.
            <span key={`${jump ?? 0}-${index}`} className="pdf-sorot" style={{ left: rect.left, top: rect.top, width: rect.width, height: rect.height }} />
          ))}
        </div>
      </div>
    </div>
  )
}
