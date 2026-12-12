import { Fragment, useState, type ReactNode } from 'react'
import TableScroll from './TableScroll'

export type Column<T> = {
  id: string
  header: ReactNode
  cell: (row: T) => ReactNode
  /** Nilai urut; kolom tanpa ini tidak bisa diurutkan. */
  sortValue?: (row: T) => string | number | null | undefined
  className?: string
}

type Props<T> = {
  columns: Column<T>[]
  rows: T[]
  rowKey: (row: T) => string
  /** Kolom "No" di depan; nomor dimulai dari `offset + 1` agar bersambung antarhalaman. */
  numbered?: boolean
  offset?: number
  rowClassName?: (row: T) => string | undefined
  rowDetail?: (row: T) => ReactNode
  /** Kelas tambahan untuk tabel, mis. 	abel-lebar untuk tabel dengan banyak kolom. */
  className?: string
}

type Sort = { id: string; dir: 'asc' | 'desc' }
type Value = string | number | null | undefined

const collator = new Intl.Collator('id', { numeric: true, sensitivity: 'base' })
const isEmpty = (value: Value) => value === null || value === undefined || value === ''

/** Nilai kosong selalu di belakang, apa pun arah urutnya. */
function compare(a: Value, b: Value, dir: Sort['dir']): number {
  if (isEmpty(a) || isEmpty(b)) return isEmpty(a) === isEmpty(b) ? 0 : isEmpty(a) ? 1 : -1
  const result = typeof a === 'number' && typeof b === 'number' ? a - b : collator.compare(String(a), String(b))
  return dir === 'asc' ? result : -result
}

/**
 * Tabel daftar bersama (pola AIREN): kepala kolom bisa diurutkan, baris bernomor.
 * Pengurutan berlaku pada baris yang sedang tampil, karena backend belum menerima parameter urut.
 */
export default function DataTable<T>({ columns, rows, rowKey, numbered = false, offset = 0, rowClassName, rowDetail, className }: Props<T>) {
  const [sort, setSort] = useState<Sort | null>(null)
  const sortValue = sort && columns.find((item) => item.id === sort.id)?.sortValue
  const shown = sort && sortValue ? [...rows].sort((a, b) => compare(sortValue(a), sortValue(b), sort.dir)) : rows

  /** Klik pertama naik, kedua turun, ketiga kembali ke urutan asal. */
  function toggle(id: string) {
    setSort((current) => (current?.id !== id ? { id, dir: 'asc' } : current.dir === 'asc' ? { id, dir: 'desc' } : null))
  }

  return (
    <TableScroll>
      <table className={`table tabel-data${className ? ` ${className}` : ''}`}>
        <thead>
          <tr>
            {numbered && <th className="kolom-no">No</th>}
            {columns.map((item) => {
              const active = sort?.id === item.id
              const direction = active ? (sort.dir === 'asc' ? 'ascending' : 'descending') : item.sortValue ? 'none' : undefined
              return (
                <th key={item.id} aria-sort={direction} className={item.className}>
                  {item.sortValue ? (
                    <button type="button" className="urut" onClick={() => toggle(item.id)}>{item.header}</button>
                  ) : item.header}
                </th>
              )
            })}
          </tr>
        </thead>
        <tbody>
          {shown.map((row, index) => {
            const detail = rowDetail?.(row)
            return (
              <Fragment key={rowKey(row)}>
                <tr className={rowClassName?.(row)}>
                  {numbered && <td className="kolom-no redup">{offset + index + 1}</td>}
                  {columns.map((item) => <td key={item.id} className={item.className}>{item.cell(row)}</td>)}
                </tr>
                {detail && <tr><td colSpan={columns.length + Number(numbered)}>{detail}</td></tr>}
              </Fragment>
            )
          })}
        </tbody>
      </table>
    </TableScroll>
  )
}
