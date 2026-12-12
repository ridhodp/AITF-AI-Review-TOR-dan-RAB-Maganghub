import { useQuery } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { DASHBOARD_KEY, getDashboard } from '../api/dashboard'
import { errorMessage } from '../api/errors'
import { listRequests, roCode } from '../api/reviewRequests'
import RequestStatusMark from '../components/RequestStatusMark'
import BarChart from '../components/BarChart'
import { waktu } from '../format'
import { useAuth } from '../hooks/useAuth'
import { useFiscalYear } from '../hooks/useFiscalYear'
import { usePageTitle } from '../hooks/usePageTitle'
import { buckets, PERIOD_LABEL, todayInJakarta, type Period } from '../periods'
import TableScroll from '../components/TableScroll'

const PERIODS = Object.keys(PERIOD_LABEL) as Period[]
const MASTER_DATA = [
  ['checklist', 'Checklist'], ['reference_documents', 'Dokumen acuan'], ['categories', 'Kategori'], ['master_ro', 'Master RO'],
] as const

function Angka({ label, value, tone, children }: { label: string; value: number; tone?: string; children?: ReactNode }) {
  return (
    <div className={tone ? `angka angka-${tone}` : 'angka'} role="group" aria-label={label}>
      <p>{label}</p>
      <strong>{value.toLocaleString('id-ID')}</strong>
      {children && <small>{children}</small>}
    </div>
  )
}

export default function DashboardPage() {
  usePageTitle('Dashboard')
  const isRocan = useAuth((state) => state.user?.role === 'rocan')
  const [period, setPeriod] = useState<Period>('tanggal')
  // Tahun dari pemilih di bilah atas (berlaku di semua halaman).
  const { year, all, existing, query: years } = useFiscalYear()
  // "Semua tahun": ringkasan tanpa saringan tahun.
  const ready = existing.length > 0 && (year !== undefined || all)
  const dashboard = useQuery({
    queryKey: [...DASHBOARD_KEY, year ?? 'semua'],
    queryFn: () => getDashboard(year),
    enabled: ready,
  })
  const data = dashboard.data
  // Pengajuan terbaru Satker pada tahun ini (daftar backend urut terbaru dulu).
  const latest = useQuery({
    queryKey: ['requests', { fiscal_year: year, limit: 1, offset: 0 }],
    queryFn: () => listRequests({ fiscal_year: year, limit: 1, offset: 0 }),
    enabled: !isRocan && ready,
  })
  const last = latest.data?.rows[0]
  const decided = data ? data.requests.lolos + data.requests.tidak_lolos : 0
  const share = (count: number) => (decided ? `${Math.round((count / decided) * 100)}% dari yang sudah diputuskan` : undefined)

  return (
    <>
      <div className="kepala">
        <div>
          <h1>Dashboard</h1>
          <p>
            {all ? 'Ringkasan semua tahun anggaran' : year === undefined ? 'Ringkasan isi aplikasi' : `Ringkasan tahun anggaran ${year}`}
            {data && ` · diperbarui ${waktu(new Date(dashboard.dataUpdatedAt).toISOString())}`}
          </p>
        </div>
      </div>

      {[years, dashboard].filter((query) => query.isError).map((query, index) => (
        <p key={index} className="pesan-error" role="alert">{errorMessage(query.error)}</p>
      ))}
      {(years.isPending || (ready && dashboard.isPending)) && <p className="redup">Memuat dashboard…</p>}
      {years.isSuccess && existing.length === 0 && (
        <div className="kosong">
          <p>{isRocan ? 'Belum ada tahun anggaran. Tambahkan baris Master RO lebih dulu.' : 'Belum ada tahun anggaran.'}</p>
        </div>
      )}

      {data && (
        <>
          <h2 className="dasbor-judul">Pengajuan</h2>
          <div className="angka-grid">
            <Angka label="Total pengajuan" value={data.requests.total} />
            <Angka label="Menunggu verifikasi" value={data.requests.menunggu_verifikasi} tone="kuning" />
            <Angka label="Lolos" value={data.requests.lolos} tone="hijau">{share(data.requests.lolos)}</Angka>
            <Angka label="Tidak lolos" value={data.requests.tidak_lolos} tone="merah">{share(data.requests.tidak_lolos)}</Angka>
          </div>

          {last && (
            <section className="bagian terakhir" aria-labelledby="pengajuan-terakhir">
              <h2 id="pengajuan-terakhir" className="dasbor-judul">Pengajuan terakhir</h2>
              <div className="terakhir-isi">
                <div>
                  <Link to={`/pengajuan/${last.id}`}><strong>{last.title}</strong></Link>
                  <small><span className="kode">{roCode(last)}</span> {last.hierarchy_snapshot?.ro_name}</small>
                </div>
                <dl>
                  <div><dt>Tahap</dt><dd>{last.version_number > 1 ? `Perbaikan ${last.version_number - 1}` : 'Pengajuan awal'}</dd></div>
                  <div><dt>Diajukan</dt><dd>{waktu(last.submitted_at)}</dd></div>
                  <div><dt>Status</dt><dd><RequestStatusMark request={last} /></dd></div>
                </dl>
              </div>
            </section>
          )}

          {data.master_data && (
            <>
              <h2 className="dasbor-judul">Data master</h2>
              <div className="angka-grid">
                {MASTER_DATA.map(([key, label]) => {
                  const count = data.master_data![key]
                  return <Angka key={key} label={label} value={count.total}>{`${count.active} aktif · ${count.inactive} nonaktif`}</Angka>
                })}
              </div>
            </>
          )}

          <div className={data.units ? 'dasbor-dua' : undefined}>
            {data.units && (
              <section className="bagian">
                <h2>Ringkasan per satuan kerja</h2>
                {data.units.length === 0 ? (
                  <p className="redup">Belum ada pengajuan pada tahun ini.</p>
                ) : (
                  <TableScroll>
                    <table className="table">
                      <thead>
                        <tr><th>Satuan kerja</th><th>Total</th><th>Lolos</th><th>Tidak lolos</th><th>Dalam proses</th></tr>
                      </thead>
                      <tbody>
                        {data.units.map((unit) => (
                          <tr key={`${unit.unit_eselon1_code}|${unit.unit_eselon2_code}`}>
                            <td>{unit.unit_eselon2_name ?? '–'}<small>{unit.unit_eselon1_name ?? '–'}</small></td>
                            <td className="kode">{unit.total}</td>
                            <td className="kode">{unit.lolos}</td>
                            <td className="kode">{unit.tidak_lolos}</td>
                            <td className="kode">{unit.dalam_proses}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </TableScroll>
                )}
              </section>
            )}

            <section className="bagian">
              <div className="dasbor-kepala">
                <div>
                  <h2>Jumlah pengajuan</h2>
                  <p className="redup">Pengajuan baru menurut tanggal diajukan</p>
                </div>
                <div className="tab" role="tablist" aria-label="Rentang grafik">
                  {PERIODS.map((item) => (
                    <button key={item} type="button" role="tab" aria-selected={period === item} onClick={() => setPeriod(item)}>
                      {PERIOD_LABEL[item]}
                    </button>
                  ))}
                </div>
              </div>
              <BarChart
                label={`Jumlah pengajuan baru ${PERIOD_LABEL[period].toLowerCase()}`}
                data={buckets(data.daily, period, todayInJakarta())}
              />
            </section>
          </div>
        </>
      )}
    </>
  )
}
