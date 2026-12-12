from __future__ import annotations

import json
import logging
import os
import re
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from pipeline import MAX_FILE_BYTES, OUTPUT_DIR, ingest_pdf

logger = logging.getLogger("ingest_api")
API_DATA_DIR = Path(os.getenv("API_DATA_DIR", "./api_data")).resolve()
UPLOAD_DIR = API_DATA_DIR / "uploads"
JOB_DIR = API_DATA_DIR / "jobs"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
JOB_DIR.mkdir(parents=True, exist_ok=True)
CATEGORIES = {"RPJMN", "RKP", "Renstra", "Perpres", "PKPN", "Prioritas Nasional", "SBM / Bagan Akun Standar", "Lainnya"}
POOL = ThreadPoolExecutor(max_workers=int(os.getenv("API_WORKERS", "1")))
LOCK = threading.Lock()
JOBS: dict[str, dict[str, Any]] = {}

app = FastAPI(title="Reference Document Ingestion API", version="0.1.0")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _save_job(job_id: str) -> None:
    path = JOB_DIR / f"{job_id}.json"
    path.write_text(json.dumps(JOBS[job_id], ensure_ascii=False, indent=2), encoding="utf-8")


def submit_job(file_path: Path, metadata: dict[str, str]) -> dict[str, str]:
    job_id = uuid.uuid4().hex
    job = {"job_id": job_id, "status": "queued", "created_at": utc_now(),
           "document_id": metadata["document_id"], "filename": file_path.name}
    with LOCK:
        JOBS[job_id] = job
        _save_job(job_id)
    POOL.submit(_run_job, job_id, file_path, metadata)
    return {"job_id": job_id, "status": "queued"}


def _update_job(job_id: str, **changes: Any) -> None:
    with LOCK:
        JOBS[job_id].update(changes, updated_at=utc_now())
        _save_job(job_id)


def _run_job(job_id: str, file_path: Path, metadata: dict[str, str]) -> None:
    _update_job(job_id, status="running", stage="starting", started_at=utc_now())
    try:
        # Progress checkpoints identify which expensive stage is currently running.
        result = ingest_pdf(file_path, document_id=metadata["document_id"],
                            title=metadata["title"], category=metadata["category"],
                            use_async=True, progress_callback=lambda stage: _update_job(job_id, stage=stage))
        _update_job(job_id, status="success", stage="completed", finished_at=utc_now(), result=result)
    except Exception as exc:
        logger.exception("Ingestion job %s failed", job_id)
        _update_job(job_id, status="failed", stage="failed", finished_at=utc_now(),
                    error=f"{type(exc).__name__}: {exc}")
    finally:
        if JOBS.get(job_id, {}).get("status") in {"success", "failed"}:
            file_path.unlink(missing_ok=True)


def document_id_exists(document_id: str) -> bool:
    """Check local job and output records before assigning an ID."""
    safe_id = re.sub(r"[^A-Za-z0-9_.-]+", "-", document_id)
    if (OUTPUT_DIR / safe_id).exists():
        return True
    for record in JOB_DIR.glob("*.json"):
        try:
            if json.loads(record.read_text(encoding="utf-8")).get("document_id") == document_id:
                return True
        except (OSError, json.JSONDecodeError):
            continue
    return False


def make_unique_document_id(filename: str, requested_id: str | None = None) -> str:
    """Always issue a fresh ID; a caller-provided ID is only a readable prefix."""
    stem = Path(filename).stem
    slug = "-".join(filter(None, re.sub(r"[^A-Za-z0-9]+", " ", stem).lower().split()))[:40]
    prefix = re.sub(r"[^A-Za-z0-9_.-]+", "-", (requested_id or f"doc-{slug or 'document'}")).strip("-.")
    prefix = (prefix or "doc-document")[:64]
    # UUID4 ensures concurrent submissions with the same filename/label cannot collide.
    while True:
        candidate = f"{prefix}-{uuid.uuid4().hex[:12]}"
        if not document_id_exists(candidate):
            return candidate


def make_document_id(filename: str) -> str:
    """Backward-compatible alias for an automatically generated unique ID."""
    return make_unique_document_id(filename)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/v1/ingest", status_code=202)
async def create_ingest_job(
    file: UploadFile = File(...),
    document_id: str | None = Form(None),
    title: str = Form(...),
    category: str = Form(...),
) -> dict[str, str]:
    if Path(file.filename or "").suffix.lower() != ".pdf":
        raise HTTPException(415, "Only PDF files are supported")
    if category not in CATEGORIES:
        raise HTTPException(422, f"Unknown category; allowed: {', '.join(sorted(CATEGORIES))}")
    if document_id is not None and not document_id.strip():
        raise HTTPException(422, "document_id must not be blank; omit it to auto-generate")
    if not title.strip():
        raise HTTPException(422, "title must not be blank")

    safe_name = Path(file.filename or "document.pdf").name
    destination = UPLOAD_DIR / f"{uuid.uuid4().hex}-{safe_name}"
    size = 0
    try:
        with destination.open("wb") as output:
            while True:
                block = await file.read(1024 * 1024)
                if not block:
                    break
                size += len(block)
                if size > MAX_FILE_BYTES:
                    raise HTTPException(413, f"File exceeds {MAX_FILE_BYTES} byte limit")
                output.write(block)
        if size == 0:
            raise HTTPException(400, "Uploaded file is empty")
        # Basic signature check to reject obvious non-PDF data.
        with destination.open("rb") as f:
            if not f.read(1024).lstrip().startswith(b"%PDF-"):
                raise HTTPException(415, "File does not appear to be a valid PDF")
        resolved_id = make_unique_document_id(safe_name, document_id.strip() if document_id else None)
        metadata = {"document_id": resolved_id, "title": title.strip(), "category": category}
        job = submit_job(destination, metadata)
        return {**job, "document_id": resolved_id, "status_url": f"/v1/jobs/{job['job_id']}"}
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    finally:
        await file.close()


@app.get("/v1/jobs/{job_id}")
def get_job(job_id: str) -> dict[str, Any]:
    with LOCK:
        job = JOBS.get(job_id)
    if job is None:
        path = JOB_DIR / f"{job_id}.json"
        if path.is_file():
            job = json.loads(path.read_text(encoding="utf-8"))
        else:
            raise HTTPException(404, "Job not found")
    return job


@app.get("/v1/documents/{document_id}/chunks")
def get_chunks(document_id: str) -> FileResponse:
    safe_doc = "".join(ch if ch.isalnum() or ch in "-_." else "-" for ch in document_id)
    path = OUTPUT_DIR / safe_doc / "chunks.jsonl"
    if not path.is_file():
        raise HTTPException(404, "Chunks not found")
    return FileResponse(path, media_type="application/x-ndjson", filename=f"{safe_doc}-chunks.jsonl")


@app.get("/v1/documents/{document_id}/metadata")
def get_metadata(document_id: str) -> dict[str, Any]:
    safe_doc = "".join(ch if ch.isalnum() or ch in "-_." else "-" for ch in document_id)
    path = OUTPUT_DIR / safe_doc / "metadata.json"
    if not path.is_file():
        raise HTTPException(404, "Metadata not found")
    return json.loads(path.read_text(encoding="utf-8"))
