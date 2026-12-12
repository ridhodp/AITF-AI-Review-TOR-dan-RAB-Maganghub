import { errorMessage } from '../../api/errors'
import PdfViewer from '../../components/PdfViewer'
import { useDocumentUrl, useReferenceFile } from './documents'

export type DocumentKind = 'tor' | 'rab' | 'acuan'
/** ``jump`` naik setiap kali bukti diklik, juga bukti yang sama: penampil kembali ke halamannya dan sorotan muncul lagi. */
export type DocumentView = {
  kind: DocumentKind; page?: number; quote?: string | null; bbox?: number[] | null; jump?: number
  /** Label bukti (bagian atau isian, mis. "Unit Eselon I/II"): kutipan dicari sesudahnya. */
  anchor?: string | null
  /** Dokumen acuan terakhir yang dibuka: tetap jadi pilihan ketiga saat pindah ke TOR atau RAB. */
  reference?: { id: string; title: string } | null
}

/**
 * Dokumen TOR/RAB di samping daftar item, dan dokumen acuan yang dibuka dari bukti atau acuan hasil pencarian. Bukti
 * yang diklik membuka halaman dan menyorot kutipannya. Dokumen acuan selain PDF (DOCX/XLSX) tidak bisa ditampilkan,
 * jadi ditawarkan untuk diunduh.
 */
export default function DocumentPane({ id, view, onKind }: { id: string; view: DocumentView; onKind: (kind: DocumentKind) => void }) {
  // URL objek dilepas halaman verifikasi saat ditutup (useReleaseDocuments), bukan saat panel ini disembunyikan.
  const own = useDocumentUrl(id, view.kind === 'rab' ? 'rab' : 'tor', view.kind !== 'acuan')
  const reference = useReferenceFile(id, view.kind === 'acuan' ? view.reference?.id : undefined)
  const file = view.kind === 'acuan' ? reference : own
  const name = view.kind === 'acuan' ? view.reference?.title ?? 'Dokumen acuan' : view.kind.toUpperCase()
  const url = view.kind === 'acuan' ? reference.data?.url : own.data

  return (
    <div className="dokumen">
      <div className="dokumen-pilih">
        {(['tor', 'rab'] as const).map((kind) => (
          <button key={kind} type="button" aria-pressed={view.kind === kind} onClick={() => onKind(kind)}>{kind.toUpperCase()}</button>
        ))}
        {view.reference && (
          <button type="button" className="dokumen-acuan" aria-pressed={view.kind === 'acuan'} title={view.reference.title} onClick={() => onKind('acuan')}>
            {view.reference.title}
          </button>
        )}
      </div>
      {file.isError && <p className="pesan-error" role="alert">{errorMessage(file.error)}</p>}
      {file.isPending && <p className="redup">Memuat {name}…</p>}
      {view.kind === 'acuan' && reference.data && !reference.data.pdf ? (
        <p className="pesan-info">
          {name} bukan PDF, jadi tidak bisa ditampilkan di sini.{' '}
          <a href={reference.data.url} download={reference.data.name}>Unduh {reference.data.name}</a>
        </p>
      ) : url && (
        <PdfViewer
          key={view.kind === 'acuan' ? `acuan-${view.reference?.id}` : view.kind} url={url} name={name}
          page={view.page} quote={view.quote} bbox={view.bbox} jump={view.jump} anchor={view.anchor}
        />
      )}
    </div>
  )
}
