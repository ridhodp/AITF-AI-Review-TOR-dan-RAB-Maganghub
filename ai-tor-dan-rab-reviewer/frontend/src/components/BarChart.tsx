import type { Bucket } from '../periods'

const W = 600
const H = 240
const LEFT = 32
const RIGHT = 8
const TOP = 12
const BOTTOM = 28

/** Grafik batang SVG sederhana. Setiap batang berjudul jumlahnya, agar terbaca saat disorot dan oleh pembaca layar. */
export default function BarChart({ label, data }: { label: string; data: Bucket[] }) {
  if (data.every((bucket) => bucket.count === 0)) return <p className="kosong">Belum ada pengajuan baru pada rentang ini.</p>

  const max = Math.max(...data.map((bucket) => bucket.count))
  const ticks = max >= 2 ? [0, Math.round(max / 2), max] : [0, max]
  const plot = H - TOP - BOTTOM
  const slot = (W - LEFT - RIGHT) / data.length
  const y = (value: number) => TOP + plot * (1 - value / max)
  // Paling banyak sekitar 7 label, dihitung dari batang terbaru, agar tidak bertumpuk.
  const step = Math.ceil(data.length / 7)
  const labelled = (index: number) => (data.length - 1 - index) % step === 0

  return (
    // Layar sempit: grafik tetap terbaca dan bisa digeser ke samping, bukan diperkecil.
    <div className="grafik-wadah">
      <svg className="grafik" role="img" aria-label={label} viewBox={`0 0 ${W} ${H}`} width="100%">
        {ticks.map((tick) => (
          <g key={tick}>
            <line className="grafik-garis" x1={LEFT} x2={W - RIGHT} y1={y(tick)} y2={y(tick)} />
            <text x={LEFT - 6} y={y(tick)} dy="0.32em" textAnchor="end">{tick}</text>
          </g>
        ))}
        {data.map((bucket, index) => (
          <g key={bucket.key}>
            <rect x={LEFT + slot * (index + 0.2)} y={y(bucket.count)} width={slot * 0.6} height={TOP + plot - y(bucket.count)} rx={2}>
              <title>{`${bucket.label}: ${bucket.count}`}</title>
            </rect>
            {labelled(index) && <text x={LEFT + slot * (index + 0.5)} y={H - 8} textAnchor="middle">{bucket.label}</text>}
          </g>
        ))}
      </svg>
    </div>
  )
}
