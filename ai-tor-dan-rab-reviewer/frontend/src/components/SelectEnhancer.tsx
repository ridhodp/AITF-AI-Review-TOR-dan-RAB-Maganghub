import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

/**
 * Penghias global untuk semua `<select>`: daftar pilihan bawaan browser diganti panel
 * bergaya aplikasi saat dropdown diklik dengan mouse. Dipasang sekali di akar aplikasi.
 *
 * Elemen `<select>` asli tetap dipakai dan tetap memegang fokus. Memilih di panel mengganti
 * `selectedIndex` lalu mengirim event `change`, jadi halaman, react-hook-form, validasi
 * `required`, dan tes tidak tahu ada panel. Keyboard saat panel tertutup dan perangkat sentuh
 * tetap memakai pemilih bawaan, yang paling aksesibel di sana.
 */

type Item =
  | { kind: 'group'; label: string }
  | { kind: 'option'; index: number; label: string; disabled: boolean }

type Open = { select: HTMLSelectElement; items: Item[]; container: HTMLElement }

const PANEL_GAP = 4
const PANEL_MAX_HEIGHT = 288 // 18rem; tinggi sebenarnya dibatasi CSS

function readItems(select: HTMLSelectElement): Item[] {
  const items: Item[] = []
  const add = (option: HTMLOptionElement, groupDisabled = false) => {
    if (option.hidden) return
    items.push({ kind: 'option', index: option.index, label: option.label || option.text, disabled: option.disabled || groupDisabled })
  }
  for (const child of Array.from(select.children)) {
    if (child instanceof HTMLOptGroupElement) {
      items.push({ kind: 'group', label: child.label })
      for (const option of Array.from(child.children)) {
        if (option instanceof HTMLOptionElement) add(option, child.disabled)
      }
    } else if (child instanceof HTMLOptionElement) {
      add(child)
    }
  }
  return items
}

function isEnhanceable(target: EventTarget | null): target is HTMLSelectElement {
  if (!(target instanceof HTMLSelectElement)) return false
  if (target.disabled || target.multiple || target.size > 1) return false
  // Pemilih bawaan di layar sentuh lebih nyaman daripada panel kecil.
  return !window.matchMedia?.('(pointer: coarse)').matches
}

function step(items: Item[], from: number, direction: 1 | -1): number {
  for (let at = from + direction; at >= 0 && at < items.length; at += direction) {
    const item = items[at]
    if (item.kind === 'option' && !item.disabled) return at
  }
  return from
}

function edge(items: Item[], direction: 1 | -1): number {
  return step(items, direction === 1 ? -1 : items.length, direction)
}

