import { useMutation } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { MAX_PASSWORD, MIN_PASSWORD, changePassword } from '../api/auth'
import { errorMessage } from '../api/errors'
import PasswordField from '../components/PasswordField'
import { useAuth } from '../hooks/useAuth'
import { usePageTitle } from '../hooks/usePageTitle'

export default function ChangePasswordPage() {
  usePageTitle('Ubah kata sandi')
  const setTokens = useAuth((state) => state.setTokens)
  const [formError, setFormError] = useState('')
  const send = useMutation({
    mutationFn: ({ current, next }: { current: string; next: string }) => changePassword(current, next),
    // Sesi lama sudah dicabut di server; tab ini memakai token baru agar tetap masuk.
    onSuccess: (tokens) => setTokens(tokens),
  })

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (send.isPending) return
    const formElement = event.currentTarget
    const form = new FormData(formElement)
    const current = String(form.get('sandi-lama'))
    const next = String(form.get('sandi-baru'))
    const confirm = String(form.get('sandi-ulang'))
    send.reset()
    if (next.length < MIN_PASSWORD || next.length > MAX_PASSWORD) {
      return setFormError(`Kata sandi baru harus ${MIN_PASSWORD}–${MAX_PASSWORD} karakter.`)
    }
    if (next !== confirm) return setFormError('Ulangi kata sandi baru dengan tepat.')
    if (next === current) return setFormError('Kata sandi baru harus berbeda dari kata sandi saat ini.')
    setFormError('')
    send.mutate({ current, next }, { onSuccess: () => formElement.reset() })
  }

  return (
    <>
      <div className="kepala">
        <div>
          <h1>Ubah kata sandi</h1>
          <p>Setelah kata sandi diubah, sesi di perangkat lain akan dikeluarkan.</p>
        </div>
      </div>

      <form className="formulir formulir-penuh" onSubmit={submit}>
        <fieldset>
          <legend>Kata sandi</legend>
          <PasswordField id="sandi-lama" label="Kata sandi saat ini" autoComplete="current-password" required />
          <PasswordField
            id="sandi-baru" label="Kata sandi baru" autoComplete="new-password" required
            maxLength={MAX_PASSWORD} hint={`${MIN_PASSWORD}–${MAX_PASSWORD} karakter.`}
          />
          <PasswordField id="sandi-ulang" label="Ulangi kata sandi baru" autoComplete="new-password" required />
        </fieldset>

        {formError && <p className="pesan-error" role="alert">{formError}</p>}
        {send.isError && <p className="pesan-error" role="alert">{errorMessage(send.error)}</p>}
        {send.isSuccess && (
          <p className="pesan-ok" role="status">Kata sandi berhasil diubah. Sesi di perangkat lain telah dikeluarkan.</p>
        )}
        <div className="aksi">
          <button className="button button-primary" disabled={send.isPending}>Simpan kata sandi</button>
        </div>
      </form>
    </>
  )
}
