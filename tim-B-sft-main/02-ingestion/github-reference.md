# GitHub Reference — `ingestion-data-acuan`

Repository canonical: `AITF-Komdigi-x-UGM-Batch-2-2026/ingestion-data-acuan`.

## Implemented

- `POST /v1/ingest`
- `GET /v1/jobs/{job_id}`
- `GET /v1/documents/{document_id}/chunks`
- `GET /v1/documents/{document_id}/metadata`
- Docling hierarchical chunking
- normalized `chunks.jsonl` and `metadata.json`
- `intfloat/multilingual-e5-small`
- Qdrant collection `reference_documents`

Chunk payload: `document_id`, `title`, `category`, `source_file`, `chunk_index`, `text`, `headings`, `page_numbers`, `doc_items`, `source_metadata`.

## Not implemented or not verified

- Top-K search API
- TOR ingestion/retrieval
- PostgreSQL integration
- document version registry
- authority/applicability registry
- durable queue and recovery
