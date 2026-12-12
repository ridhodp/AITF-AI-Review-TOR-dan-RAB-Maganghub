import { describe, expect, it } from 'vitest'
import { buckets, todayInJakarta } from '../periods'

const daily = [
  { date: '2026-11-16', count: 1 },
  { date: '2026-11-22', count: 2 },
  { date: '2026-11-23', count: 4 },
  { date: '2025-12-31', count: 3 },
]

describe('buckets', () => {
  it('per tanggal: last 30 days ending today, zero-filled', () => {
    const result = buckets(daily, 'tanggal', '2026-11-23')
    expect(result).toHaveLength(30)
    expect(result[0].key).toBe('2026-10-25')
    expect(result.at(-1)).toEqual({ key: '2026-11-23', label: '23 Nov', count: 4 })
    expect(result.find((b) => b.key === '2026-11-17')!.count).toBe(0)
  })

  it('per minggu: weeks start on Monday; a Sunday joins the week before', () => {
    const result = buckets(daily, 'minggu', '2026-11-23')
    expect(result).toHaveLength(12)
    expect(result.slice(-2)).toEqual([
      { key: '2026-11-16', label: '16 Nov', count: 3 },
      { key: '2026-11-23', label: '23 Nov', count: 4 },
    ])
  })

  it('per bulan: last 12 months across the year edge', () => {
    const result = buckets(daily, 'bulan', '2026-11-23')
    expect(result.map((b) => b.key)).toEqual([
      '2025-12', '2026-01', '2026-02', '2026-03', '2026-04', '2026-05',
      '2026-06', '2026-07', '2026-08', '2026-09', '2026-10', '2026-11',
    ])
    expect(result[0]).toEqual({ key: '2025-12', label: 'Des 2025', count: 3 })
    expect(result.at(-1)!.count).toBe(7)
  })

  it('per tahun: from the first year with data to this year; only this year when empty', () => {
    expect(buckets(daily, 'tahun', '2026-11-23')).toEqual([
      { key: '2025', label: '2025', count: 3 },
      { key: '2026', label: '2026', count: 7 },
    ])
    expect(buckets([], 'tahun', '2026-11-23')).toEqual([{ key: '2026', label: '2026', count: 0 }])
  })
})

describe('todayInJakarta', () => {
  it('uses the WIB date', () => {
    expect(todayInJakarta(new Date('2026-11-22T18:30:00Z'))).toBe('2026-11-23')
  })
})
