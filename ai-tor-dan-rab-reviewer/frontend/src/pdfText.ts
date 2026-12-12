// pdf.js untuk penampil PDF.

/** Potongan teks satu halaman dari pdf.js `getTextContent().items` (hanya yang berisi teks). */
export type TextItem = { str: string; transform: number[]; width: number }

/** pdf.js dimuat saat pertama dibutuhkan, agar halaman lain tidak ikut mengunduhnya. */
export async function loadPdfJs() {
  const [pdfjs, worker] = await Promise.all([import('pdfjs-dist'), import('pdfjs-dist/build/pdf.worker.min.mjs?url')])
  pdfjs.GlobalWorkerOptions.workerSrc = worker.default
  return pdfjs
}
