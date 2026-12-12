# Keputusan Terbuka Antar-Tim

## Blocking sebelum integrasi LLM

| No. | Keputusan | Owner yang perlu terlibat | Status |
|---:|---|---|---|
| 1 | Definisi dan perbaikan ID `C04-Q3` | Checklist + retrieval | Needs agreement |
| 2 | Mapping `criterion_id → query_id` | Biro/checklist + retrieval + LLM | Needs agreement |
| 3 | Endpoint Top-K TOR dan acuan | Retrieval/API | Belum implemented |
| 4 | Bentuk response retrieval canonical | Retrieval + LLM | Proposed |
| 5 | Source of truth checklist/query | Backend/PostgreSQL | Belum integrated |
| 6 | Cara memilih RAB rows relevan | Backend/rule + LLM | Needs agreement |
| 7 | `document_version_id` dan versioning | Backend/ingestion | Belum implemented |
| 8 | Authority/applicability acuan | Biro/backend | Needs agreement |
| 9 | Nilai Top-K dan threshold | Retrieval + LLM | Perlu benchmark |
| 10 | Model Qwen dan deployment | LLM/infrastructure | Needs agreement |
| 11 | Schema input/output v1 | Backend + retrieval + LLM | Proposed |
| 12 | Penyimpanan raw output dan retry | Backend + LLM | Needs agreement |

## Pertanyaan acceptance

Kontrak siap digunakan jika jawaban seluruh pertanyaan berikut jelas:

1. Siapa yang merakit `aitf.llm-input.v1`?
2. Bagaimana LLM menerima payload: HTTP, queue, atau batch file?
3. Apa yang terjadi bila Top-K kosong atau kurang dari K?
4. Bagaimana memastikan TOR dan RAB berasal dari review/version yang sama?
5. Apakah `REFERENCE` wajib pada seluruh criterion substansi?
6. Siapa yang menetapkan applicability reference?
7. Apakah `NOT_PASS` boleh dibuat dari Top-K saja atau membutuhkan bukti cakupan dokumen penuh?
8. Bagaimana human override disimpan?
9. Bagaimana hasil verifier dan raw attempt diaudit?

## Non-negotiable

- Tidak ada ground-truth answer dalam prompt produksi.
- Tidak ada credential Qdrant/PostgreSQL dalam notebook atau payload.
- Tidak ada keputusan final tanpa ROCAN.
- Kegagalan teknis tidak diubah menjadi `INSUFFICIENT_EVIDENCE`.
