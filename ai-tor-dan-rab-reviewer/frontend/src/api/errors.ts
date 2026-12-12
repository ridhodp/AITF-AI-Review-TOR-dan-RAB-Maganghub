/** Pesan error untuk ditampilkan: `detail` dari backend apa adanya. */
export function errorMessage(err: unknown): string {
  const response = (err as { response?: { data?: { detail?: unknown } } } | null)?.response
  const detail = response?.data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && typeof detail[0]?.msg === 'string') return detail[0].msg
  return response ? 'Terjadi kesalahan pada server' : 'Tidak dapat terhubung ke server'
}

/** Endpoint belum ada di backend: jawaban bawaan FastAPI untuk route yang tidak dikenal. */
export function isMissingEndpoint(err: unknown): boolean {
  const response = (err as { response?: { status?: number; data?: { detail?: unknown } } } | null)?.response
  return (response?.status === 404 && response.data?.detail === 'Not Found') || response?.status === 405
}
