import { useState, type FormEvent } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { errorMessage } from '../api/errors'
import logo from '../assets/komdigi-logo-putih.png'
import LoginIllustration from '../components/LoginIllustration'
import PasswordField from '../components/PasswordField'
import { DEMO_ACCOUNTS } from '../demo/accounts'
import { homeFor, useAuth } from '../hooks/useAuth'
import { usePageTitle } from '../hooks/usePageTitle'

export default function LoginPage() {
  usePageTitle('Masuk')
  const user = useAuth((state) => state.user)
  const login = useAuth((state) => state.login)
  const navigate = useNavigate()
  const sessionExpired = useAuth((state) => state.sessionExpired)
  const from = (useLocation().state as { from?: string } | null)?.from
  // Hanya path di aplikasi ini; '/' cukup diarahkan ke beranda peran.
  const returnTo = from?.startsWith('/') && !from.startsWith('//') && from !== '/' ? from : null
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)

  if (user) return <Navigate to={homeFor(user.role)} replace />

  async function signIn(username: string, password: string) {
    setError('')
    setPending(true)
    try {
      await login(username, password)
      const signedIn = useAuth.getState().user
      if (signedIn) navigate(returnTo ?? homeFor(signedIn.role), { replace: true })
    } catch (err) {
      setError(errorMessage(err))
      setPending(false)
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    void signIn(String(form.get('username')).trim(), String(form.get('password')))
  }

  return (
    <main className="masuk">
      <section className="masuk-sisi">
        <img className="masuk-logo" src={logo} alt="Komdigi" width={101} height={72} />
        <div className="masuk-ilustrasi"><LoginIllustration /></div>
        <div>
          <p className="masuk-nama">Reviu TOR dan RAB</p>
          <p>Pengajuan, reviu otomatis, dan verifikasi usulan anggaran di lingkungan Kementerian Komunikasi dan Digital.</p>
        </div>
      </section>
      <form className="masuk-lembar formulir" onSubmit={submit}>
        <div>
          <h1>Masuk</h1>
          <p className="redup">Gunakan username dan kata sandi akun Anda.</p>
        </div>
        <div className="field">
          <label htmlFor="username">Username</label>
          {/* Batas panjang sama dengan backend (username 100, kata sandi 128); backend tetap menolak sendiri. */}
          <input
            id="username" name="username" autoComplete="username" autoCapitalize="none" spellCheck={false} required autoFocus
            maxLength={100}
          />
        </div>
        <PasswordField id="password" label="Kata sandi" autoComplete="current-password" required maxLength={128} />
        {sessionExpired && !error && (
          <p className="pesan-info" role="status">Sesi Anda telah berakhir. Masuk kembali untuk melanjutkan.</p>
        )}
        {error && <p className="pesan-error" role="alert">{error}</p>}
        <div><button className="button button-primary" disabled={pending}>Masuk</button></div>
        <p className="redup masuk-bantuan">Lupa kata sandi? Hubungi Super Admin di unit Anda.</p>
        {import.meta.env.MODE === 'demo' && (
          <div className="demo-akun">
            <p><strong>Mode demo</strong>: pilih peran untuk masuk dengan data contoh.</p>
            {DEMO_ACCOUNTS.map((account) => (
              <button
                key={account.role} type="button" className="button" disabled={pending}
                onClick={() => void signIn(account.username, account.password)}
              >
                <span>Masuk sebagai {account.label}</span>
                <small>{account.desc}</small>
              </button>
            ))}
          </div>
        )}
      </form>
    </main>
  )
}
