import { useEffect, useRef, useState } from 'react'

export interface MultiSelectOption {
  key: string
  label: string
  /** Keterangan di belakang label, mis. "(2 dokumen)". */
  note?: string
}

interface Props {
  id: string
  /** id elemen label yang menamai dropdown ini. */
  labelledBy: string
  options: MultiSelectOption[]
  value: string[]
  onChange: (next: string[]) => void
  /** Teks saat belum ada yang dipilih. */
  placeholder: string
  invalid?: boolean
}

/**
 * Dropdown yang bisa memilih lebih dari satu. Pilihan terpilih tampil sebagai label kecil di bawah tombol,
 * masing-masing bisa dihapus tanpa membuka daftar.
 */
export default function MultiSelect({ id, labelledBy, options, value, onChange, placeholder, invalid }: Props) {
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const closeOutside = (event: MouseEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', closeOutside)
    return () => document.removeEventListener('mousedown', closeOutside)
  }, [open])

  const labels = new Map(options.map((option) => [option.key, option.label]))
  const toggle = (key: string) => onChange(value.includes(key) ? value.filter((entry) => entry !== key) : [...value, key])

  return (
    <div className="multi-pilih" ref={root}>
      <button
        type="button" id={id} className="multi-pilih-tombol" aria-labelledby={labelledBy} aria-haspopup="true"
        aria-expanded={open} aria-invalid={invalid || undefined} onClick={() => setOpen(!open)}
        onKeyDown={(event) => { if (event.key === 'Escape' && open) { event.stopPropagation(); setOpen(false) } }}
      >
        {value.length ? `${value.length} dipilih` : placeholder}
      </button>
      {open && (
        <div role="group" aria-labelledby={labelledBy} className="multi-pilih-daftar">
          {options.map((option) => (
            <label key={option.key} className="pilihan">
              <input type="checkbox" checked={value.includes(option.key)} onChange={() => toggle(option.key)} />{' '}
              {option.label}{option.note && <span className="redup"> {option.note}</span>}
            </label>
          ))}
        </div>
      )}
      {value.length > 0 && (
        <ul className="multi-pilih-terpilih" aria-labelledby={labelledBy}>
          {value.map((key) => (
            <li key={key}>
              {labels.get(key) ?? key}
              <button type="button" aria-label={`Hapus ${labels.get(key) ?? key}`} onClick={() => toggle(key)}>×</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
