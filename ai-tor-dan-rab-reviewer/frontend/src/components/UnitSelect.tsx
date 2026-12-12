import { useQuery } from '@tanstack/react-query'
import { useId } from 'react'
import { errorMessage } from '../api/errors'
import { formatEselon2Code, listUnits, UNITS_KEY } from '../api/units'

/** Unit kerja (Eselon I), lalu satuan kerja (Eselon II) di bawahnya, dari daftar yang dikelola ROCAN. Nilainya kode. */
export default function UnitSelect({ eselon1, eselon2, onChange, required = true }: {
  eselon1: string
  eselon2: string
  onChange: (eselon1: string, eselon2: string) => void
  required?: boolean
}) {
  const units = useQuery({ queryKey: UNITS_KEY, queryFn: listUnits })
  const id = useId() // beberapa pasangan bisa tampil di satu form (satuan kerja pelaksana RO)
  const children = units.data?.find((unit) => unit.code === eselon1)?.eselon2 ?? []

  if (units.isError) return <p className="pesan-error" role="alert">Daftar satuan kerja tidak bisa dimuat. {errorMessage(units.error)}</p>
  if (units.isSuccess && !units.data.length) {
    return <p className="pesan-error" role="alert">Belum ada satuan kerja. ROCAN perlu menambahkannya di menu Satuan kerja.</p>
  }

  return (
    <div className="dua-kolom">
      <div className="field">
        <label htmlFor={`${id}-eselon1`}>Unit kerja (Eselon I)</label>
        <select id={`${id}-eselon1`} required={required} value={eselon1} onChange={(event) => onChange(event.target.value, '')}>
          <option value="" disabled>{units.isPending ? 'Memuat…' : 'Pilih unit kerja'}</option>
          {units.data?.map((unit) => <option key={unit.id} value={unit.code}>{unit.code} — {unit.name}</option>)}
        </select>
      </div>
      <div className="field">
        <label htmlFor={`${id}-eselon2`}>Satuan kerja (Eselon II)</label>
        <select id={`${id}-eselon2`} required={required} disabled={!eselon1 || (!required && !children.length)} value={eselon2} onChange={(event) => onChange(eselon1, event.target.value)}>
          <option value="" disabled>{eselon1 && !children.length ? 'Belum ada satuan kerja' : 'Pilih satuan kerja'}</option>
          {children.map((unit) => <option key={unit.id} value={unit.code}>{formatEselon2Code(eselon1, unit.code)} — {unit.name}</option>)}
        </select>
      </div>
    </div>
  )
}
