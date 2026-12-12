import {
  referenceEvidence, SOURCE_LABEL, withReferencePages, type AspectResult, type Evidence, type FoundReference, type ResultItem,
} from '../api/results'
import DetailTableButton from './DetailTableDialog'
import { markdownTable, numberedItems, type QuoteTable } from '../evidenceText'

type Props = {
  item: ResultItem
  /**
   * Bila diisi, bukti TOR/RAB yang punya halaman dari backend mendapat tombol "Lihat hal. N"; bukti dan acuan dari dokumen
   * acuan juga ("Buka dokumen" bila halamannya tidak diketahui).
   */
  onEvidence?: (evidence: Evidence) => void
  /** Daftar bukti dilipat (dibuka dengan klik), mis. di tabel agar baris tidak terlalu tinggi. */
  foldEvidence?: boolean
}

type EvidenceGroup = { key: string; label: string; heading: string; path: string | null; entries: Evidence[] }

/** Bukti dikelompokkan per dokumen dan bagian (urutan kemunculan), agar labelnya ditulis sekali. */
function groupEvidence(evidence: Evidence[]): EvidenceGroup[] {
  const groups = new Map<string, EvidenceGroup>()
  for (const entry of evidence) {
    const place = `${SOURCE_LABEL[entry.source] ?? entry.source}${entry.section ? `, ${entry.section}` : ''}`
    const label = entry.aspect ? `${entry.aspect} · ${place}` : place
    // Butir banyak aspek: aspek di depan, mis. "WHAT · Bukti dari TOR, Latar Belakang".
    const heading = entry.aspect ? `${entry.aspect} · Bukti dari ${place}` : `Bukti dari ${place}`
    // Judul pendek yang sama bisa berasal dari bab berbeda ("Pasal 5"): asal lengkapnya ikut membedakan kelompok.
    const path = entry.section_path || null
    const key = `${label}\n${path ?? ''}`
    const group = groups.get(key) ?? { key, label, heading, path, entries: [] }
    group.entries.push(entry)
    groups.set(key, group)
  }
  return [...groups.values()]
}

