import { fireEvent, render, screen, within } from '@testing-library/react'
import { useState } from 'react'
import { useForm, useWatch } from 'react-hook-form'
import { afterEach, describe, expect, it, vi } from 'vitest'
import Panel from '../Panel'
import SelectEnhancer from '../SelectEnhancer'

function Controlled({ onPick = () => {} }: { onPick?: (value: string) => void }) {
  const [value, setValue] = useState('2027')
  return (
    <div className="field">
      <label htmlFor="tahun">Tahun anggaran</label>
      <select id="tahun" value={value} onChange={(event) => { setValue(event.target.value); onPick(event.target.value) }}>
        <option value="" disabled>Pilih tahun</option>
        <option value="2027">2027</option>
        <option value="2026">2026</option>
        <option value="2025" disabled>2025 (ditutup)</option>
      </select>
    </div>
  )
}

function open(name = 'Tahun anggaran') {
  const select = screen.getByLabelText(name)
  fireEvent.mouseDown(select)
  return { select, list: screen.getByRole('listbox', { name }) }
}

afterEach(() => vi.unstubAllGlobals())

describe('SelectEnhancer', () => {
  it('opens a styled list instead of the native one and marks the current choice', () => {
    render(<><SelectEnhancer /><Controlled /></>)
    const select = screen.getByLabelText('Tahun anggaran')

    const mouseDown = fireEvent.mouseDown(select)
    const list = screen.getByRole('listbox', { name: 'Tahun anggaran' })

    expect(mouseDown).toBe(false) // daftar bawaan dicegah
    expect(select).toHaveAttribute('aria-expanded', 'true')
    expect(within(list).getAllByRole('option').map((o) => o.textContent)).toEqual(['Pilih tahun', '2027', '2026', '2025 (ditutup)'])
    expect(within(list).getByRole('option', { name: '2027' })).toHaveAttribute('aria-selected', 'true')
  })

  it('choosing an option updates a controlled select through its onChange and closes the list', () => {
    const onPick = vi.fn()
    render(<><SelectEnhancer /><Controlled onPick={onPick} /></>)
    const { select, list } = open()

    fireEvent.click(within(list).getByRole('option', { name: '2026' }))

    expect(onPick).toHaveBeenCalledWith('2026')
    expect(select).toHaveValue('2026')
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
    expect(select).not.toHaveAttribute('aria-expanded')
  })

  it('works with react-hook-form register', () => {
    function Form() {
      const { register, control } = useForm({ defaultValues: { peran: 'satker' } })
      const peran = useWatch({ control, name: 'peran' })
      return (
        <>
          <label htmlFor="peran">Peran</label>
          <select id="peran" {...register('peran')}>
            <option value="satker">Satker</option>
            <option value="rocan">ROCAN</option>
          </select>
          <output aria-label="nilai form">{peran}</output>
        </>
      )
    }
    render(<><SelectEnhancer /><Form /></>)
    const { list } = open('Peran')

    fireEvent.click(within(list).getByRole('option', { name: 'ROCAN' }))

    expect(screen.getByLabelText('nilai form')).toHaveTextContent('rocan')
  })

  it('disabled options cannot be chosen and a disabled select does not open', () => {
    const onPick = vi.fn()
    render(<><SelectEnhancer /><Controlled onPick={onPick} /><label htmlFor="x">Kegiatan</label><select id="x" disabled><option>-</option></select></>)
    const { list } = open()

    fireEvent.click(within(list).getByRole('option', { name: '2025 (ditutup)' }))
    expect(onPick).not.toHaveBeenCalled()
    expect(screen.getByRole('listbox')).toBeInTheDocument()

    fireEvent.mouseDown(document.body)
    fireEvent.mouseDown(screen.getByLabelText('Kegiatan'))
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
  })

  it('arrow keys skip disabled options, Enter chooses, Escape closes without choosing', () => {
    const onPick = vi.fn()
    render(<><SelectEnhancer /><Controlled onPick={onPick} /></>)
    let { select } = open()

    fireEvent.keyDown(select, { key: 'ArrowDown' }) // 2027 → 2026
    fireEvent.keyDown(select, { key: 'ArrowDown' }) // 2025 nonaktif dilewati, tetap 2026
    fireEvent.keyDown(select, { key: 'Enter' })
    expect(onPick).toHaveBeenLastCalledWith('2026')

    ;({ select } = open())
    fireEvent.keyDown(select, { key: 'ArrowUp' })
    fireEvent.keyDown(select, { key: 'Escape' })
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
    expect(onPick).toHaveBeenCalledTimes(1)
  })

  it('closes on a click outside and when the same select is clicked again', () => {
    render(<><SelectEnhancer /><Controlled /></>)
    const { select } = open()

    fireEvent.mouseDown(select)
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()

    open()
    fireEvent.mouseDown(document.body)
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
  })

  it('shows optgroup labels as headings', () => {
    render(
      <><SelectEnhancer />
        <label htmlFor="dok">Dokumen</label>
        <select id="dok" defaultValue="b">
          <optgroup label="SBM / BAS"><option value="a">SBM 2026</option></optgroup>
          <optgroup label="Dokumen lain"><option value="b">RPJMN</option></optgroup>
        </select>
      </>,
    )
    const { list } = open('Dokumen')

    expect(within(list).getByText('SBM / BAS')).toHaveClass('pilihan-grup')
    expect(within(list).getAllByRole('option').map((o) => o.textContent)).toEqual(['SBM 2026', 'RPJMN'])
  })

  it('inside a modal panel the list is placed in the dialog and Escape keeps the dialog open', () => {
    const onClose = vi.fn()
    render(<><SelectEnhancer /><Panel title="Ubah akun" onClose={onClose}><Controlled /></Panel></>)
    const { select, list } = open()

    expect(list.closest('dialog')).toBe(screen.getByRole('dialog'))
    const escape = fireEvent.keyDown(select, { key: 'Escape' })
    expect(escape).toBe(false) // default (menutup dialog) dicegah
    expect(onClose).not.toHaveBeenCalled()
  })

  it('leaves the native picker on touch screens', () => {
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: query === '(pointer: coarse)' }))
    render(<><SelectEnhancer /><Controlled /></>)

    const mouseDown = fireEvent.mouseDown(screen.getByLabelText('Tahun anggaran'))

    expect(mouseDown).toBe(true)
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
  })
})
