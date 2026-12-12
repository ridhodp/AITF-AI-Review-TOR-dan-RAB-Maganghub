import { ALL_YEARS, useFiscalYear } from '../hooks/useFiscalYear'

/** Pemilih tahun anggaran di bilah atas, dengan "Semua tahun"; tidak tampil bila belum ada tahun. */
export default function YearSelect() {
  const { year, all, options, hidden, upcoming, setYear } = useFiscalYear()
  if (!options.length || (year === undefined && !all)) return null
  return (
    <label className="pilih-tahun">
      Tahun anggaran
      <select
        value={all ? ALL_YEARS : year}
        onChange={(event) => setYear(event.target.value === ALL_YEARS ? ALL_YEARS : Number(event.target.value))}
      >
        <option value={ALL_YEARS}>Semua tahun</option>
        {options.map((option) => (
          <option key={option} value={option}>{option === upcoming ? `${option} (belum ada data)` : hidden.has(option) ? `${option} (belum aktif)` : option}</option>
        ))}
      </select>
    </label>
  )
}
