import { useLayoutEffect, useRef, useState } from 'react'
import type { Category } from '../../api/reviewRequests'
import { DECISION_LABEL, runHeading, sectionRuns, type Evidence, type ReviewResult } from '../../api/results'
import CategoryDescription from '../../components/CategoryDescription'
import { EvidenceList } from '../../components/ResultItemBody'
import TableScroll from '../../components/TableScroll'
import { waktu } from '../../format'
import { useCategoryLabel, type CategorySnapshot } from '../../hooks/useCategories'
import { itemAnchor } from '../verification/assessment'
import DocumentPane, { type DocumentView } from '../verification/DocumentPane'
import { evidenceView, useReleaseDocuments } from '../verification/documents'
import ItemRow from '../verification/ItemRow'
import type { Layout } from './layout'
import ResultTable from './ResultTable'

/**
 * Hasil reviu untuk Satker: keputusan dan catatan finalisasi (atau penanda belum diverifikasi), lalu Checklist (butir)
 * dan Kategori (kategori usulan, rekomendasi dan catatan AI, kategori final, dan catatan verifikator). Sebelum
 * finalisasi kategori final dan catatan verifikator masih kosong. Seperti halaman verifikasi ROCAN, ada dua tampilan:
 * Tabel, dan Daftar + dokumen (TOR, RAB, dan dokumen acuan di samping daftar butir); pilihannya ada di kepala halaman
 * yang menempel (``layout``). Bukti yang diklik di tabel membuka tampilan Daftar + dokumen di butir yang sama.
 */
export default function FinalResult({ id, result, snapshot, layout, onLayout: setLayout }: {
  id: string; result: ReviewResult; snapshot?: CategorySnapshot; layout: Layout; onLayout: (next: Layout) => void
}) {
  const categoryLabel = useCategoryLabel()
  const verified = result.verified !== false
  const final = verified ? result.hasil_final.final_category : null
  const ai = result.ai_category
  const label = (code?: Category | null) => (code ? categoryLabel(code, snapshot) : '–')
  const empty = <span className="redup">–</span>
  const items = result.hasil_final.items

  const [view, setView] = useState<DocumentView>({ kind: 'tor' })
  // Butir yang buktinya diklik di tabel: setelah pindah ke tampilan daftar, halaman digulir ke butir itu.
  const scrollTo = useRef<string | null>(null)
  useLayoutEffect(() => {
    if (layout === 'daftar' && scrollTo.current) {
      document.getElementById(itemAnchor(scrollTo.current))?.scrollIntoView?.({ block: 'center', inline: 'nearest' })
      scrollTo.current = null
    }
  }, [layout])
  // PDF yang sudah diunduh untuk penampil dilepas saat halaman ini ditutup.
  useReleaseDocuments(id)

  const showEvidence = (entry: Evidence, itemId?: string) => {
    if (layout === 'tabel') {
      setLayout('daftar')
      scrollTo.current = itemId ?? null
    }
    setView((shown) => evidenceView(entry, shown))
  }

  const claimed = label(ai?.claimed_category)
  const recommended = ai?.recommended_category ? <>{label(ai.recommended_category)}<CategoryDescription code={ai.recommended_category} /></> : empty
  const aiNote = (
    <>
      {ai?.explanation ? <p>{ai.explanation}</p> : empty}
      <EvidenceList evidence={ai?.evidence} onEvidence={showEvidence} />
    </>
  )
  const finalCategory = final ? <>{label(final)}<CategoryDescription code={final} /></> : <span className="redup">Menunggu verifikasi</span>
  const categoryNote = (verified && result.hasil_final.category_note) || empty

  return (
    <div className={layout === 'daftar' ? 'hasil-satker verifikasi' : 'hasil-satker'}>
      {layout === 'daftar' && <DocumentPane id={id} view={view} onKind={(kind) => setView((shown) => ({ kind, reference: shown.reference }))} />}
      <div className="lembar-periksa">
      {verified ? (
        <dl className="rincian">
          <dt>Keputusan</dt>
          <dd>{result.decision ? DECISION_LABEL[result.decision] : '–'} <span className="redup">({waktu(result.finalized_at)})</span></dd>
          {result.finalization_note && (
            <>
              <dt>Catatan finalisasi</dt>
              <dd className="catatan-finalisasi">{result.finalization_note}</dd>
            </>
          )}
        </dl>
      ) : (
        <p className="pesan-info" role="status">Hasil AI, belum diverifikasi. Isinya dapat berubah setelah diperiksa verifikator.</p>
      )}
      <section className="bagian hasil-checklist" aria-labelledby="hasil-checklist-judul">
        <h2 id="hasil-checklist-judul">Checklist</h2>
        {layout === 'tabel' && <ResultTable items={items} verified={verified} onEvidence={showEvidence} />}
        {/* Urut kode seperti tabel; judul kelompok sekali, lalu satu kartu per butir (baca saja). */}
        {layout === 'daftar' && sectionRuns(items).map((run, runIndex) => (
          <section key={`${runIndex}-${run.section}`} className="kelompok kelompok-butir">
            {runHeading(run, (item) => item.criterion) && <h3>{run.section}</h3>}
            <ul className="daftar-butir">
              {run.items.map((item) => (
                <ItemRow
                  key={item.item_id} item={item} criterion={item.criterion ?? undefined} editable={false} awaiting={!verified}
                  onEdit={() => {}} onEvidence={showEvidence}
                />
              ))}
            </ul>
          </section>
        ))}
      </section>

      <section className="bagian hasil-kategori" aria-labelledby="hasil-kategori-judul">
        <h2 id="hasil-kategori-judul">Kategori</h2>
        {layout === 'tabel' ? (
        <TableScroll>
          <table className="table tabel-verifikasi tabel-kategori">
            <thead>
              <tr>
                <th>Kategori Pengajuan</th><th>AI</th><th className="tabel-catatan-ai">Catatan AI</th>
                <th>Kategori Final</th><th className="tabel-catatan-rocan">Catatan Verifikator</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>{claimed}</td>
                <td>{recommended}</td>
                <td className="tabel-catatan tabel-catatan-ai">{aiNote}</td>
                <td>{finalCategory}</td>
                <td className="tabel-catatan tabel-catatan-rocan">{categoryNote}</td>
              </tr>
            </tbody>
          </table>
        </TableScroll>
        ) : (
          <dl className="rincian">
            <dt>Kategori Pengajuan</dt><dd>{claimed}</dd>
            <dt>AI</dt><dd>{recommended}</dd>
            <dt>Catatan AI</dt><dd>{aiNote}</dd>
            <dt>Kategori Final</dt><dd>{finalCategory}</dd>
            <dt>Catatan Verifikator</dt><dd>{categoryNote}</dd>
          </dl>
        )}
      </section>
      </div>
    </div>
  )
}
