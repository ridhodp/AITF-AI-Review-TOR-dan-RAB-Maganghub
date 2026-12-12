import axios, { type AxiosInstance } from 'axios'
import { createMockAdapter, type MockRoute } from './router'
import { REVIEW_REQUEST_ROUTES } from './routes/reviewRequests'

/** Seluruh route data contoh. Setiap baris tercatat di docs/frontend/integrasi-backend.md (dijaga tes). */
export const ROUTES: MockRoute[] = [...REVIEW_REQUEST_ROUTES]

export function installMock(client: AxiosInstance): void {
  const real = axios.getAdapter(client.defaults.adapter ?? axios.defaults.adapter)
  // Jeda 250 ms agar keadaan memuat terlihat dan perilaku klik mendekati backend sungguhan.
  client.defaults.adapter = createMockAdapter(ROUTES, real, 250)
  // Penanda ini dicari scripts/check-no-mock.mjs; tidak boleh ada di build produksi.
  console.info('__MOCK_LAYER__ aktif: %d route data contoh', ROUTES.length)
}
