import { Fragment } from 'react'
import { AI_METHODS } from '../../api/checklists'
import { resultStatus, runHeading, sectionRuns, type Evidence, type ResultItem } from '../../api/results'
import ResultItemBody from '../../components/ResultItemBody'
import StatusMark from '../../components/StatusMark'
import TableScroll from '../../components/TableScroll'
import '../VerificationPage.css'

/** Bukti hasil AI (sering panjang dan banyak) dilipat; bukti pemeriksaan aturan cukup satu nilai pendek, jadi langsung terlihat. */
const byAi = (item: ResultItem) => (AI_METHODS as (string | null | undefined)[]).includes(item.method)

/**
 * Hasil reviu untuk Satker dalam bentuk tabel, seperti tabel verifikasi ROCAN tetapi hanya baca: kelompok checklist
 * menjadi baris judul sekali per kelompok. ``verified``: sesudah finalisasi status adalah penilaian akhir ROCAN dan
 * catatan verifikator terisi; sebelumnya status hasil AI dan kolom catatan verifikator kosong.
 */
export default function ResultTable({ items, verified, onEvidence }: {
  items: ResultItem[]; verified: boolean; onEvidence?: (entry: Evidence, itemId: string) => void
}) {
  const columns = 5
  return (
    <TableScroll>
      <table className="table tabel-verifikasi tabel-hasil">
        <thead>
          <tr>
            <th>Kode</th><th className="tabel-pertanyaan">Checklist</th><th className="kol-status-ai">Status</th>
            <th className="tabel-catatan-ai">Catatan AI</th><th className="tabel-catatan-rocan">Catatan Verifikator</th>
          </tr>
        </thead>
        <tbody>
          {sectionRuns(items).map((run, runIndex) => (
            <Fragment key={`${runIndex}-${run.section}`}>
              {runHeading(run, (item) => item.criterion) && (
                <tr className="baris-bagian"><th colSpan={columns} scope="colgroup">{run.section}</th></tr>
              )}
              {run.items.map((item) => (
                <tr key={item.item_id}>
                  <td className="kode">{item.display_code}</td>
                  <td className="tabel-pertanyaan">{item.criterion || <span className="redup">–</span>}</td>
                  <td className="kol-status kol-status-ai"><StatusMark {...resultStatus(item.status)} /></td>
                  <td className="tabel-catatan tabel-catatan-ai"><ResultItemBody item={item} foldEvidence={byAi(item)} onEvidence={onEvidence && ((entry) => onEvidence(entry, item.item_id))} /></td>
                  <td className="tabel-catatan tabel-catatan-rocan">{(verified && item.rocan_note) || <span className="redup">–</span>}</td>
                </tr>
              ))}
            </Fragment>
          ))}
        </tbody>
      </table>
    </TableScroll>
  )
}
