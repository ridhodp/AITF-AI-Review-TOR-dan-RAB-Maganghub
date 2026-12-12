import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import BarChart from '../BarChart'

describe('BarChart', () => {
  it('draws one bar per bucket, each titled with its count', () => {
    render(<BarChart label="Jumlah pengajuan" data={[
      { key: '2026-11-22', label: '22 Nov', count: 0 },
      { key: '2026-11-23', label: '23 Nov', count: 4 },
    ]} />)

    const chart = screen.getByRole('img', { name: 'Jumlah pengajuan' })
    expect(chart.querySelectorAll('rect')).toHaveLength(2)
    expect(screen.getByText('23 Nov: 4')).toBeInTheDocument()
    expect(screen.getByText('22 Nov: 0')).toBeInTheDocument()
  })

  it('labels at most about seven buckets, always including the newest', () => {
    const months = ['Des 2025', 'Jan 2026', 'Feb 2026', 'Mar 2026', 'Apr 2026', 'Mei 2026', 'Jun 2026', 'Jul 2026',
      'Agu 2026', 'Sep 2026', 'Okt 2026', 'Nov 2026']
    render(<BarChart label="Jumlah pengajuan" data={months.map((label, index) => ({ key: String(index), label, count: 1 }))} />)

    expect(screen.getByText('Nov 2026')).toBeInTheDocument()
    expect(screen.getByText('Sep 2026')).toBeInTheDocument()
    expect(screen.queryByText('Okt 2026')).not.toBeInTheDocument()
  })

  it('says so instead of drawing when every bucket is zero', () => {
    render(<BarChart label="Jumlah pengajuan" data={[{ key: '2026', label: '2026', count: 0 }]} />)

    expect(screen.getByText('Belum ada pengajuan baru pada rentang ini.')).toBeInTheDocument()
    expect(screen.queryByRole('img')).not.toBeInTheDocument()
  })
})
