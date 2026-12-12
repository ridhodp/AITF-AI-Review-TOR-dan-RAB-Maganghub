import { describe, expect, it } from 'vitest'
import { compareCodes } from '../checklistOrder'

describe('compareCodes', () => {
  it('sorts by roman section, then letter, then number', () => {
    const codes = ['IV.A.1', 'II.A.1', 'I.M.10', 'III.L.1', 'I.M.2', 'I.A.1', 'II.B.2', 'I.T.1', 'IV.D.1', 'II.B.1']

    expect([...codes].sort(compareCodes)).toEqual(
      ['I.A.1', 'I.M.2', 'I.M.10', 'I.T.1', 'II.A.1', 'II.B.1', 'II.B.2', 'III.L.1', 'IV.A.1', 'IV.D.1'])
  })

  // Sama dengan pasangan di backend/tests/test_checklist_order.py.
  it.each([
    ['I.M.1', 'II.A.1'],
    ['III.Z.9', 'IV.A.1'],
    ['IV.D.1', 'IX.A.1'],
    ['I.I.1', 'I.J.1'],
    ['I.H.1', 'I.I.1'],
    ['IV.A.1', 'V.A.1'],
    ['V.A.1', 'IX.A.1'],
    ['IX.A.1', 'X.A.1'],
    [' ii.b.1 ', 'II.B.2'],
    ['IV.A.1', 'S2.1'],
    ['Z.9', ''],
    ['Z.9', null],
  ])('puts %s before %s', (smaller, larger) => {
    expect(compareCodes(smaller, larger)).toBeLessThan(0)
    expect(compareCodes(larger, smaller)).toBeGreaterThan(0)
  })

  it('treats the same code, ignoring case and spaces, as equal', () => {
    expect(compareCodes(' i.a.1 ', 'I.A.1')).toBe(0)
    expect(compareCodes(null, '')).toBe(0)
  })
})
