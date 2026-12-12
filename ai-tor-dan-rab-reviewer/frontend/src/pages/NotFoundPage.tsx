import { usePageTitle } from '../hooks/usePageTitle'

export default function NotFoundPage() {
  usePageTitle('Halaman tidak ditemukan')
  return (
    <>
      <div className="kepala"><h1>Halaman tidak ditemukan</h1></div>
      <p>Alamat ini tidak ada atau belum tersedia. Pilih menu di samping untuk melanjutkan.</p>
    </>
  )
}
