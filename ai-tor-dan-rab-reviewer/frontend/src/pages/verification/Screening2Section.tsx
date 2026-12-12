import { resultStatus, type Evidence, type ReviewResult } from '../../api/results'
import type { Category } from '../../api/reviewRequests'
import CategoryDescription from '../../components/CategoryDescription'
import CategoryOptions from '../../components/CategoryOptions'
import { EvidenceList, FoundReferences } from '../../components/ResultItemBody'
import StatusMark from '../../components/StatusMark'
import TableScroll from '../../components/TableScroll'
import { useCategoryCode, useCategoryLabel, type CategorySnapshot } from '../../hooks/useCategories'

type Screening2 = NonNullable<NonNullable<ReviewResult['hasil_ai']>['screening_2']>

type Props = {
  screening2?: Screening2 | null
  claimed: Category
  /** Kategori final yang berlaku: draf bila ada, selain itu yang tersimpan. */
  finalCategory: Category | null
  /** Catatan kategori yang berlaku: draf bila ada, selain itu yang tersimpan. */
  categoryNote: string
  editable: boolean
  onFinalCategory: (category: Category) => void
  onCategoryNote: (note: string) => void
  onEvidence: (entry: Evidence) => void
  /** Nomor dan nama kategori saat pengajuan dikirim. */
  snapshot?: CategorySnapshot
  /** Tampilan Daftar + dokumen: kolom sempit, jadi berupa daftar isian, bukan tabel. */
  stacked?: boolean
}

/**
 * Kotak Kategori (bentuk tabel, seperti hasil reviu Satker): kategori yang diajukan Satker, rekomendasi AI beserta
 * catatan dan buktinya, lalu kategori final dan catatan kategori yang diisi ROCAN.
 */
