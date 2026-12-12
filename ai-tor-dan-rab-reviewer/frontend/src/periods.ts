// Jumlah usulan baru per hari → kelompok per tanggal, minggu, bulan, atau tahun untuk grafik dashboard.
export type Period = 'tanggal' | 'minggu' | 'bulan' | 'tahun'

export const PERIOD_LABEL: Record<Period, string> = {
  tanggal: 'Per tanggal', minggu: 'Per minggu', bulan: 'Per bulan', tahun: 'Per tahun',
}

export type Bucket = { key: string; label: string; count: number }

const DAY = new Intl.DateTimeFormat('id-ID', { day: 'numeric', month: 'short', timeZone: 'UTC' })
const MONTH = new Intl.DateTimeFormat('id-ID', { month: 'short', year: 'numeric', timeZone: 'UTC' })

// Tanggal 'YYYY-MM-DD' diolah sebagai tengah malam UTC, agar zona waktu browser tidak ikut menggeser hari.
const parse = (date: string) => new Date(`${date}T00:00:00Z`)
const iso = (date: Date) => date.toISOString().slice(0, 10)
const addDays = (date: Date, days: number) => new Date(date.getTime() + days * 86_400_000)
const monday = (date: Date) => addDays(date, -((date.getUTCDay() + 6) % 7))

/** Tanggal hari ini menurut WIB, 'YYYY-MM-DD'. */
export function todayInJakarta(now = new Date()): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Jakarta' }).format(now)
}

function keyOf(date: Date, period: Period): string {
  if (period === 'tanggal') return iso(date)
  if (period === 'minggu') return iso(monday(date))
  return iso(date).slice(0, period === 'bulan' ? 7 : 4)
}

/** Kelompok yang tampil, dari yang terlama sampai yang memuat hari ini. */
function slots(period: Period, today: Date, firstYear: number): Omit<Bucket, 'count'>[] {
  const back = (count: number, at: (step: number) => Date, label: (date: Date) => string) =>
    Array.from({ length: count }, (_, index) => at(count - 1 - index)).map((date) => ({ key: keyOf(date, period), label: label(date) }))
  if (period === 'tanggal') return back(30, (step) => addDays(today, -step), DAY.format)
  if (period === 'minggu') return back(12, (step) => addDays(monday(today), -7 * step), DAY.format)
  if (period === 'bulan') return back(12, (step) => new Date(Date.UTC(today.getUTCFullYear(), today.getUTCMonth() - step, 1)), MONTH.format)
  const year = today.getUTCFullYear()
  return back(year - Math.min(firstYear, year) + 1, (step) => new Date(Date.UTC(year - step, 0, 1)), (date) => String(date.getUTCFullYear()))
}

/** Jumlah per kelompok, nol untuk kelompok tanpa pengajuan; hari di luar rentang diabaikan. */
export function buckets(daily: { date: string; count: number }[], period: Period, today: string): Bucket[] {
  const totals = new Map<string, number>()
  for (const { date, count } of daily) {
    const key = keyOf(parse(date), period)
    totals.set(key, (totals.get(key) ?? 0) + count)
  }
  const firstYear = Math.min(...daily.map(({ date }) => Number(date.slice(0, 4))))
  return slots(period, parse(today), firstYear).map((slot) => ({ ...slot, count: totals.get(slot.key) ?? 0 }))
}
