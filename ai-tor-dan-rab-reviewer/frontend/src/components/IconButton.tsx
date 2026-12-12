import { Link } from 'react-router-dom'
import Icon, { type IconName } from './Icon'

/** Tombol aksi di tabel: hanya ikon. `label` jadi nama aksesibel dan tooltip, jadi tulis lengkap dengan nama barisnya. */
export default function IconButton({ icon, label, onClick, disabled, danger, urgent, title, tooltip }: {
  icon: IconName
  label: string
  onClick: () => void
  disabled?: boolean
  danger?: boolean
  /** Merah terus, untuk aksi yang perlu segera dilakukan (mis. proses ulang dokumen gagal). danger hanya merah saat disorot. */
  urgent?: boolean
  /** Tooltip bila berbeda dari `label`, mis. alasan tombol nonaktif. */
  title?: string
  /** Keterangan singkat yang terlihat saat ikon disorot atau difokuskan dengan keyboard. */
  tooltip?: string
}) {
  return (
    <button
      type="button" className={`tombol-aksi${danger ? ' tombol-aksi-bahaya' : ''}${urgent ? ' tombol-aksi-mendesak' : ''}`}
      aria-label={label} title={tooltip ? undefined : (title ?? label)} data-tooltip={tooltip} disabled={disabled} onClick={onClick}
    >
      <Icon name={icon} size={18} />
    </button>
  )
}

/** Seperti `IconButton`, tetapi berpindah halaman (mis. lihat detail). */
export function IconLink({ icon, label, to }: { icon: IconName; label: string; to: string }) {
  return (
    <Link className="tombol-aksi" to={to} aria-label={label} title={label}>
      <Icon name={icon} size={18} />
    </Link>
  )
}
