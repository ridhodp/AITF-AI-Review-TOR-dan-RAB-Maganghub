import { describe, expect, it } from 'vitest'
import type { TableItem } from '../api/checklistItems'
import { checkCode } from '../checklistCode'

const item = (code: string | null, extra: Partial<TableItem> = {}) => ({ item_id: `id-${code}`, display_code: code, ...extra }) as TableItem
const ITEMS = [item('I.A.1', { builtin: true }), item('I.I.1'), item('II.B.0', { enabled: false }), item(null), item('  ')]

describe('checkCode', () => {
  it('says who already uses the same code, ignoring case and spaces', () => {
    expect(checkCode(' i.a.1 ', ITEMS)).toEqual({ kind: 'same', message: 'Kode I.A.1 sudah dipakai pemeriksaan bawaan. Gunakan kode lain.' })
    expect(checkCode('I.I.1', ITEMS)?.message).toBe('Kode I.I.1 sudah dipakai item lain. Gunakan kode lain.')
    expect(checkCode('II.B.0', ITEMS)?.message).toBe('Kode II.B.0 sudah dipakai item lain (nonaktif). Gunakan kode lain.')
  })

  it.each([['I.A.I', 'I.A.1'], ['i.a.l', 'I.A.1'], ['II.B.O', 'II.B.0'], ['I.I.I', 'I.I.1']])('warns that %s looks like %s', (typed, existing) => {
    const clash = checkCode(typed, ITEMS)

    expect(clash?.kind).toBe('similar')
    expect(clash?.message).toBe(`Kode ${typed} mirip dengan ${existing} yang sudah ada. Pastikan huruf dan angkanya benar (angka 1 dan 0, bukan huruf I, l, atau O).`)
  })

  it('also warns when the code already in use is the one with the letter', () => {
    expect(checkCode('II.C.1', [item('II.C.I')])?.message).toMatch(/^Kode II.C.1 mirip dengan II.C.I yang sudah ada/)
  })

  it.each(['I.L.1', 'I.A.2', 'I.A.11', 'II.C.1', 'I.A', ''])('lets %s through', (typed) => {
    expect(checkCode(typed, ITEMS)).toBeNull()  // I.L.1 dan I.I.1 berbeda huruf, bukan huruf yang tertukar dengan angka
  })

  it('does not compare an item with itself while it is being edited', () => {
    expect(checkCode('I.I.1', ITEMS, 'id-I.I.1')).toBeNull()
    expect(checkCode('I.I.I', ITEMS, 'id-I.I.1')).toBeNull()
    expect(checkCode('I.A.1', ITEMS, 'id-I.I.1')?.kind).toBe('same')
  })
})
