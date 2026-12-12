export type Tone = 'ok' | 'bad' | 'wait' | 'idle'

const GLYPH: Record<Tone, string> = { ok: '✓', bad: '✗', wait: '●', idle: '○' }

type Props = {
  tone: Tone
  label: string
  className?: string
}

/** Tanda status: glif + teks, supaya warna bukan satu-satunya pembeda. */
export default function StatusMark({ tone, label, className = '' }: Props) {
  return (
    <span className={`tanda tanda-${tone} ${className}`}>
      <span aria-hidden="true">{GLYPH[tone]}</span>
      {label}
    </span>
  )
}
