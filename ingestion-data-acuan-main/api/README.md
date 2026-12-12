# Reference Document Extractor API — MVP

FastAPI backend with two endpoints:

1. `POST /v1/documents/extract`: upload one PDF and extract it using Docling. Creates a provenance-rich JSONL handoff (one paragraph/table record per line), raw Docling JSON, Markdown preview, and metadata. Returns a stable `document_id` and output handles.
2. `POST /v1/index`: reads that JSONL, chunks records without crossing record boundaries, embeds with `intfloat/multilingual-e5-small`, and upserts to a local persistent Qdrant collection.

`DocumentConverter` is initialized once at API startup and shared; a lock limits extraction to one concurrent conversion per process. The embedding model is cached after first indexing request. For production, run a single worker per model/GPU or move work into a proper background queue.

## Run locally

Python 3.11/3.12 is recommended; Docling is resource-intensive and first startup downloads models.

```bash
cd api
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# Linux/macOS: source .venv/bin/activate
python -m pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/docs` for interactive API docs. `GET /health` reports readiness.

## Extract

Use `multipart/form-data` fields `file`, `title`, `category` and optional `document_id`:

```bash
curl -X POST http://127.0.0.1:8000/v1/documents/extract \
  -F 'file=@reference.pdf' \
  -F 'title=Rencana Pembangunan Jangka Menengah Nasional 2025-2029' \
  -F 'category=RPJMN' \
  -F 'document_id=DOC-001-RPJMN-2025-2029'
```

Allowed category values are listed in `ALLOWED_CATEGORIES` in `app/main.py`; category is supplied by the caller, never guessed by the parser. Supported format is PDF only in this MVP.

## Index extracted JSONL

```bash
curl -X POST http://127.0.0.1:8000/v1/index \
  -H 'Content-Type: application/json' \
  -d '{"document_id":"DOC-001-RPJMN-2025-2029","chunk_chars":1400,"overlap_chars":200}'
```

Qdrant local persistence, uploaded sources, and extraction results live under `./data` by default; configure `EXTRACTOR_DATA_DIR` to durable storage. Configure `MAX_UPLOAD_BYTES`, `QDRANT_PATH`, `QDRANT_COLLECTION`, and `EMBEDDING_MODEL` through environment variables.

## Important MVP limitations

- Extraction and indexing run synchronously in HTTP requests. Use a job queue/worker (e.g., Celery or RQ) before production or long/large PDFs.
- No auth, authorization, malware scanning, rate limiting, retention policy, or deletion endpoint yet. Do not expose publicly or use for sensitive documents until these are added and deployment is approved.
- Local Qdrant is for a single process/single node. For shared deployments use a Qdrant server and configure a remote client.
- JSONL keeps source/page/section provenance. Docling's raw JSON is also kept for audit; Markdown is retained as a human-readable preview.
- `pages`/table element handling may vary by Docling version. Validate emitted records on representative regulatory, scan, and table-heavy PDFs before accepting them.
- Upload limit is enforced by both this application and any reverse proxy/JupyterHub in front of it.
