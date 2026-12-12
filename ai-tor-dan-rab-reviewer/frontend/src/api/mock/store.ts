// Penyimpanan data contoh: objek biasa di memori, disalin ke sessionStorage setiap berubah
// agar muat ulang halaman tidak menghapus demo. Berkas unggahan hanya di memori.
import { SAMPLE_PREFIX } from '../sample'

const KEY = 'contoh-db'

type Db = { collections: Record<string, unknown[]>; seeded: string[] }

function load(): Db {
  try {
    const raw = sessionStorage.getItem(KEY)
    if (raw) return JSON.parse(raw) as Db
  } catch {
    // Penyimpanan diblokir atau rusak: mulai dari awal.
  }
  return { collections: {}, seeded: [] }
}

let db = load()

/** Berkas unggahan per id (TOR/RAB contoh, ekstraksi). Hilang saat muat ulang. */
export const files = new Map<string, Blob>()

/** Array milik koleksi; ubah isinya lalu panggil saveMockDb(). */
export function collection<T>(name: string): T[] {
  db.collections[name] ??= []
  return db.collections[name] as T[]
}

/** Jalankan `seed` sekali per sesi untuk satu nama. */
export function seedOnce(name: string, seed: () => void): void {
  if (db.seeded.includes(name)) return
  db.seeded.push(name)
  seed()
  saveMockDb()
}

export function saveMockDb(): void {
  try {
    sessionStorage.setItem(KEY, JSON.stringify(db))
  } catch {
    // Kuota penuh atau diblokir: data tetap ada di memori sampai tab ditutup.
  }
}

export function resetMockDb(): void {
  db = { collections: {}, seeded: [] }
  files.clear()
  try {
    sessionStorage.removeItem(KEY)
  } catch {
    // abaikan
  }
}

export function mockId(): string {
  const uuid = typeof crypto?.randomUUID === 'function'
    ? crypto.randomUUID()
    : `${Date.now().toString(16)}-${Math.random().toString(16).slice(2)}`
  return `${SAMPLE_PREFIX}${uuid}`
}

export const now = (): number => Date.now()
export const iso = (time: number = now()): string => new Date(time).toISOString()
