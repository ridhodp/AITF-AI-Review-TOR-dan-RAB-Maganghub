import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import FileUploader from '../FileUploader'

function pdf(name = 'tor.pdf', sizeMb = 1) {
  const file = new File(['%PDF-'], name, { type: 'application/pdf' })
  Object.defineProperty(file, 'size', { value: sizeMb * 1024 * 1024 })
  return file
}

async function choose(file: File, accept = '.pdf', maxSizeMb = 20) {
  const onChange = vi.fn()
  render(<FileUploader label="PDF TOR" accept={accept} maxSizeMb={maxSizeMb} file={null} onChange={onChange} />)
  // applyAccept: false meniru pengguna yang memilih "Semua berkas" di dialog.
  await userEvent.setup({ applyAccept: false }).upload(screen.getByLabelText('PDF TOR'), file)
  return onChange
}

describe('FileUploader', () => {
  it('accepts a PDF within the limit', async () => {
    const file = pdf()
    const onChange = await choose(file)
    expect(onChange).toHaveBeenCalledWith(file)
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('says why a file of the wrong type was rejected', async () => {
    const onChange = await choose(new File(['x'], 'a.docx', { type: 'application/msword' }))
    expect(screen.getByRole('alert')).toHaveTextContent('File harus berformat PDF')
    expect(onChange).toHaveBeenCalledWith(null)
  })

  it('says why a file over the limit was rejected', async () => {
    const onChange = await choose(pdf('besar.pdf', 21))
    expect(screen.getByRole('alert')).toHaveTextContent('Ukuran file melebihi 20 MB')
    expect(onChange).toHaveBeenCalledWith(null)
  })

  it('accepts every type listed in accept', async () => {
    const file = new File(['PK'], 'Tabel.XLSX')
    const onChange = await choose(file, '.pdf,.docx,.xlsx', 100)
    expect(onChange).toHaveBeenCalledWith(file)
  })

  it('names all allowed types when several are accepted', async () => {
    await choose(new File(['x'], 'a.txt'), '.pdf,.docx,.xlsx', 100)
    expect(screen.getByRole('alert')).toHaveTextContent('File harus berformat PDF, DOCX, atau XLSX')
  })

  it('accepts a file dropped on the field, with the same checks', () => {
    const onChange = vi.fn()
    const { container } = render(<FileUploader label="PDF TOR" maxSizeMb={20} file={null} onChange={onChange} />)
    const zone = container.querySelector('.unggah-zona')!
    const file = pdf()

    fireEvent.dragOver(zone, { dataTransfer: { files: [file] } })
    expect(zone).toHaveClass('unggah-zona-aktif')
    fireEvent.drop(zone, { dataTransfer: { files: [file] } })

    expect(onChange).toHaveBeenCalledWith(file)
    expect(zone).not.toHaveClass('unggah-zona-aktif')
  })

  it('rejects several dropped files at once', () => {
    const onChange = vi.fn()
    const { container } = render(<FileUploader label="PDF TOR" maxSizeMb={20} file={null} onChange={onChange} />)
    fireEvent.drop(container.querySelector('.unggah-zona')!, { dataTransfer: { files: [pdf(), pdf('rab.pdf')] } })
    expect(screen.getByRole('alert')).toHaveTextContent('Lepaskan satu berkas saja')
    expect(onChange).toHaveBeenCalledWith(null)
  })
})
