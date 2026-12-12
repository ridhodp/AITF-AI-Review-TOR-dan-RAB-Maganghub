// Dipakai halaman tanpa memuat kode mock: semua id data contoh diawali awalan ini.
export const SAMPLE_PREFIX = 'contoh-'

export const isSampleId = (id: string | null | undefined): boolean => !!id && id.startsWith(SAMPLE_PREFIX)
