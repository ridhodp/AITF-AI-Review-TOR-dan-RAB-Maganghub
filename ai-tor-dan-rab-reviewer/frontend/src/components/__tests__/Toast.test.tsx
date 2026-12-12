import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import Toast, { TOAST_EXIT_MS } from '../Toast'

describe('Toast', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  it('announces the message, slides away after the duration, then closes', () => {
    const onClose = vi.fn()
    render(<Toast message="3 perubahan dipulihkan" onClose={onClose} duration={4000} />)

    const toast = screen.getByRole('status')
    expect(toast).toHaveTextContent('3 perubahan dipulihkan')
    act(() => vi.advanceTimersByTime(3999))
    expect(toast).not.toHaveClass('toast-keluar')
    act(() => vi.advanceTimersByTime(1))
    expect(toast).toHaveClass('toast-keluar')
    // Masih terlihat selama animasi keluar berjalan.
    act(() => vi.advanceTimersByTime(TOAST_EXIT_MS - 1))
    expect(onClose).not.toHaveBeenCalled()
    act(() => vi.advanceTimersByTime(1))
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('slides away and closes when closed by hand', () => {
    const onClose = vi.fn()
    render(<Toast message="Tersimpan" onClose={onClose} />)

    fireEvent.click(screen.getByRole('button', { name: 'Tutup pemberitahuan' }))

    expect(screen.getByRole('status')).toHaveClass('toast-keluar')
    act(() => vi.advanceTimersByTime(TOAST_EXIT_MS))
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('does not close itself later once it is gone, even mid-slide', () => {
    const onClose = vi.fn()
    const view = render(<Toast message="x" onClose={onClose} duration={4000} />)
    fireEvent.click(screen.getByRole('button', { name: 'Tutup pemberitahuan' }))

    view.unmount()
    act(() => vi.advanceTimersByTime(5000))

    expect(onClose).not.toHaveBeenCalled()
  })

  it('keeps counting when the parent renders again with a new close function', () => {
    const first = vi.fn()
    const second = vi.fn()
    const view = render(<Toast message="x" onClose={first} duration={4000} />)
    act(() => vi.advanceTimersByTime(3000))

    view.rerender(<Toast message="x" onClose={second} duration={4000} />)
    act(() => vi.advanceTimersByTime(1000))
    act(() => vi.advanceTimersByTime(TOAST_EXIT_MS))

    expect(first).not.toHaveBeenCalled()
    expect(second).toHaveBeenCalledTimes(1)
  })
})

describe('Toast stacking', () => {
  it('puts several notices in one area at the top, one under the other, so none hides another', () => {
    render(<><Toast message="3 perubahan dipulihkan" onClose={() => {}} /><Toast message="Item gagal wajib dinilai" onClose={() => {}} /></>)

    const [first, second] = screen.getAllByRole('status')
    expect(first.parentElement).toHaveClass('toast-area')
    expect(second.parentElement).toBe(first.parentElement)
    expect([first, second].map((toast) => toast.textContent?.replace('×', ''))).toEqual(['3 perubahan dipulihkan', 'Item gagal wajib dinilai'])
  })
})
