import { useEffect, useRef, useState, type DragEvent } from 'react'

type Props = {
  label: string
  /** Daftar ekstensi dipisah koma, mis. ".pdf,.docx". */
  accept?: string
  maxSizeMb: number
  file: File | null
  onChange: (file: File | null) => void
  /** Hanya tanda visual; formulir tetap memeriksa berkasnya sendiri. */
  required?: boolean
  /** Berkas yang sudah tersimpan di draf; tampil selama belum ada berkas baru yang dipilih (berkas baru menggantikannya). */
  stored?: { name: string; size: number | null } | null
  onOpenStored?: () => void
}

const mb = (size: number) => `${(size / 1024 / 1024).toFixed(2)} MB`

function daftar(items: string[]): string {
  return items.length < 2 ? items.join('') : `${items.slice(0, -1).join(', ')}, atau ${items.at(-1)}`
}

export default function FileUploader({
  label, accept = '.pdf', maxSizeMb, file, onChange, required = false, stored, onOpenStored,
}: Props) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [error, setError] = useState('')
  const [dragging, setDragging] = useState(false)
  const extensions = accept.split(',').map((item) => item.trim().toLowerCase())
  const formats = daftar(extensions.map((item) => item.slice(1).toUpperCase()))

  // Berkas dikosongkan dari luar (mis. formulir dikosongkan): kosongkan juga inputnya.
  useEffect(() => {
    if (!file && inputRef.current) inputRef.current.value = ''
  }, [file])

  function reject(message: string) {
    setError(message)
    onChange(null)
    if (inputRef.current) inputRef.current.value = ''
  }

  function choose(candidate?: File) {
    if (!candidate) return
    // Pemeriksaan awal saja; backend memeriksa isi file (signature) dan ukurannya lagi.
    if (!extensions.some((extension) => candidate.name.toLowerCase().endsWith(extension))) {
      return reject(`File harus berformat ${formats}`)
    }
    if (candidate.size === 0) return reject('File kosong')
    if (candidate.size > maxSizeMb * 1024 * 1024) return reject(`Ukuran file melebihi ${maxSizeMb} MB`)
    setError('')
    onChange(candidate)
  }

  // Seret-lepas melengkapi input biasa (yang tetap bisa dipakai dengan papan ketik).
  function drop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault()
    setDragging(false)
    if (event.dataTransfer.files.length > 1) return reject('Lepaskan satu berkas saja')
    choose(event.dataTransfer.files[0])
  }

  return (
    <div
      className={dragging ? 'field unggah-zona unggah-zona-aktif' : 'field unggah-zona'}
      onDragOver={(event) => { event.preventDefault(); setDragging(true) }}
      onDragLeave={(event) => { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false) }}
      onDrop={drop}
    >
      <label>
        <span className={required ? 'wajib' : undefined}>{label}</span>
        <input ref={inputRef} type="file" accept={accept} onChange={(event) => choose(event.target.files?.[0])} />
      </label>
      <span className="unggah-zona-petunjuk" aria-hidden="true">atau seret berkas ke sini</span>
      {error
        ? <p className="pesan-error" role="alert">{error}</p>
        : file
        ? <small>{`${file.name} (${mb(file.size)})`}</small>
        : stored
        ? (
          <small>
            Tersimpan di draf: {stored.name}{stored.size !== null && ` (${mb(stored.size)})`}
            {onOpenStored && <> · <button type="button" className="button-polos" aria-label={`Lihat ${label} tersimpan`} onClick={onOpenStored}>Lihat</button></>}
          </small>
        )
        : <small>{`Format ${formats}, maksimal ${maxSizeMb} MB.`}</small>}
    </div>
  )
}
