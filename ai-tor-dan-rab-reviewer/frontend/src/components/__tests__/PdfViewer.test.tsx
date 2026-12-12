import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeAll, describe, expect, it, vi } from 'vitest'
import PdfViewer from '../PdfViewer'

// pdf.js tidak berjalan di jsdom: dokumen tiruan sembilan halaman yang hanya punya teks (tidak digambar di sini).
// Teks tiap halaman: "Rincian Output : Layanan Perkantoran" ada di halaman 2.
const TEXT: Record<number, string[]> = { 1: ['KERANGKA ACUAN KERJA', 'Kegiatan : BMN'], 2: ['Rincian Output', ':', 'Layanan Perkantoran'] }
const viewport = { width: 600, height: 800, scale: 1, transform: [1, 0, 0, 1, 0, 0], convertToViewportRectangle: (box: number[]) => box }
vi.mock('pdfjs-dist', () => ({
  GlobalWorkerOptions: {},
  Util: { transform: (_a: number[], b: number[]) => b },
  getDocument: () => ({ promise: Promise.resolve({
    numPages: 9, destroy: () => {},
    getPage: async (number: number) => ({
      getViewport: () => viewport,
      render: () => ({ promise: Promise.resolve(), cancel: () => {} }),
      getTextContent: async () => ({ items: (TEXT[number] ?? []).map((str, index) => ({ str, width: 50, transform: [1, 0, 0, 10, 0, 20 * (index + 1)] })) }),
    }),
  }) }),
}))
vi.mock('pdfjs-dist/build/pdf.worker.min.mjs?url', () => ({ default: 'worker.js' }))

beforeAll(() => {
  // Area baca selebar 600 px, dan kanvas yang bisa "digambar", agar sorotan dihitung seperti di browser.
  globalThis.ResizeObserver = class {
    callback: ResizeObserverCallback
    constructor(callback: ResizeObserverCallback) { this.callback = callback }
    observe() { this.callback([{ contentRect: { width: 600 } } as ResizeObserverEntry], this as unknown as ResizeObserver) }
    disconnect() {}
  } as unknown as typeof ResizeObserver
  HTMLCanvasElement.prototype.getContext = (() => ({})) as unknown as typeof HTMLCanvasElement.prototype.getContext
})

const marks = () => document.querySelectorAll('.pdf-sorot')

const pageInput = () => screen.getByRole('spinbutton', { name: 'Halaman' })

