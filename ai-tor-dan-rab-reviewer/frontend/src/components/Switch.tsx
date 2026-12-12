/** Sakelar aktif/nonaktif. Pengganti tombol teks "Aktifkan"/"Nonaktifkan"; `label` jadi nama aksesibel. */
export default function Switch({ checked, label, onChange, disabled, title }: {
  checked: boolean
  label: string
  onChange: () => void
  disabled?: boolean
  title?: string
}) {
  return (
    <input
      type="checkbox" role="switch" className="sakelar" aria-label={label} title={title ?? label}
      checked={checked} disabled={disabled} onChange={onChange}
    />
  )
}