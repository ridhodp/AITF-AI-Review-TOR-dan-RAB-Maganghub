import { useState } from 'react'
import { errorMessage } from '../../api/errors'
import type { ResultItem } from '../../api/results'
import Toast from '../../components/Toast'

type Props = {
  editable: boolean
  changes: number
  saving: boolean
  saveError: unknown
  conflict: boolean
  /** Item yang penilaiannya berbeda dari AI tetapi belum bercatatan. */
  missingNote: ResultItem[]
  /** Item yang masih "Terjadi Kesalahan": wajib dinilai sebelum finalisasi. */
  failedByAi: ResultItem[]
  onSave: () => void
  onFinalise: () => void
}

const codes = (items: ResultItem[]) => items.map((item) => item.display_code).join(', ')

/** Bilah melayang di bawah lembar periksa: pesan, Simpan draf, dan Finalisasi. */
export default function SaveBar({ editable, changes, saving, saveError, conflict, missingNote, failedByAi, onSave, onFinalise }: Props) {
  // Pengingat item yang gagal dinilai AI: pop-up singkat, sekali untuk setiap daftar item (saat halaman dibuka dan
  // setiap daftarnya berubah), dan lagi bila Finalisasi ditekan. Tidak menetap di atas tombol.
  const failedCodes = codes(failedByAi)
  const [seen, setSeen] = useState<string | null>(null)
  const blocked = failedByAi.length > 0
  if (!editable && !saveError) return null
  return (
    <div className="simpan">
      {!!saveError && conflict && editable && (
        <p className="pesan-info" role="alert">
          Hasil sudah diubah pengguna lain. Data terbaru dimuat; periksa lalu simpan ulang.
        </p>
      )}
      {!!saveError && !(conflict && editable) && <p className="pesan-error" role="alert">{errorMessage(saveError)}</p>}
      {editable && missingNote.length > 0 && (
        <p className="pesan-info">Isi catatan untuk item yang penilaiannya berbeda dari AI: {codes(missingNote)}.</p>
      )}
      {editable && blocked && seen !== failedCodes && (
        <Toast
          key={failedCodes} message={`Item yang gagal dinilai AI wajib dinilai sebelum finalisasi: ${failedCodes}.`}
          onClose={() => setSeen(failedCodes)}
        />
      )}
      {editable && (
        <div className="aksi">
          <button
            type="button" className="button button-primary"
            disabled={changes === 0 || missingNote.length > 0 || saving} onClick={onSave}
          >
            Simpan draf
          </button>
          {/* Bila masih ada item gagal, tombol tampak nonaktif tetapi tetap bisa ditekan untuk memunculkan pengingatnya. */}
          <button
            type="button" className="button" disabled={changes > 0 || saving} aria-disabled={blocked || undefined}
            onClick={() => (blocked ? setSeen(null) : onFinalise())}
          >
            Finalisasi
          </button>
          <span className="redup" role="status">
            {changes === 0 ? 'Tidak ada perubahan yang belum disimpan.' : `${changes} perubahan belum disimpan. Simpan draf terlebih dahulu.`}
          </span>
        </div>
      )}
    </div>
  )
}
