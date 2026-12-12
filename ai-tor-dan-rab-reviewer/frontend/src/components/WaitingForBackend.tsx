/** Pengganti isi halaman saat endpoint backend-nya belum ada (lihat isMissingEndpoint). */
export default function WaitingForBackend({ what }: { what: string }) {
  return (
    <div className="kosong" role="status">
      <p><strong>Fitur ini menunggu backend.</strong></p>
      <p>Halaman sudah siap; {what} akan tampil setelah backend menyediakan endpoint-nya.</p>
    </div>
  )
}
