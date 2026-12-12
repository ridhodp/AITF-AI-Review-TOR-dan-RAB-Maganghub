// Urutan item checklist menurut kodenya, sama dengan backend (app/services/checklist_order.py):
// bagian pertama angka Romawi (I < II < III < IV < V < IX < X), angka sebagai bilangan (I.M.2 < I.M.10),
// huruf menurut abjad. Huruf besar/kecil dan spasi di tepi diabaikan; item tanpa kode paling akhir.

const ROMAN = /^(X{0,3})(IX|IV|V?I{0,3})$/
const VALUES: Record<string, number> = { I: 1, V: 5, X: 10 }

function roman(text: string): number | null {
  if (!text || !ROMAN.test(text)) return null
  let total = 0
  for (let index = 0; index < text.length; index += 1) {
    const value = VALUES[text[index]]
    const following = index + 1 < text.length ? VALUES[text[index + 1]] : 0
    total += value < following ? -value : value
  }
  return total
}

type Part = { number: number | null; text: string }

function parts(code: string | null | undefined): Part[] | null {
  const text = (code ?? '').trim().toUpperCase()
  if (!text) return null
  return text.split('.').map((part, index) => {
    const number = /^\d+$/.test(part) ? Number(part) : index === 0 ? roman(part) : null
    return number !== null ? { number, text: '' } : { number: null, text: part }
  })
}

/** Negatif bila kode `a` diurutkan sebelum kode `b`. */
export function compareCodes(a: string | null | undefined, b: string | null | undefined): number {
  const left = parts(a)
  const right = parts(b)
  if (!left || !right) return (left ? 0 : 1) - (right ? 0 : 1)
  for (let index = 0; index < Math.min(left.length, right.length); index += 1) {
    const x = left[index]
    const y = right[index]
    // Angka sebelum huruf, seperti di backend.
    if ((x.number === null) !== (y.number === null)) return x.number === null ? 1 : -1
    if (x.number !== null && y.number !== null && x.number !== y.number) return x.number - y.number
    if (x.text !== y.text) return x.text < y.text ? -1 : 1
  }
  return left.length - right.length
}
