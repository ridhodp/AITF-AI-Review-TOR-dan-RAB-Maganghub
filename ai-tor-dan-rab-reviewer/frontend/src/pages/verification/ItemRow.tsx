import { ERROR_STATUS, resultStatus, type Evidence, type ResultItem } from '../../api/results'
import DetailTableButton from '../../components/DetailTableDialog'
import ResultItemBody from '../../components/ResultItemBody'
import StatusMark from '../../components/StatusMark'
import { assessmentSource, differsFromAi, itemAnchor, noteOf, type Draft } from './assessment'
import { AssessmentChoice, AssessmentTag, NoteField } from './AssessmentFields'

type Props = {
  item: ResultItem
  ai?: ResultItem
  criterion?: string
  draft?: Draft
  editable: boolean
  onEdit: (patch: Draft) => void
  onEvidence: (entry: Evidence) => void
  /** Hasil Satker sebelum finalisasi: penilaian verifikator belum ada. */
  awaiting?: boolean
}

/** Satu item di tampilan daftar: pertanyaannya, hasil AI (baca saja), lalu penilaian dan catatan ROCAN. Nama kelompok ada di judul di atasnya. */
export default function ItemRow({ item, ai, criterion, draft, editable, onEdit, onEvidence, awaiting = false }: Props) {
  const source = ai ?? item
  const note = noteOf(item, draft)
  return (
    <li id={itemAnchor(item.item_id)} tabIndex={-1} className={differsFromAi(item, ai, draft) ? 'butir butir-beda-ai' : 'butir'}>
      <div className="item-kepala">
        <span className="kode">{item.display_code}</span>
        {criterion && <span className="item-pertanyaan">{criterion}</span>}
        {editable && <AssessmentTag source={assessmentSource(item, ai, draft)} />}
      </div>

      <div className="panel-ai" role="group" aria-label={`Hasil AI ${item.display_code ?? ''}`}>
        <div className="panel-judul">
          <span>Hasil AI</span>
          <StatusMark {...resultStatus(source.status)} />
        </div>
        {/* Alasan gagal sama untuk banyak item; ditampilkan sekali di atas daftar (AiFailures). */}
        {/* Tabel rincian tetap bisa dibuka: barisnya menunjukkan yang perlu diperiksa manual. */}
        {source.status === ERROR_STATUS
          ? (source.detail_table?.tables?.length
              // Pemeriksaan aturan yang tidak bisa diputuskan: ringkasannya dan rinciannya per baris.
              ? <>{source.error_reason && <p>{source.error_reason}</p>}<div className="rincian-aksi"><DetailTableButton detail={source.detail_table} /></div></>
              : <p className="redup">–</p>)
          : <ResultItemBody item={source} onEvidence={onEvidence} />}
      </div>

      <div className="panel-rocan">
        <div className="panel-judul">
          <span>Penilaian verifikator</span>
          {!editable && !awaiting && <StatusMark {...resultStatus(item.status)} />}
        </div>
        {awaiting ? <p className="redup">Menunggu verifikasi.</p> : editable ? (
          <>
            <AssessmentChoice idPrefix={item.item_id} item={item} ai={ai} draft={draft} onEdit={onEdit} />
            <NoteField idPrefix={item.item_id} item={item} ai={ai} draft={draft} onEdit={onEdit} />
          </>
        ) : (
          note ? <p>{note}</p> : <p className="redup">Tanpa catatan.</p>
        )}
      </div>
    </li>
  )
}