export default function SelectEnhancer() {
  const [open, setOpen] = useState<Open | null>(null)
  const [active, setActive] = useState(-1)
  const panelRef = useRef<HTMLDivElement>(null)
  const openRef = useRef(open)
  const activeRef = useRef(active)
  useLayoutEffect(() => {
    openRef.current = open
    activeRef.current = active
  })

  const close = useCallback(() => setOpen(null), [])

  const choose = useCallback((select: HTMLSelectElement, item: Item | undefined) => {
    if (!item || item.kind !== 'option' || item.disabled) return
    setOpen(null)
    if (select.selectedIndex === item.index) return
    select.selectedIndex = item.index
    // React dan react-hook-form mendengarkan event ini, sama seperti pilihan lewat daftar bawaan.
    select.dispatchEvent(new Event('input', { bubbles: true }))
    select.dispatchEvent(new Event('change', { bubbles: true }))
  }, [])

  // Klik mouse pada <select> membuka panel, bukan daftar bawaan.
  useEffect(() => {
    const onMouseDown = (event: MouseEvent) => {
      const current = openRef.current
      if (current && panelRef.current?.contains(event.target as Node)) return
      if (event.button !== 0 || !isEnhanceable(event.target)) {
        if (current) setOpen(null)
        return
      }
      const select = event.target
      event.preventDefault()
      select.focus()
      if (current?.select === select) {
        setOpen(null)
        return
      }
      const items = readItems(select)
      const selected = items.findIndex((item) => item.kind === 'option' && item.index === select.selectedIndex)
      const next = {
        select,
        items,
        // Dialog modal membuat isi di luarnya tidak bisa diklik, jadi panel ditaruh di dalamnya.
        container: select.closest('dialog') ?? document.body,
      }
      openRef.current = next
      setOpen(next)
      setActive(selected >= 0 ? selected : edge(items, 1))
    }
    document.addEventListener('mousedown', onMouseDown, true)
    return () => document.removeEventListener('mousedown', onMouseDown, true)
  }, [])

  // Selama panel terbuka: keyboard menggerakkan sorotan, dan panel tertutup bila halaman bergeser.
  useEffect(() => {
    if (!open) return
    const onKeyDown = (event: KeyboardEvent) => {
      const current = openRef.current
      if (!current || event.target !== current.select) return
      const { items } = current
      const active = activeRef.current
      const moves: Record<string, () => number> = {
        ArrowDown: () => step(items, active, 1),
        ArrowUp: () => step(items, active, -1),
        Home: () => edge(items, 1),
        End: () => edge(items, -1),
      }
      if (event.key in moves) {
        event.preventDefault()
        const next = moves[event.key]()
        activeRef.current = next
        setActive(next)
      } else if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault()
        choose(current.select, items[active])
      } else if (event.key === 'Escape') {
        // Esc hanya menutup panel, bukan dialog tempat dropdown berada.
        event.preventDefault()
        event.stopPropagation()
        setOpen(null)
      } else if (event.key === 'Tab') {
        setOpen(null)
      }
    }
    const onScroll = (event: Event) => {
      if (!panelRef.current?.contains(event.target as Node)) setOpen(null)
    }
    document.addEventListener('keydown', onKeyDown, true)
    window.addEventListener('scroll', onScroll, true)
    window.addEventListener('resize', close)
    open.select.setAttribute('aria-expanded', 'true')
    return () => {
      document.removeEventListener('keydown', onKeyDown, true)
      window.removeEventListener('scroll', onScroll, true)
      window.removeEventListener('resize', close)
      open.select.removeAttribute('aria-expanded')
    }
  }, [open, choose, close])

  // Posisi: di bawah dropdown, atau di atasnya bila ruang di bawah tidak cukup.
  useLayoutEffect(() => {
    const panel = panelRef.current
    if (!open || !panel) return
    const box = open.select.getBoundingClientRect()
    const below = window.innerHeight - box.bottom - PANEL_GAP
    const above = box.top - PANEL_GAP
    const upward = below < Math.min(panel.scrollHeight, PANEL_MAX_HEIGHT) && above > below
    panel.style.left = `${box.left}px`
    panel.style.minWidth = `${box.width}px`
    panel.style.maxWidth = `${Math.max(box.width, window.innerWidth - box.left - 16)}px`
    panel.style.top = upward ? '' : `${box.bottom + PANEL_GAP}px`
    panel.style.bottom = upward ? `${window.innerHeight - box.top + PANEL_GAP}px` : ''
    panel.style.maxHeight = `${Math.max(120, Math.min(PANEL_MAX_HEIGHT, upward ? above : below))}px`
  }, [open])

  // Pilihan yang disorot selalu terlihat saat bergerak dengan keyboard.
  useEffect(() => {
    panelRef.current?.querySelector('[data-aktif]')?.scrollIntoView?.({ block: 'nearest' })
  }, [active, open])

  if (!open) return null
  const selectedIndex = open.select.selectedIndex
  const name = open.select.labels?.[0]?.textContent?.trim() || open.select.getAttribute('aria-label') || undefined

  return createPortal(
    <div
      ref={panelRef} className="pilihan-panel" role="listbox" aria-label={name}
      // Klik pada pilihan atau judul grup tidak memindahkan fokus dari <select>. Klik pada panel
      // itu sendiri (scrollbar) dibiarkan, agar scrollbar tetap bisa digeser.
      onMouseDown={(event) => { if (event.target !== event.currentTarget) event.preventDefault() }}
    >
      {open.items.map((item, at) =>
        item.kind === 'group' ? (
          <div key={`g${at}`} className="pilihan-grup" role="presentation">{item.label}</div>
        ) : (
          <div
            key={`o${item.index}`}
            role="option"
            aria-selected={item.index === selectedIndex}
            aria-disabled={item.disabled || undefined}
            data-aktif={at === active ? '' : undefined}
            onMouseEnter={() => { if (!item.disabled) setActive(at) }}
            onClick={() => choose(open.select, item)}
          >
            <span>{item.label || ' '}</span>
            {item.index === selectedIndex && (
              <svg className="pilihan-centang" viewBox="0 0 16 16" aria-hidden="true">
                <path d="M3.5 8.5l3 3 6-7" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            )}
          </div>
        ),
      )}
    </div>,
    open.container,
  )
}