function QuoteTableView({ table }: { table: QuoteTable }) {
  return (
    // Tabel lebar digeser ke samping di dalam wadahnya (juga dengan tombol panah setelah difokus), bukan dipadatkan.
    <div className="bukti-tabel-wadah" role="region" tabIndex={0} aria-label="Tabel kutipan">
      <table className="bukti-tabel">
        <thead><tr>{table.headers.map((header, index) => <th key={index} scope="col">{header}</th>)}</tr></thead>
        <tbody>
          {table.rows.map((row, rowIndex) => (
            <tr key={rowIndex}>{row.map((cell, index) => <td key={index}>{cell}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** Kutipan sebagai tabel (tabel markdown), daftar bernomor, atau teks dengan baris barunya. */
function Quote({ quote }: { quote: string }) {
  const table = markdownTable(quote)
  if (table) return <QuoteTableView table={table} />
  const items = numberedItems(quote)
  if (items) return <ol className="bukti-daftar">{items.map((line, index) => <li key={index}>{line}</li>)}</ol>
  return <q>{quote}</q>
}

/** Tombol membuka bukti di dokumennya: halamannya, atau dokumen acuan tanpa halaman yang diketahui. */
function OpenButton({ entry, onEvidence }: { entry: Evidence; onEvidence: NonNullable<Props['onEvidence']> }) {
  const place = entry.source === 'reference_document' ? entry.section?.split(' — ')[0] ?? SOURCE_LABEL[entry.source] : SOURCE_LABEL[entry.source]
  return (
    <button
      type="button" className="button-polos"
      aria-label={entry.page ? `${place}, hal. ${entry.page}` : `Buka ${place}`}
      onClick={() => onEvidence(entry)}
    >
      {entry.page ? `Lihat hal. ${entry.page}` : 'Buka dokumen'}
    </button>
  )
}

/** Bukti TOR/RAB dengan halaman dari backend (penampil tidak menebak halamannya), atau bukti dari dokumen acuan. */
const canOpen = (entry: Evidence) => entry.source === 'reference_document' ? !!entry.document_id : !!entry.page && (entry.source === 'tor' || entry.source === 'rab')

function EvidenceEntry({ entry, onEvidence }: { entry: Evidence; onEvidence?: Props['onEvidence'] }) {
  const jumpable = onEvidence && canOpen(entry)
  if (entry.figure) {
    // Deskripsi gambar dibuat otomatis (VLM), bukan isi dokumen: cukup tunjukkan gambarnya.
    const label = entry.page ? `Gambar di hal. ${entry.page}` : 'Gambar'
    return (
      <li>
        {jumpable
          ? <button type="button" className="button-polos" onClick={() => onEvidence(entry)}>{label}</button>
          : <span>{label}</span>}
      </li>
    )
  }
  return (
    <li>
      {entry.quote && <Quote quote={entry.quote} />}
      {entry.summary && <span className={entry.quote ? 'bukti-ringkasan' : undefined}>{entry.summary}</span>}
      {jumpable && <OpenButton entry={entry} onEvidence={onEvidence} />}
      {!jumpable && entry.page && <span className="redup">hal. {entry.page}</span>}
    </li>
  )
}

/**
 * Bukti satu hasil: "Bukti dari TOR, Latar Belakang" sekali per kelompok, lalu kutipan (atau ringkasan model) sebagai daftar.
 * Dengan ``folded`` seluruhnya ada di balik ringkasan "Bukti dari … (n)" yang bisa dibuka.
 */
export function EvidenceList({ evidence, onEvidence, folded = false }: { evidence?: Evidence[] | null; onEvidence?: Props['onEvidence']; folded?: boolean }) {
  if (!evidence?.length) return null
  const groups = groupEvidence(evidence)
  const single = groups.length === 1
  const title = single ? groups[0].heading : 'Bukti'
  const list = (
    <div className="bukti">
      {groups.map((group) => (
        <div key={group.key} className="bukti-kelompok">
          {!(folded && single) && <p className="bukti-sumber">{group.heading}</p>}
          {group.path && <p className="bukti-asal">Asal: {group.path}</p>}
          <ul>
            {group.entries.map((entry, index) => <EvidenceEntry key={index} entry={entry} onEvidence={onEvidence} />)}
          </ul>
        </div>
      ))}
    </div>
  )
  if (!folded) return list
  return (
    <details className="bukti-lipat">
      <summary>{title} ({evidence.length})</summary>
      {list}
    </details>
  )
}

/**
 * Semua acuan hasil pencarian yang dikirim ke model, dilipat, dengan teks utuhnya. Acuan yang dikutip model sebagai bukti
 * diberi tanda, agar ROCAN bisa membandingkan apa yang ditemukan pencarian dengan apa yang dipakai model.
 */
export function FoundReferences({ references, title = 'Dokumen acuan hasil pencarian', categoryLabel, onEvidence }: {
  references?: FoundReference[] | null
  /** Bila diisi, acuan yang dokumennya diketahui bisa dibuka di halamannya, isinya disorot. */
  onEvidence?: (evidence: Evidence) => void
  /** Judul bagian lipat; jumlah acuan ditambahkan di belakangnya. */
  title?: string
  /** Acuan kategorisasi: nomor tampilan kategori pemilik acuan, ditulis di depan baris. */
  categoryLabel?: (code: string) => string
}) {
  if (!references?.length) return null
  return (
    <details className="bukti-lipat acuan-ditemukan">
      <summary>{title} ({references.length})</summary>
      <ul className="bukti">
        {references.map((reference) => (
          <li key={reference.code}>
            <p className="bukti-sumber">
              {reference.category && categoryLabel ? `${categoryLabel(reference.category)} · ` : ''}{reference.code} · {reference.title}{reference.section ? ` — ${reference.section}` : ''}
              {reference.pages?.length ? <span className="redup"> · hal. {reference.pages.join(', ')}</span> : null}
              {reference.score != null && <span className="redup"> · skor {reference.score.toFixed(2)}</span>}
              {reference.cited && <> <span className="tanda tanda-ok">dikutip AI</span></>}
            </p>
            {reference.text && <q>{reference.text}</q>}
            {onEvidence && reference.document_id && <OpenButton entry={referenceEvidence(reference)} onEvidence={onEvidence} />}
          </li>
        ))}
      </ul>
    </details>
  )
}

/**
 * Butir banyak aspek (mis. 5W+1H): tanda setiap aspek dalam satu baris, lalu alasan setiap aspek. Aspek yang tidak lolos
 * di atas; aspek yang lolos sesudahnya dengan warna redup, agar reviewer tetap tahu dasar kelolosannya.
 */
function AspectSummary({ aspects }: { aspects: AspectResult[] }) {
  const ordered = [...aspects.filter((aspect) => !aspect.lolos), ...aspects.filter((aspect) => aspect.lolos)]
  const explained = ordered.filter((aspect) => aspect.alasan?.trim())
  return (
    <>
      <p className="aspek-ringkas" aria-label="Hasil per aspek">
        {aspects.map((aspect) => (
          <span key={aspect.kode} className={aspect.lolos ? 'aspek aspek-lolos' : 'aspek aspek-gagal'}>
            {aspect.kode} <span aria-label={aspect.lolos ? 'terpenuhi' : 'belum terpenuhi'}>{aspect.lolos ? '✔' : '✘'}</span>
          </span>
        ))}
      </p>
      {explained.length > 0 && (
        <ul className="aspek-alasan" aria-label="Alasan per aspek">
          {explained.map((aspect) => (
            <li key={aspect.kode} className={aspect.lolos ? 'aspek-alasan-lolos' : 'aspek-alasan-gagal'}>
              <span aria-label={aspect.lolos ? 'terpenuhi' : 'belum terpenuhi'}>{aspect.lolos ? '✔' : '✘'}</span>{' '}
              <strong>{aspect.kode}:</strong> {aspect.alasan}
            </li>
          ))}
        </ul>
      )}
    </>
  )
}

/**
 * Isi satu item hasil: tanda periksa manual, penjelasan, alasan gagal, bukti, dan perhitungan. Kosong bila datanya tidak ada.
 * Butir dengan tabel rincian (IV.B-D) menampilkan tombol "Rincian" sesudah penjelasan, menggantikan daftar bukti.
 */
export default function ResultItemBody({ item, onEvidence, foldEvidence = false }: Props) {
  const calculation = item.calculation
  const detail = item.detail_table?.tables?.length ? item.detail_table : null
  return (
    <>
      {item.needs_check && <p className="pesan-info"><strong>Periksa manual:</strong> {item.needs_check}.</p>}
      {item.aspects?.length ? <AspectSummary aspects={item.aspects} /> : item.explanation && <p>{item.explanation}</p>}
      {item.recommendation && item.recommendation !== '-' && <p><strong>Saran perbaikan:</strong> {item.recommendation}</p>}
      {item.error_reason && <p className="pesan-info">{item.error_reason}</p>}
      {detail
        ? <div className="rincian-aksi"><DetailTableButton detail={detail} /></div>
        : <EvidenceList evidence={withReferencePages(item.evidence, item.references)} onEvidence={onEvidence} folded={foldEvidence} />}
      <FoundReferences references={item.references} onEvidence={onEvidence} />
      {calculation && (
        <p className="kode hitungan">
          {calculation.formula}
          {calculation.inputs?.map((input) => <span key={input.label}> · {input.label}: {input.value}</span>)}
          {calculation.result != null && <strong> = {calculation.result}</strong>}
        </p>
      )}
    </>
  )
}
