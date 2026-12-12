/** Kemajuan unggahan berkas besar; `value` 0–1, `null` bila belum ada data dari browser. */
export default function UploadProgress({ value }: { value: number | null }) {
  const percent = value === null ? null : Math.round(value * 100)
  return (
    <div className="unggah-progres" role="status">
      <progress max={100} value={percent ?? undefined} aria-label="Kemajuan unggahan" />
      <span>{percent === null ? 'Mengunggah…' : percent < 100 ? `Mengunggah… ${percent}%` : 'Berkas terkirim, menunggu server…'}</span>
    </div>
  )
}
