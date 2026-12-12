# AITF — Dokumentasi Integrasi LLM

Dokumentasi ini menjelaskan posisi Tim LLM setelah pipeline ingestion dokumen acuan pada repository [`ingestion-data-acuan`](https://github.com/AITF-Komdigi-x-UGM-Batch-2-2026/ingestion-data-acuan).

## Status arsitektur

| Label | Arti |
|---|---|
| **IMPLEMENTED** | Sudah terlihat pada repository `ingestion-data-acuan` |
| **PROPOSED** | Kontrak target agar Tim LLM dapat terintegrasi |
| **NEEDS AGREEMENT** | Belum disepakati antar-tim |

## Struktur

```text
llm-pipeline/
├── README.md
├── 01-current-github-flow.md
├── 02-scope-tim-llm.md
├── 03-query-substansi.md
├── 04-input-output-contract.md
├── 05-data-inventory.md
├── 06-open-decisions.md
├── 07-pipeline-end-to-end.md   ← pipeline yang sudah berjalan
├── 08-progress-tracker.md      ← status, riwayat run, next steps
├── catalogs/
│   ├── query-substansi.json
│   ├── dokumen-acuan.json
│   └── criterion-query-mapping.json
└── examples/
    ├── llm-input-tor-reference.json
    ├── llm-input-tor-rab-reference.json
    └── llm-output.json
```

## Ringkasan flow

```text
IMPLEMENTED — ingestion-data-acuan
PDF terpilih → POST /v1/ingest → Docling hierarchical chunks
→ chunks.jsonl + metadata.json → multilingual-e5-small
→ Qdrant reference_documents

PROPOSED — retrieval/orchestrator
Checklist/query + TOR aktif → Top-K TOR
Checklist/query + reference_documents → Top-K acuan
PostgreSQL → checklist + RAB items + rule results
→ canonical LLM input

PROPOSED — Tim LLM
Validasi input → prompt per kriteria → Qwen → structured JSON
→ strict verifier → candidate result → ROCAN
```

## Prinsip utama

1. Tim LLM tidak mengekstrak, melakukan chunking, atau mencari Top-K sendiri.
2. Tim LLM menerima satu paket final untuk satu kriteria.
3. Ground-truth retrieval tidak boleh masuk prompt produksi.
4. `PASS`, `NOT_PASS`, dan `INSUFFICIENT_EVIDENCE` adalah kandidat.
5. Verifier memeriksa schema dan grounding; ROCAN menetapkan keputusan akhir.

## Lokasi data asli

Dokumen asli tetap berada di:

```text
/Users/rpurusa/Downloads/aitf/01-source-data/
```

Folder ini tidak menggandakan PDF, DOCX, XLSX, notebook, atau hasil ekstraksi besar.
