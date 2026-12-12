# Kontrak Input dan Output LLM

## Input canonical — proposed

Satu payload mewakili satu review dan satu criterion.

```json
{
  "schema_version": "aitf.llm-input.v1",
  "review": {
    "review_id": "REV-001",
    "budget_year": 2026,
    "prescreening_1_status": "PASS"
  },
  "criterion": {
    "criterion_id": "II.C.2",
    "question": "Apakah TOR menjelaskan risiko dan strategi mitigasinya?",
    "rubric": "Terdapat identifikasi risiko beserta strategi mitigasinya.",
    "required_roles": ["TOR", "REFERENCE"]
  },
  "evidence": {
    "tor": [],
    "reference": [],
    "rab_items": [],
    "rule_results": []
  },
  "constraints": {
    "allowed_evidence_ids": [],
    "max_citations": 4,
    "candidate_only": true,
    "human_review_required": true
  }
}
```

## Field minimum evidence retrieval

| Field | Wajib | Keterangan |
|---|---:|---|
| `evidence_id` | Ya | ID singkat unik dalam satu payload |
| `chunk_id` | Ya | ID chunk permanen |
| `document_id` | Ya | Identitas dokumen |
| `document_version_id` | Ya | Isolasi versi dokumen |
| `rank` | Ya | Peringkat retrieval |
| `score` | Ya | Skor similarity/reranking |
| `text` | Ya | Teks yang boleh dikutip model |
| `source_file` | Ya | Audit sumber |
| `page_numbers` | Ya | Audit halaman; boleh array kosong bila tidak tersedia |
| `headings` | Tidak | Struktur bagian |
| `authority` | Reference | Draft/final/object |
| `applicability` | Reference | Confirmed/unknown/inapplicable |

## Output canonical — proposed

```json
{
  "schema_version": "aitf.llm-output.v1",
  "review_id": "REV-001",
  "criterion_id": "II.C.2",
  "status": "PASS",
  "analysis": {
    "requirement": "TOR harus memuat identifikasi risiko dan mitigasi.",
    "object_findings": ["TOR memuat risiko kesalahan administrasi."],
    "reference_findings": ["Acuan mensyaratkan risiko dan mitigasi."],
    "gaps": [],
    "decision_basis": "Dua unsur utama ditemukan."
  },
  "reason": "TOR memuat identifikasi risiko dan strategi mitigasi.",
  "recommendation": "",
  "citations": [
    {
      "evidence_id": "TOR1",
      "quote": "R1 Kesalahan administrasi"
    }
  ],
  "rab_item_ids": [],
  "confidence": 0.82,
  "candidate_only": true,
  "human_review_required": true
}
```

## Verifier

Verifier wajib memeriksa:

1. schema dan tipe field;
2. `review_id` dan `criterion_id`;
3. status yang diperbolehkan;
4. evidence ID termasuk `allowed_evidence_ids`;
5. kutipan muncul exact pada teks evidence;
6. `PASS/NOT_PASS` memakai seluruh `required_roles` objek;
7. rekomendasi tersedia untuk `NOT_PASS`;
8. confidence berada pada `0.0–1.0`;
9. seluruh evidence berasal dari document version yang dipilih.
