// Progres pipeline dan reviu ulang (kontrak §3.5) belum ada di backend.
// Overlay pengajuan contoh dihapus 14 Nov 2026 bersama data contoh Master RO, karena /master-data/* sudah asli
// (docs/frontend/integrasi-backend.md, langkah 6). Hapus berkas ini saat backend menyediakan kedua endpoint.
import { PIPELINE_STAGES, type ReviewRequest } from '../../reviewRequests'
import { forbidUnless } from '../auth'
import { fail, ok, type MockRoute } from '../router'
import { iso } from '../store'

const notStarted = () => PIPELINE_STAGES.map(({ stage }) => ({ stage, status: 'menunggu' as const, started_at: null, finished_at: null, message: null }))

export const REVIEW_REQUEST_ROUTES: MockRoute[] = [
  {
    method: 'POST', path: '/review-requests/:id/retry-review', section: '3.5', kind: 'contoh',
    handle: () => forbidUnless('rocan') ?? fail(503, 'Pipeline review belum tersedia di backend'),
  },
  {
    method: 'GET', path: '/review-requests/:id/progress', section: '3.5', kind: 'contoh',
    handle: async ({ params, backend }) => {
      // Pipeline backend belum ada: tahap belum pernah berjalan (kontrak: run_id null, semua menunggu).
      const real = (await backend(`/review-requests/${params.id}`)).data as ReviewRequest
      return ok({ review_request_id: real.id, run_id: null, request_status: real.status, extraction_path: null, stages: notStarted(), started_at: null, updated_at: iso() })
    },
  },
]
