# Docling chunk API → Embeddings → Qdrant (MVP)

This folder now contains both a Python client/CLI (`pipeline.py`) and a FastAPI wrapper (`api.py`). The campus Docling service handles PDF conversion and hierarchical chunking. This client pipeline then validates and saves the raw response, attaches caller-supplied metadata, embeds each returned chunk, and upserts it into Qdrant.

## Setup

```powershell
cd E:\AITF\ekstraksi-dokumen-acuan\pipeline
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Embedding weights are downloaded from Hugging Face the first time `index_to_qdrant()` runs, then reused from the local cache. Set `EMBEDDING_MODEL` before running if another compatible SentenceTransformers model is desired.

## Configure

Default Docling base is `https://dts-lab.web.id/docling`; set `DOCLING_BASE_URL` if needed. If campus service uses API key auth, set `DOCLING_API_KEY` (the provided guide says no key is required, so default is unauthenticated). Set Qdrant either as:

- local persistent single-process storage: default `QDRANT_PATH=./qdrant_data`; or
- remote Qdrant: set `QDRANT_URL` and optionally `QDRANT_API_KEY`.

Other options: `QDRANT_COLLECTION`, `PIPELINE_OUTPUT_DIR`, `MAX_FILE_BYTES`, `EMBEDDING_MODEL`.

## Start the API server

```powershell
cd E:\AITF\ekstraksi-dokumen-acuan\pipeline
python -m pip install -r requirements.txt
python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

Interactive API documentation: `http://127.0.0.1:8000/docs`.

`POST /v1/ingest` accepts `multipart/form-data`: `file` (PDF), `title`, `category`, and optional `document_id` as a readable prefix. The API always appends a fresh random suffix and returns the final unique ID; use that returned ID in subsequent chunk/metadata requests. It returns HTTP 202 with a `job_id` because Docling parsing, embedding, and Qdrant indexing run in a background thread. Poll `GET /v1/jobs/{job_id}` until status is `success` or `failed`. On success, get JSONL from `GET /v1/documents/{document_id}/chunks` and metadata from `/v1/documents/{document_id}/metadata`.

Example:

```powershell
curl.exe -X POST http://127.0.0.1:8000/v1/ingest `
  -F "file=@E:\path\reference.pdf" `
  -F "document_id=DOC-001-RPJMN-2025-2029" `
  -F "title=RPJMN 2025-2029" `
  -F "category=RPJMN"
```

## Run one PDF

```powershell
cd E:\AITF\ekstraksi-dokumen-acuan\pipeline
python -m pip install -r requirements.txt
python pipeline.py "E:\path\to\reference.pdf" `
  --document-id DOC-001-RPJMN-2025-2029 `
  --title "RPJMN 2025-2029" `
  --category RPJMN `
  --async-docling
```

Use `--async-docling` for long PDFs. Normal synchronous mode calls `/v1/chunk/hierarchical/file`; async uses `/async`, polls task status every few seconds, then fetches the result. The poller reads Docling Serve's `task_status` field (and accepts `status` as fallback), checks failure/error fields, and stops only on success/failure or timeout. The client does not invoke hybrid chunking.

## Outputs

Under `pipeline_output/<document_id>/`:
- `docling_chunk_response.json`: raw API response for audit.
- `chunks.jsonl`: normalized chunks with `document_id`, title, category, filename, page numbers, headings, `doc_items`, and original source metadata.
- `metadata.json`: source SHA-256, API timing/confidence, and record counts.

Qdrant point IDs are deterministic UUIDs (valid Qdrant point identifiers) derived from `document_id` + chunk index, keeping retries idempotent. Qdrant payload retains chunk text and provenance fields. Only blank and exact duplicate text+page chunks are omitted. Short chunks are retained deliberately rather than heuristically discarding possible legal text. Oversize chunks (>6,000 characters) are split within their own parent chunk; otherwise Docling's chunk boundaries are kept.

## Security and production limitations

- Check campus policy before sending source documents to any service. Do not expose Qdrant/API credentials in notebooks or commit them.
- This is a synchronous CLI MVP, not a production upload API; no auth, malware scanning, job queue, retry policy, delete/version replacement workflow, or monitoring.
- Local Qdrant mode is single-process and is not suitable for multiple concurrent writers. Use a Qdrant server for shared deployment.
- Exact duplicate filtering is conservative; verify every kept/dropped edge case and retrieval quality on a reviewed golden set. API chunk boundaries may split legal provisions awkwardly; this client does not repair them.
- The client stores raw API results and processed chunks, but a dedicated source-document archive/metadata registry is still needed for governed corpus operations.

## Docker Compose starter for a campus server

Copy `.env.example` to `.env`, replace every placeholder secret with a long random value, then start the currently integrated services:

