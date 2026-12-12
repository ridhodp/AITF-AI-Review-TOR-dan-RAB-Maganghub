import { describe, expect, it } from 'vitest'
import { parseCsv, toCsv } from '../csv'

describe('CSV helpers', () => {
  it('reads quoted cells, a byte-order mark and Windows line ends', () => {
    expect(parseCsv(String.fromCharCode(0xfeff) + 'a,b\r\n"x, y","say ""hi"""\r\n')).toEqual([['a', 'b'], ['x, y', 'say "hi"']])
  })

  it('writes cells that need quotes and reads them back', () => {
    const rows = [['kode', 'uraian'], ['1.1', 'Honorarium, narasumber "utama"']]
    expect(parseCsv(toCsv(rows))).toEqual(rows)
  })
})
