import { Fragment } from 'react'
import { AI_METHODS } from '../../api/checklists'
import { ERROR_STATUS, resultStatus, runHeading, sectionRuns, type Evidence, type ResultItem } from '../../api/results'
import DetailTableButton from '../../components/DetailTableDialog'
import ResultItemBody from '../../components/ResultItemBody'
import StatusMark from '../../components/StatusMark'
import { assessmentSource, differsFromAi, itemAnchor, type Draft, type Drafts } from './assessment'
import { AssessmentChoice, AssessmentTag, NoteField } from './AssessmentFields'
import TableScroll from '../../components/TableScroll'

type Props = {
  items: ResultItem[]
  aiById: Map<string, ResultItem>
  criteria: Map<string | null | undefined, string | null | undefined>
  drafts: Drafts
  editable: boolean
  onEdit: (item: ResultItem, patch: Draft) => void
  /** Bukti yang diklik beserta item-nya, agar halaman bisa kembali ke item itu di tampilan daftar. */
  onEvidence: (entry: Evidence, itemId: string) => void
}

const COLUMNS = 6

/** Bukti hasil AI (sering panjang dan banyak) dilipat; bukti pemeriksaan aturan cukup satu nilai pendek, jadi langsung terlihat. */
const byAi = (item: ResultItem) => (AI_METHODS as (string | null | undefined)[]).includes(item.method)

/**
 * Tampilan tabel (pola AIREN): hasil AI dan penilaian ROCAN bersebelahan per item, selebar halaman.
 * Kelompok checklist menjadi baris judul sekali per kelompok; sel "Checklist" hanya berisi pertanyaannya.
 */
export default function ItemTable({ items, aiById, criteria, drafts, editable, onEdit, onEvidence }: Props) {
  return (
    <TableScroll>
      <table className="table tabel-verifikasi">
        <thead>
          <tr>
            <th>Kode</th><th className="tabel-pertanyaan">Checklist</th><th className="kol-status-ai">Status AI</th><th className="tabel-catatan-ai">Catatan AI</th>
            <th className="kol-nilai">Penilaian Verifikator</th><th className="tabel-catatan-rocan">Catatan Verifikator</th>
          </tr>
        </thead>
        <tbody>
          {sectionRuns(items).map((run, runIndex) => (
            <Fragment key={`${runIndex}-${run.section}`}>
              {runHeading(run, (item) => criteria.get(item.item_id)) && (
                <tr className="baris-bagian"><th colSpan={COLUMNS} scope="colgroup">{run.section}</th></tr>
              )}
              {run.items.map((item) => {
                const ai = aiById.get(item.item_id)
                const draft = drafts[item.item_id]
                const props = { idPrefix: `tabel-${item.item_id}`, item, ai, draft, onEdit: (patch: Draft) => onEdit(item, patch) }
                const criterion = criteria.get(item.item_id)
                return (
                  <tr key={item.item_id} id={itemAnchor(item.item_id)} tabIndex={-1} className={differsFromAi(item, ai, draft) ? 'butir-beda-ai' : undefined}>
                    <td className="kode">{item.display_code}</td>
                    <td className="tabel-pertanyaan">{criterion || <span className="redup">–</span>}</td>
                    <td className="kol-status kol-status-ai"><StatusMark {...resultStatus((ai ?? item).status)} /></td>
                    <td className="tabel-catatan tabel-catatan-ai">
                      {(ai ?? item).status === ERROR_STATUS
                        ? ((ai ?? item).detail_table?.tables?.length
                            // Pemeriksaan aturan yang tidak bisa diputuskan: ringkasannya (mis. "5 dari 83 item LOLOS; 78 MANUAL")
                            // dan rinciannya per baris.
                            ? <>{(ai ?? item).error_reason && <p>{(ai ?? item).error_reason}</p>}<div className="rincian-aksi"><DetailTableButton detail={(ai ?? item).detail_table} /></div></>
                            : <span className="redup">–</span>)
                        : <ResultItemBody item={ai ?? item} onEvidence={(entry) => onEvidence(entry, item.item_id)} foldEvidence={byAi(item)} />}
                    </td>
                    <td className="kol-status kol-nilai">
                      {editable ? (
                        <>
                          <AssessmentChoice {...props} />
                          <AssessmentTag source={assessmentSource(item, ai, draft)} />
                        </>
                      ) : <StatusMark {...resultStatus(item.status)} />}
                    </td>
                    <td className="tabel-catatan tabel-catatan-rocan">
                      {editable ? <NoteField {...props} compact /> : (item.rocan_note || <span className="redup">–</span>)}
                    </td>
                  </tr>
                )
              })}
            </Fragment>
          ))}
        </tbody>
      </table>
    </TableScroll>
  )
}
