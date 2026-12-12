# Flow Aktual Repository `ingestion-data-acuan`

## Implemented

```text
PDF dokumen acuan
        │
        ▼
POST /v1/ingest
file + title + category + optional document_id
        │
        ▼
Job in-process background thread
        │
        ▼
Campus Docling API
/v1/chunk/hierarchical/file
        │
        ▼
Normalisasi chunk
├── document_id
├── title
├── category
├── source_file
├── chunk_index
├── text
├── headings
├── page_numbers
├── doc_items
└── source_metadata
        │
        ├── docling_chunk_response.json
        ├── chunks.jsonl
        └── metadata.json
        │
        ▼
Embedding intfloat/multilingual-e5-small
prefix passage:
        │
        ▼
Qdrant collection reference_documents
```

## Endpoint implemented

| Endpoint | Fungsi |
|---|---|
| `GET /health` | Health check |
| `POST /v1/ingest` | Upload PDF dan membuat ingestion job |
| `GET /v1/jobs/{job_id}` | Memantau status job |
| `GET /v1/documents/{document_id}/chunks` | Mengambil `chunks.jsonl` |
| `GET /v1/documents/{document_id}/metadata` | Mengambil metadata ekstraksi |

## Output chunk aktual

```json
{
  "id": "uuid-deterministik",
  "document_id": "DOC-KEPMEN-001",
  "title": "Kepmen Reviu Anggaran",
  "category": "KEPMEN",
  "source_file": "kepmen.pdf",
  "chunk_index": 12,
  "text": "Isi chunk hasil hierarchical chunking...",
  "headings": ["Penelaahan Substansi RO"],
  "page_numbers": [15, 16],
  "doc_items": [],
  "source_metadata": {}
}
```

## Belum implemented

- endpoint search/retrieval Top-K;
- ingestion dan retrieval TOR;
- PostgreSQL sebagai source of truth;
- mapping checklist ke query;
- document version registry;
- metadata `authority` dan `applicability`;
- orchestrator pembentuk input LLM;
- inference dan verifier LLM;
- durable queue, retry, dan recovery.

## Batas integrasi Tim LLM

Tim LLM tidak boleh menganggap payload Qdrant mentah sebagai kontrak final. Retrieval/orchestrator perlu menormalisasi payload menjadi evidence dengan `criterion_id`, `evidence_id`, lineage, versi dokumen, dan applicability.
