import type { ResultItem, ReviewResult } from './api/results'
import type { ReviewRequest } from './api/reviewRequests'

export function request(extra: Partial<ReviewRequest> = {}): ReviewRequest {
  return {
    id: 'r1', satker_id: 'id-satker', master_ro_row_id: 'row1', fiscal_year: 2026,
    title: 'Diseminasi informasi publik', description: 'Uraian', proposal_category: 'K2',
    hierarchy_snapshot: { program_code: '059.GH', activity_code: '4511', kro_code: 'PBM', ro_code: '001', ro_name: 'Konten informasi' },
    tor_filename: 'tor.pdf', tor_size_bytes: 1048576, tor_sha256: 'a', rab_filename: 'rab.pdf', rab_size_bytes: 2097152, rab_sha256: 'b',
    status: 'siap_diverifikasi', version_number: 1, extraction_path: null, parent_request_id: null, resubmission_count: 0,
    submitted_at: '2026-11-03T02:00:00Z', updated_at: '2026-11-03T02:00:00Z',
    ...extra,
  }
}

export function resultItem(extra: Partial<ResultItem> = {}): ResultItem {
  return {
    item_id: 'i3', display_code: 'B.3', section: 'Latar belakang', inspection_type: 'substance',
    method: 'llm_rag', executor: 'app', status: 'Sesuai', explanation: 'Latar belakang memuat dasar hukum.',
    evidence: [{ source: 'tor', page: 2, quote: 'Berdasarkan Peraturan Menteri' }], calculation: null, error_reason: null,
    ...extra,
  }
}

/** Tiga item: B.3 AI dan ROCAN sepakat; B.4 diubah ROCAN; B.5 sepakat tidak sesuai. */
export function reviewResult(extra: Partial<ReviewResult> = {}): ReviewResult {
  const b3 = resultItem()
  const b4 = resultItem({ item_id: 'i4', display_code: 'B.4', section: 'Keluaran terukur', status: 'Tidak Sesuai atau perlu revisi', explanation: 'Keluaran tidak memiliki satuan.' })
  const b5 = resultItem({ item_id: 'i5', display_code: 'B.5', section: 'Rasio biaya pendukung', inspection_type: 'reference_table', status: 'Tidak Sesuai atau perlu revisi', explanation: 'Rasio melebihi batas.' })
  return {
    review_request_id: 'r1', run_id: 'run1', checklist_version_id: 'c1', extraction_path: 'team1', provenance: null,
    hasil_ai: {
      items: [b3, b4, b5],
      screening_2: { claimed_category: 'K2', recommended_category: 'K3', status: 'Tidak Sesuai atau perlu revisi', explanation: 'Tidak ditemukan dasar prioritas.', evidence: [] },
      generated_at: '2026-11-04T02:00:00Z',
    },
    hasil_final: {
      items: [b3, { ...b4, status: 'Sesuai', checked: true, rocan_note: 'Satuan tercantum di lampiran.' }, b5],
      final_category: 'K2', revision: 3, updated_by: 'id-rocan', updated_at: '2026-11-05T02:00:00Z',
    },
    decision: null, finalized_at: null,
    ...extra,
  }
}
