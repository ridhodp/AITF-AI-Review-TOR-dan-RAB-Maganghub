import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import UploadProgress from '../UploadProgress'

describe('UploadProgress', () => {
  it.each([
    [null, 'Mengunggah…'],
    [0.42, 'Mengunggah… 42%'],
    [1, 'Berkas terkirim, menunggu server…'],
  ])('reports %s as "%s"', (value, text) => {
    render(<UploadProgress value={value} />)
    expect(screen.getByRole('status')).toHaveTextContent(text)
  })

  it('fills the bar by percent', () => {
    render(<UploadProgress value={0.42} />)
    expect(screen.getByLabelText('Kemajuan unggahan')).toHaveAttribute('value', '42')
  })
})
