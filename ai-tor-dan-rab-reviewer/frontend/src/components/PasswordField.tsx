import { useState, type InputHTMLAttributes } from 'react'
import Icon from './Icon'

type Props = { id: string; label: string; hint?: string } & Omit<InputHTMLAttributes<HTMLInputElement>, 'id' | 'type'>

/** Isian kata sandi dengan tombol tampilkan/sembunyikan; nama tombol menyebut labelnya. */
export default function PasswordField({ id, label, hint, ...input }: Props) {
  const [show, setShow] = useState(false)
  const name = label.toLowerCase()
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <div className="input-sandi">
        <input id={id} name={id} type={show ? 'text' : 'password'} {...input} />
        <button
          type="button" className="tombol-ikon" aria-pressed={show}
          aria-label={show ? `Sembunyikan ${name}` : `Tampilkan ${name}`}
          onClick={() => setShow(!show)}
        >
          <Icon name={show ? 'mataTutup' : 'mata'} size={20} />
        </button>
      </div>
      {hint && <small>{hint}</small>}
    </div>
  )
}