```bash
cp .env.example .env
# Edit .env and set real secret values
 docker compose up -d --build api qdrant
 docker compose ps
```

The API and Qdrant are connected. Set `API_BIND_ADDRESS=127.0.0.1` to keep the API host-local behind a campus reverse proxy; only bind to `0.0.0.0` when campus networking/firewall/TLS/auth are configured. Qdrant has no host-published port in this starter; only the Compose network can reach it. Do not expose Qdrant publicly.

Optional services are declared but **not yet used by the application code**:

- PostgreSQL (`--profile data-services`) — future persistent document/job metadata. Current API does not connect to it.
- Redis (`--profile future-queue`) — future durable task broker. Current API uses an in-process thread pool, not Redis/Celery; jobs can be lost or left stale after container restart.
- MinIO (`--profile future-object-storage`) — future S3-compatible source/artefact storage. Current API still writes to the `pipeline_data` volume, not MinIO.

Start an optional profile only after setting its secrets in `.env`, for example `docker compose --profile data-services up -d postgres`. Services are included as infrastructure examples, not claimed integrations; production readiness requires implementing and testing the API connections, migrations, queue/worker lifecycle, and object-storage upload/download flows.

### Included components

| Component | Included | Integrated now | Purpose |
| --- | --- | --- | --- |
| FastAPI API | Yes | Yes | PDF upload, job/status endpoints, results |
| Campus Docling API | External | Yes (remote HTTP) | Conversion and hierarchical chunking |
| Qdrant | Yes | Yes | Embeddings/vector search |
| PostgreSQL | Optional profile | No | Durable metadata and job registry |
| Redis + separate worker | Redis optional; worker not included | No | Durable asynchronous job execution; requires code changes |
| MinIO/object storage | Optional profile | No | Durable PDF/raw extraction archive; requires code changes |
| Reverse proxy/TLS/auth | Campus-provided or separately deployed | No | Public/internal secure access |
| Monitoring/log shipping/backups | Campus-provided or separately deployed | No | Operations, audit, recovery |

This is a single-host starter, not a production-hardened deployment: add authentication/authorization, malware scanning, quotas, durable jobs, database migrations, object storage, TLS/reverse proxy, structured logs/metrics, backups and restore tests, and access-policy review before handling production documents. Pin and security-scan images/dependencies under campus policy. The embedding model is downloaded on first use and cached in a named volume; confirm outbound Hugging Face access or pre-stage approved model weights.

For an HTTPS campus deployment, configure the campus reverse proxy to forward to the API container and change the published bind address only as required by that proxy. Do not forward ports 6333, 5432, 6379, 9000, or 9001 publicly.

Stop services with `docker compose down`; persistent named volumes remain. `docker compose down -v` deletes their stored data and must not be used as a routine stop command.

### Information to request from campus IT

1. Linux server/VM availability, Docker Engine + Compose version, admin/patching ownership, and deployment/restart policy.
2. CPU, RAM, disk capacity/IOPS, GPU (if local embeddings will use it), and expected PDF size/concurrency/volume.
3. Internal DNS name, TLS certificate/reverse proxy, firewall rules, VPN/network reachability, and approved authentication method.
4. Approved access to `https://dts-lab.web.id/docling`, API-key/tenant requirements, service quotas/timeouts, and document data classification/privacy policy.
5. Persistent storage allocation and backup/restore/retention requirements for PostgreSQL, Qdrant, MinIO/source PDFs, and model cache.
6. Whether campus provides managed PostgreSQL, Qdrant, Redis, S3-compatible storage, logs/metrics, secrets management, and vulnerability/image scanning instead of self-hosting them.
7. Outbound internet policy for Docker image pulls and Hugging Face model download; if blocked, request a process for pre-approved offline image/model staging.
8. Service ownership, incident contact, maintenance windows, availability target, and who monitors failed/stuck jobs.

Docker configuration syntax/build and the real server rollout still need verification on the campus host; this Windows workstation has not run Docker Compose against campus infrastructure.

#### Start API for local smoke test

```powershell
cd E:\AITF\ekstraksi-dokumen-acuan\pipeline
Copy-Item .env.example .env
# Edit .env, then:
docker compose up -d --build api qdrant
docker compose ps
docker compose logs -f api
```

The app health endpoint is `http://127.0.0.1:8000/health` when bound to localhost. For an external client, route via campus reverse proxy and authentication rather than opening the port directly.

#### Image customization

The Dockerfile runs as an unprivileged user and stores model cache and pipeline artefacts in volumes. Tune the base image, system packages, model cache, and CPU/GPU inference setup with campus IT before deployment; this starter's embedding library uses CPU by default unless its PyTorch build and runtime are explicitly configured for GPU.
