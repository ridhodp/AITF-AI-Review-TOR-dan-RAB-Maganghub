import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import type { UnitRef } from '../api/masterData'
import { listUnits, UNITS_KEY } from '../api/units'
import IconButton from './IconButton'
import UnitSelect from './UnitSelect'

const blank: UnitRef = { unit_eselon1_code: '', unit_eselon2_code: '' }
const same = (a: UnitRef, b: UnitRef) => a.unit_eselon1_code === b.unit_eselon1_code && a.unit_eselon2_code === b.unit_eselon2_code
const filled = (ref: UnitRef) => !!(ref.unit_eselon1_code && ref.unit_eselon2_code)
/** Kotak yang sama dengan kotak di atasnya; tidak ikut dikirim. */
const repeats = (boxes: UnitRef[], index: number) => filled(boxes[index]) && boxes.slice(0, index).some((other) => same(other, boxes[index]))

/**
 * Satu atau lebih satuan kerja pelaksana, masing-masing satu kotak Eselon I + Eselon II. "+ Tambahkan …" menambah kotak
 * baru di bawahnya setelah semua kotak terisi. Tempat sampah mengeluarkan kotaknya; untuk kotak satu-satunya,
 * mengosongkannya (abu-abu selama masih kosong). Nilainya pasangan kode yang terisi, tanpa kembar.
 */
export default function UnitMultiSelect({ value, onChange }: { value: UnitRef[]; onChange: (value: UnitRef[]) => void }) {
  const units = useQuery({ queryKey: UNITS_KEY, queryFn: listUnits })
  const [boxes, setBoxes] = useState<UnitRef[]>(() => (value.length ? value : [blank]))

  // Selalu ada minimal satu kotak: kotak satu-satunya dikosongkan, bukan dikeluarkan.
  function update(next: UnitRef[]) {
    setBoxes(next)
    onChange(next.filter((ref, index) => filled(ref) && !repeats(next, index)))
  }

  if (units.isSuccess && !units.data.some((unit) => unit.eselon2.length)) {
    return <p className="pesan-error" role="alert">Belum ada satuan kerja. ROCAN perlu menambahkannya di menu Satuan kerja.</p>
  }

  const complete = boxes.every((ref, index) => filled(ref) && !repeats(boxes, index))
  return (
    <fieldset className="field">
      <legend>Satuan kerja pelaksana</legend>
      <p className="redup">Pilih satu atau beberapa satuan kerja yang melaksanakan RO ini.</p>
      {boxes.map((ref, index) => {
        const only = boxes.length === 1
        const empty = !ref.unit_eselon1_code && !ref.unit_eselon2_code
        return (
          // Kunci per posisi: kotak tidak berpindah tempat; yang dikeluarkan hilang dan sisanya naik.
          <div key={index} className="kotak-pelaksana" role="group" aria-label={`Satuan kerja pelaksana ${index + 1}`}>
            <div className="kotak-pelaksana-isi">
              <UnitSelect required={false} eselon1={ref.unit_eselon1_code} eselon2={ref.unit_eselon2_code}
                onChange={(eselon1, eselon2) => update(boxes.map((box, at) => (at === index
                  ? { unit_eselon1_code: eselon1, unit_eselon2_code: eselon2 } : box)))} />
              {repeats(boxes, index) && <p className="pesan-error">Satuan kerja ini sudah dipilih di atas.</p>}
            </div>
            <IconButton
              icon="hapus" danger disabled={only && empty}
              label={only ? `Kosongkan satuan kerja pelaksana ${index + 1}` : `Keluarkan satuan kerja pelaksana ${index + 1}`}
              onClick={() => update(only ? [blank] : boxes.filter((_, at) => at !== index))}
            />
          </div>
        )
      })}
      {/* Muncul setelah semua kotak terisi, agar tidak terbaca sebagai "buat satuan kerja baru". */}
      {complete && (
        <button type="button" className="button-polos tambah-pelaksana" onClick={() => setBoxes([...boxes, blank])}>
          + Tambahkan satuan kerja pelaksana untuk RO ini
        </button>
      )}
    </fieldset>
  )
}
