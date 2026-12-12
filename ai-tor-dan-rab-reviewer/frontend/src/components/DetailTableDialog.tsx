import { useEffect, useId, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import type { DetailTable } from '../api/results'
import Icon from './Icon'

/** Kolom hasil per baris (sudah memakai istilah aplikasi dari backend): diberi warna seperti tanda status. */
const RESULT_COLUMN = 'Hasil'
/** Keterangan baris yang Sesuai hanya mengulang hasilnya ("uraian sama persis dengan BAS"): dikosongkan. */
const NOTE_COLUMN = 'Keterangan'
const OK_RESULT = 'Sesuai'
/** Padanan SBM ditulis Tim A sebagai jalur lengkap tabel SBM ("Standar Biaya Masukan ... > HONORARIUM ... > Honorarium Narasumber"). */
const MATCH_COLUMN = 'Padanan SBM'
const PATH_SEPARATOR = ' > '
/** Bagian terakhir jalur padanan SBM, mis. "Honorarium Narasumber"; jalur lengkapnya jadi tooltip. */
const lastStep = (path: string) => path.split(PATH_SEPARATOR).at(-1)?.trim() || path
/** Padanan dengan beberapa kandidat ("A > X / B > Y"): tingkat terakhir tiap kandidat, yang sama ditulis sekali. */
const lastSteps = (match: string) => [...new Set(match.split(' / ').map(lastStep))].join(' / ')

/** Jalur SBM di dalam teks ("Standar Biaya Masukan ... > A > B"), sampai tanda baca yang menutupnya. */
const SBM_PATH = /Standar Biaya Masukan[^;().>]*((?: > [^;().>]*[^;().>\s])+)/g
/** Catatan teknis pencocokan Tim A yang tidak perlu dibaca ROCAN/Satker. */
const TECHNICAL = /\s*(?:Cara pencocokan|Wilayah uraian|Kata tidak dikenali):[^.]*\.?/g
/**
 * Daftar kandidat SBM Tim A ("Kandidat SBM: 30 (TARIF HOTEL; nilai 5.109.000); …") diambil sebelum disaring wilayah dan
 * jabatan, mis. tarif Aceh untuk RAB Jawa Barat. Besaran yang berlaku sudah ada di kolom Besaran SBM, jadi dibuang.
 */
const CANDIDATES = /\s*Kandidat SBM:[\s\S]*$/

/** Keterangan ringkas: jalur SBM ditulis bagian terakhirnya, kandidat dan catatan teknis dibuang. */
function shortNote(note: string): string {
  const text = note.replace(CANDIDATES, '').replace(TECHNICAL, '').replace(SBM_PATH, (_, tail: string) => lastStep(tail))
  return text.replace(/\s+([;.,)])/g, '$1').replace(/\s+/g, ' ').trim()
}

/** Label baris dari Tim A yang diganti dengan istilah yang mudah dibaca (tabel perhitungan IV.D). */
const LABELS: Record<string, string> = { 'Σ a–f (biaya pendukung)': 'Total Biaya Pendukung' }

const RESULT_CLASS: Record<string, string> = {
  Sesuai: 'hasil-sesuai',
  'Tidak sesuai': 'hasil-tidak',
  'Periksa manual': 'hasil-manual',
}

/**
 * Pop-up "Rincian" di tengah layar: tabel pemeriksaan aturan Tim A untuk butir IV.B-D (BAS, SBM, biaya pendukung).
 * Dialog modal bawaan browser: Esc atau klik di luar menutup, fokus kembali ke tombol pembuka.
 */
function DetailDialog({ detail, onClose }: { detail: DetailTable; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null)
  const titleId = useId()

  useEffect(() => {
    const dialog = ref.current
    // StrictMode menjalankan efek dua kali; showModal pada dialog terbuka melempar error.
    if (dialog && !dialog.open) dialog.showModal()
  }, [])

  // Di body, bukan di sel tabel tempat tombolnya: aturan CSS tabel checklist (judul kolom menempel, garis) tidak terbawa.
  return createPortal(
    <dialog
      ref={ref} className="panel panel-rincian" aria-labelledby={titleId} onClose={onClose}
      // Klik di latar (di luar kotak dialog) menutup; klik di dalam dialog mengenai elemen anaknya.
      onClick={(event) => { if (event.target === event.currentTarget) ref.current?.close() }}
    >
      <div className="kepala">
        <h2 id={titleId}>{detail.title}</h2>
        <button type="button" className="tombol-aksi rincian-tutup" aria-label="Tutup rincian" title="Tutup" onClick={() => ref.current?.close()}>
          <Icon name="tutup" size={22} />
        </button>
        {detail.reference && <p className="rincian-acuan">Dokumen Acuan: {detail.reference}</p>}
      </div>
      {detail.tables.map((table, index) => {
        const resultIndex = table.headers.indexOf(RESULT_COLUMN)
        const noteIndex = table.headers.indexOf(NOTE_COLUMN)
        const matchIndex = table.headers.indexOf(MATCH_COLUMN)
        return (
          <section key={index} className="rincian-bagian" aria-label={table.title ?? detail.title}>
            {table.title && <h3>{table.title}</h3>}
            <div className="rincian-gulung" tabIndex={0} aria-label={`Tabel ${table.title ?? detail.title}`}>
              <table className="table rincian-tabel">
                <thead>
                  <tr>{table.headers.map((header) => <th key={header} scope="col" className={header === NOTE_COLUMN ? 'kol-keterangan' : undefined}>{header}</th>)}</tr>
                </thead>
                <tbody>
                  {table.rows.map((row, rowIndex) => (
                    <tr key={rowIndex}>
                      {table.headers.map((header, cellIndex) => (
                        <td key={header} className={cellIndex === resultIndex ? RESULT_CLASS[row[cellIndex]] : cellIndex === noteIndex ? 'kol-keterangan' : undefined}>
                          {cellIndex === noteIndex && resultIndex >= 0 && row[resultIndex] === OK_RESULT
                            ? <span className="redup">–</span>
                            : cellIndex === matchIndex && row[cellIndex]?.includes(PATH_SEPARATOR)
                              ? <span title={row[cellIndex]}>{lastSteps(row[cellIndex])}</span>
                              : cellIndex === noteIndex
                                ? shortNote(row[cellIndex] ?? '')
                                : LABELS[row[cellIndex]] ?? row[cellIndex] ?? ''}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {table.total_rows != null && table.total_rows > table.rows.length && (
              <p className="redup">Ditampilkan {table.rows.length} dari {table.total_rows} baris.</p>
            )}
          </section>
        )
      })}
    </dialog>,
    document.body,
  )
}

/** Tombol "Rincian" yang membuka tabel rincian; kosong bila butir tidak punya tabel. */
export default function DetailTableButton({ detail }: { detail?: DetailTable | null }) {
  const [open, setOpen] = useState(false)
  if (!detail?.tables?.length) return null
  return (
    <>
      <button type="button" className="tombol-rincian" aria-haspopup="dialog" onClick={() => setOpen(true)}>Rincian</button>
      {open && <DetailDialog detail={detail} onClose={() => setOpen(false)} />}
    </>
  )
}
