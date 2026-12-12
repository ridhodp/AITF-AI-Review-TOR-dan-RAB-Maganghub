import { isRouteErrorResponse, Link, useRouteError } from 'react-router-dom'
import { homeFor, useAuth } from '../hooks/useAuth'
import { usePageTitle } from '../hooks/usePageTitle'

/** Berkas halaman gagal dimuat, biasanya karena versi baru sudah dipasang sementara tab ini masih memakai versi lama. */
function isStaleChunk(error: unknown): boolean {
  const message = error instanceof Error ? error.message : ''
  return /dynamically imported module|Importing a module script failed|error loading dynamically imported/i.test(message)
}

/**
 * Pengganti halaman saat render atau pemuatan route gagal. `standalone` dipakai di luar Shell
 * (mis. halaman masuk) sehingga perlu wadah sendiri.
 */
export default function RouteError({ standalone = false }: { standalone?: boolean }) {
  const error = useRouteError()
  const user = useAuth((state) => state.user)
  usePageTitle('Terjadi kesalahan')
  if (import.meta.env.DEV) console.error(error)

  const stale = isStaleChunk(error)
  const title = stale ? 'Versi aplikasi telah diperbarui' : 'Halaman tidak dapat ditampilkan'
  const detail = stale
    ? 'Muat ulang halaman untuk memakai versi terbaru.'
    : isRouteErrorResponse(error)
      ? `Terjadi kesalahan (${error.status}). Muat ulang halaman atau kembali ke beranda.`
      : 'Terjadi kesalahan tak terduga. Muat ulang halaman; bila masih terjadi, laporkan ke admin beserta langkah yang Anda lakukan.'

  const body = (
    <div className="kosong" role="alert">
      <p><strong>{title}</strong></p>
      <p>{detail}</p>
      <div className="aksi aksi-tengah">
        <button type="button" className="button button-primary" onClick={() => window.location.reload()}>Muat ulang</button>
        <Link className="button" to={user ? homeFor(user.role) : '/masuk'} reloadDocument>Ke beranda</Link>
      </div>
    </div>
  )
  return standalone ? <main className="lembar lembar-sendiri">{body}</main> : body
}
