import { PAGE, PAGE_SIZES, pageNumbers } from '../api/paging'

type Props = {
  offset: number
  /** Jumlah baris di halaman ini. */
  shown: number
  total: number | null
  pageSize?: number
  onChange: (offset: number) => void
  /** Bila ada, pilihan "Baris per halaman" tampil. */
  onPageSize?: (size: number) => void
}

/** Paginasi bernomor ala AIREN; tanpa total dari backend, hanya Sebelumnya/Berikutnya. */
export default function Pagination({ offset, shown, total, pageSize = PAGE, onChange, onPageSize }: Props) {
  if (!shown && !offset) return null
  const current = Math.floor(offset / pageSize) + 1
  const count = total !== null ? Math.max(1, Math.ceil(total / pageSize)) : null
  const last = count !== null ? current >= count : shown < pageSize
  const go = (page: number) => onChange((page - 1) * pageSize)

  return (
    <nav className="paginasi" aria-label="Halaman">
      <div className="paginasi-nomor">
        <button type="button" className="button" disabled={current === 1} onClick={() => go(current - 1)}>Sebelumnya</button>
        {count !== null && count > 1 && pageNumbers(current, count).map((page, index) => (page === '…'
          ? <span key={`jeda-${index}`} className="redup" aria-hidden="true">…</span>
          : (
            <button
              key={page} type="button" className={page === current ? 'button button-primary' : 'button'}
              aria-current={page === current ? 'page' : undefined} aria-label={`Halaman ${page}`} onClick={() => go(page)}
            >{page}</button>
          )))}
        <button type="button" className="button" disabled={last} onClick={() => go(current + 1)}>Berikutnya</button>
      </div>
      <span className="redup">{shown ? `${offset + 1}–${offset + shown}` : '0'}{total !== null ? ` dari ${total}` : ''}</span>
      {onPageSize && (
        <label className="paginasi-ukuran">
          Baris per halaman
          <select value={pageSize} onChange={(event) => onPageSize(Number(event.target.value))}>
            {PAGE_SIZES.map((size) => <option key={size} value={size}>{size}</option>)}
          </select>
        </label>
      )}
    </nav>
  )
}
