import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { describe, expect, it } from 'vitest'
import { useConfirm } from '../../hooks/useConfirm'

function Harness({ danger = true }: { danger?: boolean }) {
  const [confirmDialog, confirm] = useConfirm()
  const [answer, setAnswer] = useState('belum')
  const ask = async () => setAnswer(String(await confirm({
    title: 'Hapus dokumen?', message: <p>Tidak bisa dikembalikan.</p>, confirmLabel: 'Hapus', danger,
  })))
  return (
    <>
      <button type="button" onClick={ask}>Mulai</button>
      <output aria-label="jawaban">{answer}</output>
      {confirmDialog}
    </>
  )
}

async function start(danger?: boolean) {
  const user = userEvent.setup()
  render(<Harness danger={danger} />)
  await user.click(screen.getByRole('button', { name: 'Mulai' }))
  return { user, dialog: screen.getByRole('alertdialog', { name: 'Hapus dokumen?' }) }
}

describe('useConfirm', () => {
  it('opens a modal dialog with the message and focus on Cancel', async () => {
    const { dialog } = await start()

    expect(dialog).toHaveAttribute('open')
    expect(dialog).toHaveAccessibleDescription('Tidak bisa dikembalikan.')
    expect(screen.getByRole('button', { name: 'Batal' })).toHaveFocus()
    expect(screen.getByRole('button', { name: 'Hapus' })).toHaveClass('button-danger-solid')
  })

  it('resolves true on the action button and closes', async () => {
    const { user } = await start()
    await user.click(screen.getByRole('button', { name: 'Hapus' }))

    expect(screen.getByLabelText('jawaban')).toHaveTextContent('true')
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
  })

  it('resolves false on Cancel and on Escape', async () => {
    const { user } = await start()
    await user.click(screen.getByRole('button', { name: 'Batal' }))
    expect(screen.getByLabelText('jawaban')).toHaveTextContent('false')

    await user.click(screen.getByRole('button', { name: 'Mulai' }))
    // Esc pada <dialog> modal memicu event "cancel" (jsdom tidak menirunya dari tombol keyboard).
    fireEvent(screen.getByRole('alertdialog'), new Event('cancel', { cancelable: true }))
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
    expect(screen.getByLabelText('jawaban')).toHaveTextContent('false')
  })

  it('uses the primary style for an action that is not destructive', async () => {
    await start(false)
    expect(screen.getByRole('button', { name: 'Hapus' })).toHaveClass('button-primary')
  })
})
