import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import DataTable from '../DataTable'
import { pageNumbers } from '../../api/paging'
import Pagination from '../Pagination'

type Row = { id: string; name: string; size: number | null }
const rows: Row[] = [
  { id: 'a', name: 'Bravo', size: 2 },
  { id: 'b', name: 'alfa', size: null },
  { id: 'c', name: 'Charlie', size: 10 },
]

function table(offset = 0) {
  return render(
    <DataTable
      numbered offset={offset} rows={rows} rowKey={(row) => row.id}
      columns={[
        { id: 'name', header: 'Nama', sortValue: (row) => row.name, cell: (row) => row.name },
        { id: 'size', header: 'Ukuran', sortValue: (row) => row.size, cell: (row) => row.size ?? '–' },
        { id: 'aksi', header: 'Aksi', cell: () => 'x' },
      ]}
    />,
  )
}

const names = () => screen.getAllByRole('row').slice(1).map((row) => within(row).getAllByRole('cell')[1].textContent)

describe('DataTable', () => {
  it('numbers rows from the page offset', () => {
    table(20)
    expect(screen.getAllByRole('row').slice(1).map((row) => within(row).getAllByRole('cell')[0].textContent)).toEqual(['21', '22', '23'])
  })

  it('sorts up, then down, then back to the original order', async () => {
    const user = userEvent.setup()
    table()
    const header = screen.getByRole('button', { name: 'Nama' })

    await user.click(header)
    expect(names()).toEqual(['alfa', 'Bravo', 'Charlie'])
    expect(screen.getByRole('columnheader', { name: 'Nama' })).toHaveAttribute('aria-sort', 'ascending')
    await user.click(header)
    expect(names()).toEqual(['Charlie', 'Bravo', 'alfa'])
    await user.click(header)
    expect(names()).toEqual(['Bravo', 'alfa', 'Charlie'])
  })

  it('sorts numbers as numbers and keeps empty values last in both directions', async () => {
    const user = userEvent.setup()
    table()
    await user.click(screen.getByRole('button', { name: 'Ukuran' }))
    expect(names()).toEqual(['Bravo', 'Charlie', 'alfa'])
    await user.click(screen.getByRole('button', { name: 'Ukuran' }))
    expect(names()).toEqual(['Charlie', 'Bravo', 'alfa'])
  })

  it('does not offer sorting on a column without a sort value', () => {
    table()
    expect(screen.queryByRole('button', { name: 'Aksi' })).not.toBeInTheDocument()
  })
})

describe('Pagination', () => {
  it('lists the first, last and nearby pages with gaps', () => {
    expect(pageNumbers(1, 1)).toEqual([1])
    expect(pageNumbers(5, 10)).toEqual([1, '…', 4, 5, 6, '…', 10])
    expect(pageNumbers(2, 4)).toEqual([1, 2, 3, 4])
  })

  it('jumps to a page number and changes the page size', async () => {
    const onChange = vi.fn()
    const onPageSize = vi.fn()
    const user = userEvent.setup()
    render(<Pagination offset={0} shown={10} total={45} pageSize={10} onChange={onChange} onPageSize={onPageSize} />)

    expect(screen.getByRole('button', { name: 'Halaman 1' })).toHaveAttribute('aria-current', 'page')
    expect(screen.getByText('1–10 dari 45')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Halaman 5' }))
    expect(onChange).toHaveBeenCalledWith(40)
    await user.selectOptions(screen.getByLabelText('Baris per halaman'), '50')
    expect(onPageSize).toHaveBeenCalledWith(50)
  })

  it('falls back to previous and next without a total', async () => {
    const onChange = vi.fn()
    const user = userEvent.setup()
    render(<Pagination offset={50} shown={50} total={null} onChange={onChange} />)

    expect(screen.queryByRole('button', { name: /^Halaman \d/ })).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Berikutnya' }))
    expect(onChange).toHaveBeenCalledWith(100)
  })
})