describe('PdfViewer jumping to evidence', () => {
  it('goes back to the page of the evidence when the same evidence is clicked again', async () => {
    const user = userEvent.setup()
    const { rerender } = render(<PdfViewer url="blob:tor" name="TOR" page={3} quote="Layanan BMN" jump={1} />)
    expect(await screen.findByText('/ 9')).toBeInTheDocument()
    expect(pageInput()).toHaveValue(3)

    await user.click(screen.getByRole('button', { name: 'Halaman berikutnya' }))
    expect(pageInput()).toHaveValue(4)

    rerender(<PdfViewer url="blob:tor" name="TOR" page={3} quote="Layanan BMN" jump={1} />)
    expect(pageInput()).toHaveValue(4)  // tidak ada klik baru: halaman yang sedang dibaca tidak diganggu

    rerender(<PdfViewer url="blob:tor" name="TOR" page={3} quote="Layanan BMN" jump={2} />)
    expect(pageInput()).toHaveValue(3)  // bukti yang sama diklik lagi
  })

  it('still follows a new page without a jump count', async () => {
    const { rerender } = render(<PdfViewer url="blob:tor" name="TOR" page={2} />)
    expect(await screen.findByText('/ 9')).toBeInTheDocument()

    rerender(<PdfViewer url="blob:tor" name="TOR" page={7} />)
    expect(pageInput()).toHaveValue(7)
  })

  it('stays on the page from the backend and marks nothing when the quote is only on another page', async () => {
    render(<PdfViewer url="blob:tor" name="TOR" page={1} quote="Layanan Perkantoran" jump={1} />)

    expect(await screen.findByText('/ 9')).toBeInTheDocument()
    await new Promise((resolve) => setTimeout(resolve, 20))
    expect(pageInput()).toHaveValue(1)  // kutipan ada di halaman 2, tetapi halaman dari backend yang dibuka
    expect(marks()).toHaveLength(0)
    expect(document.querySelector('.pdf-catatan')).toBeNull()  // tanpa catatan
  })

  it('keeps a box from the backend on its page instead of searching the text', async () => {
    render(<PdfViewer url="blob:tor" name="TOR" page={1} quote="Layanan Perkantoran" bbox={[0, 0, 10, 10]} jump={1} />)

    expect(await screen.findByText('/ 9')).toBeInTheDocument()
    await waitFor(() => expect(marks()).toHaveLength(1))
    expect(pageInput()).toHaveValue(1)
  })

  it('marks the quote after its label on the page', async () => {
    TEXT[3] = ['Kementerian Negara/Lembaga', ':', '[MASKED DATA]', 'Unit Eselon I/II', ':', '[MASKED DATA]']
    render(<PdfViewer url="blob:tor" name="TOR" page={3} quote="[MASKED DATA]" anchor="Unit Eselon I/II" jump={1} />)

    await waitFor(() => expect(marks()).toHaveLength(1))
    expect(marks()[0]).toHaveStyle({ top: '110px' })  // potongan ke-6 (indeks 5): 20 * 6 - 10, bukan potongan ke-3
  })

  it('does not look for the page of a quote without a page from the backend', async () => {
    render(<PdfViewer url="blob:tor" name="TOR" quote="Kegiatan : BMN" jump={1} />)

    expect(await screen.findByText('/ 9')).toBeInTheDocument()
    await new Promise((resolve) => setTimeout(resolve, 20))
    expect(pageInput()).toHaveValue(1)
    expect(marks()).toHaveLength(0)  // kutipan ada di halaman 1, tetapi tanpa halaman dari backend tidak disorot
  })

  it('marks nothing and says nothing when only part of the quote matches the page', async () => {
    TEXT[6] = ['Metode pelaksanaan dari kegiatan ini adalah swakelola.']
    render(<PdfViewer url="blob:tor" name="TOR" page={6} quote="Metode pelaksanaan dari kegiatan ini adalah swakelola oleh tim internal" jump={1} />)

    expect(await screen.findByText('/ 9')).toBeInTheDocument()
    await new Promise((resolve) => setTimeout(resolve, 20))
    expect(pageInput()).toHaveValue(6)
    expect(marks()).toHaveLength(0)
    expect(screen.queryByText(/Kutipan|sebagian/)).not.toBeInTheDocument()
    delete TEXT[6]
  })

  it('marks the quote found on the page from the backend', async () => {
    render(<PdfViewer url="blob:tor" name="TOR" page={2} quote="Rincian Output : Layanan Perkantoran" jump={1} />)

    await waitFor(() => expect(marks().length).toBeGreaterThan(0))
    expect(pageInput()).toHaveValue(2)
  })

  it('scrolls the reading area to the mark once per click on the evidence', async () => {
    const scrollTo = vi.fn()
    HTMLElement.prototype.scrollTo = scrollTo as typeof HTMLElement.prototype.scrollTo
    const { rerender } = render(<PdfViewer url="blob:tor" name="TOR" page={2} quote="Layanan Perkantoran" jump={1} />)

    await waitFor(() => expect(marks()).toHaveLength(1))
    await waitFor(() => expect(scrollTo).toHaveBeenCalledTimes(1))
    expect(scrollTo.mock.calls[0][0]).toMatchObject({ top: expect.any(Number), left: expect.any(Number) })

    await userEvent.click(screen.getByRole('button', { name: 'Perbesar' }))  // perbesar: tidak ditarik kembali
    await waitFor(() => expect(marks()).toHaveLength(1))
    expect(scrollTo).toHaveBeenCalledTimes(1)

    rerender(<PdfViewer url="blob:tor" name="TOR" page={2} quote="Layanan Perkantoran" jump={2} />)  // bukti diklik lagi
    await waitFor(() => expect(scrollTo).toHaveBeenCalledTimes(2))
  })

  it('stays on the given page when the quote is there or nowhere', async () => {
    const { rerender } = render(<PdfViewer url="blob:tor" name="TOR" page={1} quote="Kegiatan : BMN" jump={1} />)
    expect(await screen.findByText('/ 9')).toBeInTheDocument()
    await new Promise((resolve) => setTimeout(resolve, 20))
    expect(pageInput()).toHaveValue(1)

    rerender(<PdfViewer url="blob:tor" name="TOR" page={4} quote="tidak ada di dokumen ini" jump={2} />)
    await new Promise((resolve) => setTimeout(resolve, 20))
    expect(pageInput()).toHaveValue(4)
  })
})
