# Scope Tim LLM

## Mulai dan selesai

```text
MULAI
Canonical LLM input diterima
├── checklist/rubrik
├── Top-K TOR
├── Top-K acuan
├── RAB items bila relevan
└── deterministic rule results bila relevan
        │
        ▼
Validasi input
        │
        ▼
Prompt satu kriteria
        │
        ▼
Inference Qwen
        │
        ▼
Parse structured JSON
        │
        ▼
Strict verifier
        │
        ▼
Candidate result
SELESAI → diserahkan ke ROCAN
```

## Tanggung jawab

1. Memvalidasi schema input dan field wajib.
2. Menolak input yang mencampur review, criterion, atau document version.
3. Menyusun prompt berdasarkan pertanyaan, rubrik, evidence, dan constraints.
4. Menilai satu kriteria per inference.
5. Menghasilkan `analysis`, status, `reason`, rekomendasi, dan citations.
6. Memisahkan kegagalan teknis dari kekurangan evidence.
7. Memeriksa evidence ID dan kutipan secara exact.
8. Menyimpan raw output, attempt, model/version, token, dan latency untuk audit.

## Bukan tanggung jawab

- memilih dokumen yang perlu diekstrak;
- ekstraksi Docling;
- chunking dan embedding;
- similarity search dan penentuan Top-K;
- akses Qdrant langsung;
- query PostgreSQL langsung;
- perhitungan RAB, tarif SBM, atau validitas BAS;
- penetapan applicability regulasi;
- keputusan final.

## Semantik status

| Status | Arti |
|---|---|
| `PASS` | Evidence objek memenuhi seluruh unsur rubrik |
| `NOT_PASS` | Evidence objek cukup diperiksa tetapi unsur wajib tidak terpenuhi |
| `INSUFFICIENT_EVIDENCE` | Paket evidence tidak cukup untuk memutuskan |
| `PARSE_FAILED` | Output model bukan JSON valid |
| `MODEL_ERROR` | Inference gagal |
| `VERIFICATION_FAILED` | JSON terbaca tetapi grounding/schema ditolak |

## Mekanisme penilaian

```text
Rubrik → requirement
TOR/RAB → object findings
Acuan → reference findings
Perbandingan → gaps
Gaps + findings → decision basis
Decision basis → status + reason + recommendation
```

`reason` dibuat model, tetapi harus didukung citations. Exact quote verifier membuktikan kutipan tersedia; verifier tidak membuktikan seluruh logika alasan benar. Karena itu hasil selalu `candidate_only`.
