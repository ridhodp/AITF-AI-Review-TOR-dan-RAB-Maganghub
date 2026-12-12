import { describe, expect, it } from 'vitest'
import { suggestCode } from '../suggestCode'

const entry = (section: string | null, display_code: string | null) => ({ section, display_code })

describe('suggestCode', () => {
  it('raises the last number in the group', () => {
    expect(suggestCode('II', [entry('II', 'II.A.1'), entry('II', 'II.B.2')])).toBe('II.B.3')
  })

  it('skips codes that are already taken anywhere in the checklist', () => {
    expect(suggestCode('II', [entry('II', 'II.B.1'), entry('IV', 'II.B.2'), entry('IV', 'ii.b.3')])).toBe('II.B.4')
  })

  it('gives nothing for a group without a code it can continue', () => {
    expect(suggestCode('V', [entry('II', 'II.A.1')])).toBe('')
    expect(suggestCode('II', [entry('II', 'tanpa angka'), entry('II', null)])).toBe('')
    expect(suggestCode('', [])).toBe('')
  })

  it('ignores spaces around the group name and the code', () => {
    expect(suggestCode(' II ', [entry('II', ' II.A.1 ')])).toBe('II.A.2')
  })
})