export default function Screening2Section({ screening2, claimed, finalCategory, categoryNote, editable, onFinalCategory, onCategoryNote, onEvidence, snapshot, stacked = false }: Props) {
  const label = useCategoryLabel()
  const categoryCode = useCategoryCode()
  const categoryLabel = (code: Category) => label(code, snapshot)
  // Alasan kategori yang lolos sudah tertulis di daftar kategori yang diperiksa; jangan diulang.
  const explanation = screening2?.explanation && !screening2.checked?.some((entry) => entry.alasan === screening2.explanation)
    ? screening2.explanation : null
  // Acuan kategorisasi hanya konteks model (bukan bukti), jadi semuanya ditampilkan, diawali nomor kategorinya.
  const found = (
    <FoundReferences
      references={screening2?.references} title="Dokumen acuan yang ditemukan" onEvidence={onEvidence}
      categoryLabel={(code) => categoryCode(code as Category, snapshot)}
    />
  )
  return (
    <section className="bagian hasil-kategori" aria-labelledby="kategori-judul">
      <h2 id="kategori-judul">Kategori</h2>
      {stacked ? (
        <dl className="rincian">
          <dt>Kategori Pengajuan</dt>
          <dd>{categoryLabel(claimed)}<CategoryDescription code={claimed} /></dd>
          <dt>AI</dt>
          <dd>{screening2?.recommended_category ? categoryLabel(screening2.recommended_category) : '–'}
                {screening2?.ai_recommended_category && screening2.recommended_category && (
                  <small className="catatan-alih">
                    AI memilih {categoryLabel(screening2.ai_recommended_category)}, tetapi kategori itu nonaktif saat reviu
                    dimulai, jadi dialihkan ke {categoryLabel(screening2.recommended_category)}.
                  </small>
                )}
                <div><StatusMark {...resultStatus(screening2?.status)} /></div></dd>
          <dt>Catatan AI</dt>
          <dd>{/* Setiap kategori strategis: cirinya terbukti di TOR atau tidak. Rekomendasi = yang pertama terbukti. */}
                {!!screening2?.checked?.length && (
                  <ul className="kategori-diperiksa" aria-label="Kategori yang diperiksa AI">
                    {screening2.checked.map((entry) => (
                      <li key={entry.code}>
                        <strong className={entry.lolos ? 'aspek-lolos' : 'aspek-gagal'}>
                          {snapshot?.[entry.code]?.display_code ?? entry.display_code ?? entry.code} <span aria-label={entry.lolos ? 'cirinya terbukti' : 'cirinya tidak terbukti'}>{entry.lolos ? '✔' : '✘'}</span>
                        </strong>{' '}
                        {entry.alasan}
                      </li>
                    ))}
                  </ul>
                )}
                {explanation && <p>{explanation}</p>}
                <EvidenceList evidence={screening2?.evidence} onEvidence={onEvidence} />
                {found}
                {!screening2?.checked?.length && !explanation && !screening2?.evidence?.length && <span className="redup">–</span>}</dd>
          <dt>Kategori Final</dt>
          <dd><div className="field kategori-final">
                  <label htmlFor="kategori-final" className="sr-only">Kategori final</label>
                  <select
                    id="kategori-final" disabled={!editable} value={finalCategory ?? ''}
                    onChange={(event) => onFinalCategory(event.target.value as Category)}
                  >
                    <option value="" disabled>Belum ditetapkan</option>
                    <CategoryOptions snapshot={snapshot} />
                  </select>
                  <CategoryDescription code={finalCategory ?? ''} />
                </div></dd>
          <dt>Catatan Verifikator</dt>
          <dd><div className="field kategori-final">
                  <label htmlFor="catatan-kategori" className="sr-only">Catatan kategori</label>
                  {editable ? (
                    <textarea
                      id="catatan-kategori" value={categoryNote} maxLength={5000}
                      placeholder="Alasan kategori final untuk Satuan Kerja (opsional)"
                      onChange={(event) => onCategoryNote(event.target.value)}
                    />
                  ) : <p id="catatan-kategori">{categoryNote || <span className="redup">Tanpa catatan.</span>}</p>}
                </div></dd>
        </dl>
      ) : (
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
              <td>{categoryLabel(claimed)}<CategoryDescription code={claimed} /></td>
              <td>
                {screening2?.recommended_category ? categoryLabel(screening2.recommended_category) : '–'}
                {screening2?.ai_recommended_category && screening2.recommended_category && (
                  <small className="catatan-alih">
                    AI memilih {categoryLabel(screening2.ai_recommended_category)}, tetapi kategori itu nonaktif saat reviu
                    dimulai, jadi dialihkan ke {categoryLabel(screening2.recommended_category)}.
                  </small>
                )}
                <div><StatusMark {...resultStatus(screening2?.status)} /></div>
              </td>
              <td className="tabel-catatan tabel-catatan-ai">
                {/* Setiap kategori strategis: cirinya terbukti di TOR atau tidak. Rekomendasi = yang pertama terbukti. */}
                {!!screening2?.checked?.length && (
                  <ul className="kategori-diperiksa" aria-label="Kategori yang diperiksa AI">
                    {screening2.checked.map((entry) => (
                      <li key={entry.code}>
                        <strong className={entry.lolos ? 'aspek-lolos' : 'aspek-gagal'}>
                          {snapshot?.[entry.code]?.display_code ?? entry.display_code ?? entry.code} <span aria-label={entry.lolos ? 'cirinya terbukti' : 'cirinya tidak terbukti'}>{entry.lolos ? '✔' : '✘'}</span>
                        </strong>{' '}
                        {entry.alasan}
                      </li>
                    ))}
                  </ul>
                )}
                {explanation && <p>{explanation}</p>}
                <EvidenceList evidence={screening2?.evidence} onEvidence={onEvidence} />
                {found}
                {!screening2?.checked?.length && !explanation && !screening2?.evidence?.length && <span className="redup">–</span>}
              </td>
              <td>
                <div className="field kategori-final">
                  <label htmlFor="kategori-final" className="sr-only">Kategori final</label>
                  <select
                    id="kategori-final" disabled={!editable} value={finalCategory ?? ''}
                    onChange={(event) => onFinalCategory(event.target.value as Category)}
                  >
                    <option value="" disabled>Belum ditetapkan</option>
                    <CategoryOptions snapshot={snapshot} />
                  </select>
                  <CategoryDescription code={finalCategory ?? ''} />
                </div>
              </td>
              <td className="tabel-catatan tabel-catatan-rocan">
                <div className="field kategori-final">
                  <label htmlFor="catatan-kategori" className="sr-only">Catatan kategori</label>
                  {editable ? (
                    <textarea
                      id="catatan-kategori" value={categoryNote} maxLength={5000}
                      placeholder="Alasan kategori final untuk Satuan Kerja (opsional)"
                      onChange={(event) => onCategoryNote(event.target.value)}
                    />
                  ) : <p id="catatan-kategori">{categoryNote || <span className="redup">Tanpa catatan.</span>}</p>}
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </TableScroll>
      )}
    </section>
  )
}
