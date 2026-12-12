import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import TableScroll from '../TableScroll'

/** Lebar tabel dan wadahnya; jsdom tidak menghitung tata letak. */
function widths(table: number, box: number) {
  vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockImplementation(function (this: HTMLElement) {
    return this.tagName === 'TABLE' ? table : 0
  })
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockImplementation(function (this: HTMLElement) {
    return this.classList.contains('gulung') ? box : 0
  })
}

function table() {
  return render(
    <TableScroll>
      <table className="table"><thead><tr><th>Kode</th><th className="kol-aksi">Aksi</th></tr></thead><tbody><tr><td>a</td><td className="kol-aksi">b</td></tr></tbody></table>
    </TableScroll>,
  )
}

const box = () => document.querySelector<HTMLElement>('.gulung')!

describe('TableScroll', () => {
  beforeEach(() => {
    vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
  })
  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('needs no sideways bar when the table fits', () => {
    widths(800, 800)
    table()

    expect(box()).not.toHaveClass('lebar')
    expect(screen.queryByRole('region', { name: 'Gulir tabel ke samping' })).not.toBeInTheDocument()
    expect(box().style.getPropertyValue('--geser')).toBe('0px')
  })

  it('moves a wide table with its own bar and keeps the action column at the right edge', () => {
    widths(1500, 1000)
    table()
    const bar = screen.getByRole('region', { name: 'Gulir tabel ke samping' })

    expect(box()).toHaveClass('lebar')
    expect((bar.firstChild as HTMLElement).style.width).toBe('1500px')
    expect(box().style.getPropertyValue('--geser-aksi')).toBe('-500px')  // awal: Aksi digeser ke tepi kanan wadah

    bar.scrollLeft = 200
    fireEvent.scroll(bar)
    expect(box().style.getPropertyValue('--geser')).toBe('-200px')
    expect(box().style.getPropertyValue('--geser-aksi')).toBe('-300px')

    bar.scrollLeft = 900  // lebih dari sisa lebar: dibatasi 500
    fireEvent.scroll(bar)
    expect(box().style.getPropertyValue('--geser')).toBe('-500px')
    expect(box().style.getPropertyValue('--geser-aksi')).toBe('0px')
  })

  it('passes sideways touchpad and Shift+wheel movement to the bar, but not vertical scrolling', () => {
    widths(1500, 1000)
    table()
    const bar = screen.getByRole('region', { name: 'Gulir tabel ke samping' })

    const sideways = new WheelEvent('wheel', { deltaX: 120, deltaY: 10, bubbles: true, cancelable: true })
    box().dispatchEvent(sideways)
    expect(bar.scrollLeft).toBe(120)
    expect(sideways.defaultPrevented).toBe(true)

    box().dispatchEvent(new WheelEvent('wheel', { deltaY: 80, shiftKey: true, bubbles: true, cancelable: true }))
    expect(bar.scrollLeft).toBe(200)

    const down = new WheelEvent('wheel', { deltaY: 300, bubbles: true, cancelable: true })
    box().dispatchEvent(down)
    expect(bar.scrollLeft).toBe(200)
    expect(down.defaultPrevented).toBe(false)  // gulir halaman ke bawah tidak ditahan
  })

  it('leaves a wide table to the finger on touch screens', () => {
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: query !== '(pointer: fine)' }))
    widths(1500, 1000)
    table()

    expect(box()).not.toHaveClass('lebar')
    expect(screen.queryByRole('region', { name: 'Gulir tabel ke samping' })).not.toBeInTheDocument()
  })
})
