import { useQuery } from '@tanstack/react-query'
import { useLayoutEffect, useRef } from 'react'
import { Link, useParams } from 'react-router-dom'
import { errorMessage } from '../api/errors'
import { getResult } from '../api/results'
import { getRequest, getVersions } from '../api/reviewRequests'
import RequestStatusMark from '../components/RequestStatusMark'
import { usePageTitle } from '../hooks/usePageTitle'
import FinalResult from './request/FinalResult'
import { useResultLayout } from './request/layout'
import './VerificationPage.css'

/**
 * Hasil reviu satu versi pengajuan untuk Satker pemiliknya, sebagai halaman sendiri (bisa dibuka dari alamatnya, di tab
 * baru, dan kembali dengan tombol Back). Hasil AI tampil sejak siap diverifikasi; sesudah finalisasi hasil final.
 */
export default function RequestResultPage() {
  const id = useParams().id!
  const request = useQuery({ queryKey: ['request', id], queryFn: () => getRequest(id) })
  const versions = useQuery({ queryKey: ['request', id, 'versions'], queryFn: () => getVersions(id) })
  const result = useQuery({ queryKey: ['request', id, 'result'], queryFn: () => getResult(id), retry: false })
  usePageTitle(request.data ? `Hasil reviu – ${request.data.title}` : 'Hasil reviu')

  const index = (versions.data ?? []).findIndex((version) => version.id === id)
  const [layout, setLayout] = useResultLayout()

  // Kepala (judul, pilihan tampilan, status) menempel saat digulir; dokumen menempel tepat di bawahnya.
  const pageRef = useRef<HTMLDivElement>(null)
  const headRef = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const page = pageRef.current
    const head = headRef.current
    if (!page || !head) return
    const update = () => page.style.setProperty('--tinggi-kepala', `${head.offsetHeight}px`)
    update()
    if (typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(update)
    observer.observe(head)
    return () => observer.disconnect()
  }, [])

  const stage = index < 0 ? null : index === 0 ? 'Pengajuan awal' : `Perbaikan ${index}`

  return (
    <div className="halaman-verifikasi" ref={pageRef}>
      <p className="redup jejak">
        <Link to="/pengajuan">Pengajuan</Link>
        {' / '}
        <Link to={`/pengajuan/${id}`}>{request.data?.title ?? 'Pengajuan'}</Link>
        {' / '}Hasil reviu
      </p>
      {/* Menempel saat digulir: pilihan tampilan selalu terjangkau, seperti di halaman verifikasi. */}
      <div className="kepala kepala-menempel" ref={headRef}>
        <div>
          <h1>Hasil reviu</h1>
          {stage && <p className="redup">{stage} · Versi {index + 1}</p>}
        </div>
        <div className="aksi">
          {result.data && (
            <div className="pilih-tampilan" role="group" aria-label="Tampilan">
              <button type="button" aria-pressed={layout === 'tabel'} onClick={() => setLayout('tabel')}>Tabel</button>
              <button type="button" aria-pressed={layout === 'daftar'} onClick={() => setLayout('daftar')}>Daftar + dokumen</button>
            </div>
          )}
          {request.data && <RequestStatusMark request={request.data} />}
        </div>
      </div>

      {(result.isPending || request.isPending) && <p className="redup">Memuat hasil…</p>}
      {result.isError && (
        <>
          <p className="pesan-error" role="alert">{errorMessage(result.error)}</p>
          <p><Link to={`/pengajuan/${id}`}>Kembali ke pengajuan</Link></p>
        </>
      )}
      {result.data && <FinalResult id={id} result={result.data} snapshot={request.data?.category_snapshot} layout={layout} onLayout={setLayout} />}
    </div>
  )
}
