from __future__ import annotations

import hashlib
import json
import os
import re
import time
import uuid
from pathlib import Path
from typing import Any, Callable

import requests
from sentence_transformers import SentenceTransformer
from qdrant_client import QdrantClient, models

DOCLING_BASE_URL = os.getenv("DOCLING_BASE_URL", "https://dts-lab.web.id/docling").rstrip("/")
DOCLING_API_KEY = os.getenv("DOCLING_API_KEY")
OUTPUT_DIR = Path(os.getenv("PIPELINE_OUTPUT_DIR", "./pipeline_output"))
QDRANT_URL = os.getenv("QDRANT_URL")  # unset => embedded local Qdrant
QDRANT_PATH = os.getenv("QDRANT_PATH", "./qdrant_data")
QDRANT_API_KEY = os.getenv("QDRANT_API_KEY")
QDRANT_COLLECTION = os.getenv("QDRANT_COLLECTION", "reference_documents")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "intfloat/multilingual-e5-small")
MAX_FILE_BYTES = int(os.getenv("MAX_FILE_BYTES", str(100 * 1024 * 1024)))

_model: SentenceTransformer | None = None


def get_embedding_model() -> SentenceTransformer:
    """Load the encoder only once per Python process."""
    global _model
    if _model is None:
        _model = SentenceTransformer(EMBEDDING_MODEL)
    return _model


def make_point_id(document_id: str, chunk_index: int) -> str:
    # Qdrant accepts UUIDs or unsigned integers, not arbitrary 64-char hashes.
    # UUID5 remains deterministic, so retries upsert the same point for the same chunk.
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{document_id}:{chunk_index}"))


def normalize_chunks(response: dict[str, Any], *, document_id: str,
                     title: str, category: str) -> list[dict[str, Any]]:
    """Retain short unique chunks; drop only blank and exact repeated text."""
    chunks = response.get("chunks")
    if not isinstance(chunks, list):
        raise ValueError("Docling response has no 'chunks' list")
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, tuple[Any, ...]]] = set()
    for pos, chunk in enumerate(chunks):
        if not isinstance(chunk, dict):
            continue
        text = str(chunk.get("text") or "").strip()
        if not text:
            continue
        pages = chunk.get("page_numbers") or []
        dedupe_key = (text, tuple(pages))
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        idx = chunk.get("chunk_index", pos)
        out.append({
            "id": make_point_id(document_id, int(idx)),
            "document_id": document_id,
            "title": title,
            "category": category,
            "source_file": chunk.get("filename"),
            "chunk_index": int(idx),
            "text": text,
            "headings": chunk.get("headings") or [],
            "page_numbers": pages,
            "doc_items": chunk.get("doc_items") or [],
            "source_metadata": chunk.get("metadata") or {},
        })
    return out


def write_raw_response(path: Path, response: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(response, ensure_ascii=False, indent=2), encoding="utf-8")


def extract_hierarchical(pdf_path: Path, *, document_id: str, title: str,
                         category: str, timeout: int = 900,
                         use_async: bool = False, poll_interval: int = 3) -> dict[str, Any]:
    """Call campus Docling hierarchical chunk endpoint; save original response."""
    pdf_path = Path(pdf_path)
    if not pdf_path.is_file():
        raise FileNotFoundError(pdf_path)
    if pdf_path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError(f"PDF exceeds MAX_FILE_BYTES={MAX_FILE_BYTES}")
    if pdf_path.suffix.lower() != ".pdf":
        raise ValueError("Only PDF input is supported")

    headers = {"X-API-Key": DOCLING_API_KEY} if DOCLING_API_KEY else {}
    endpoint = f"{DOCLING_BASE_URL}/v1/chunk/hierarchical/file"
    async_endpoint = f"{endpoint}/async"
    with pdf_path.open("rb") as f:
        response = requests.post(
            async_endpoint if use_async else endpoint,
            files={"files": (pdf_path.name, f, "application/pdf")},
            data={"include_converted_doc": "true"},
            headers=headers,
            timeout=timeout,
        )
    response.raise_for_status()
    if use_async:
        task = response.json()
        task_id = task.get("task_id")
        if not task_id:
            raise RuntimeError(f"Async response has no task_id: {task}")
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            poll = requests.get(f"{DOCLING_BASE_URL}/v1/status/poll/{task_id}",
                                headers=headers, timeout=60)
            poll.raise_for_status()
            state = poll.json()
            # Docling Serve task polling returns `task_status`, not `status`.
            status = str(state.get("task_status") or state.get("status") or "").lower()
            if status in {"success", "completed", "complete"}:
                result = requests.get(f"{DOCLING_BASE_URL}/v1/result/{task_id}",
                                      headers=headers, timeout=timeout)
                result.raise_for_status()
                payload = result.json()
                break
            if status in {"failure", "failed", "error"} or state.get("failure") or state.get("error_message"):
                raise RuntimeError(f"Docling async task failed: {state}")
            if status not in {"pending", "queued", "running", "started", "in_progress", "processing", ""}:
                raise RuntimeError(f"Unexpected Docling async task status: {state}")
            time.sleep(poll_interval)
        else:
            raise TimeoutError(f"Timed out waiting for Docling task {task_id}")
    else:
        payload = response.json()

    if payload.get("status") == "failure":
        raise RuntimeError(f"Docling conversion failed: {payload.get('errors')}")
    if not isinstance(payload.get("chunks"), list):
        raise ValueError("Docling response missing chunks list")

    folder = OUTPUT_DIR / re.sub(r"[^A-Za-z0-9_.-]+", "-", document_id)
    raw_path = folder / "docling_chunk_response.json"
    write_raw_response(raw_path, payload)
    normalized = normalize_chunks(payload, document_id=document_id, title=title, category=category)
    if not normalized:
        raise ValueError("Docling returned zero non-empty chunks; do not index")
    jsonl_path = folder / "chunks.jsonl"
    folder.mkdir(parents=True, exist_ok=True)
    jsonl_path.write_text("".join(json.dumps(row, ensure_ascii=False)+"\n" for row in normalized), encoding="utf-8")
    metadata = {
        "document_id": document_id, "title": title, "category": category,
        "source_file": pdf_path.name, "source_bytes": pdf_path.stat().st_size,
        "source_sha256": hashlib.sha256(pdf_path.read_bytes()).hexdigest(),
        "extracted_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "chunk_count": len(normalized), "raw_chunk_count": len(payload["chunks"]),
        "response_path": str(raw_path), "chunks_jsonl_path": str(jsonl_path),
        "docling_status": payload.get("status", "success"),
        "processing_time": payload.get("processing_time"),
        "confidence": payload.get("confidence"),
    }
    (folder / "metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    return {**metadata, "chunks": normalized}


def chunk_for_embedding(text: str, max_chars: int = 6000) -> list[str]:
    """Keep Docling chunks by default; split only overlarge chunks without crossing boundaries."""
    text = text.strip()
    if len(text) <= max_chars:
        return [text] if text else []
    parts, start = [], 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        if end < len(text):
            boundary = max(text.rfind("\n", start, end), text.rfind(". ", start, end))
            if boundary > start + max_chars // 2:
                end = boundary + 1
        parts.append(text[start:end].strip())
        start = end
    return [p for p in parts if p]


def index_to_qdrant(extraction: dict[str, Any], *, batch_size: int = 64) -> dict[str, Any]:
    rows = extraction["chunks"]
    expanded = []
    for row in rows:
        pieces = chunk_for_embedding(row["text"])
        for part_no, text in enumerate(pieces):
            payload = {k: v for k, v in row.items() if k not in {"id", "text"}}
            payload.update(text=text, subchunk_index=part_no)
            point_id = row["id"] if len(pieces) == 1 else make_point_id(row["document_id"], row["chunk_index"] * 1000 + part_no)
            expanded.append((point_id, text, payload))
    if not expanded:
        raise ValueError("No chunks available for embedding")

    model = get_embedding_model()
    client = QdrantClient(url=QDRANT_URL, api_key=QDRANT_API_KEY) if QDRANT_URL else QdrantClient(path=QDRANT_PATH)
    try:
        dim = int(model.get_sentence_embedding_dimension())
        if not client.collection_exists(QDRANT_COLLECTION):
            client.create_collection(collection_name=QDRANT_COLLECTION,
                vectors_config=models.VectorParams(size=dim, distance=models.Distance.COSINE))
        count = 0
        for start in range(0, len(expanded), batch_size):
            batch = expanded[start:start+batch_size]
            texts = [x[1] for x in batch]
            # E5 models expect query:/passage: prefixes; embed documents as passages.
            vectors = model.encode(["passage: " + t for t in texts], normalize_embeddings=True, show_progress_bar=False)
            client.upsert(collection_name=QDRANT_COLLECTION, points=[
                models.PointStruct(id=pid, vector=vec.tolist(), payload=payload)
                for (pid, _text, payload), vec in zip(batch, vectors)
            ])
            count += len(batch)
    finally:
        client.close()
    return {"document_id": extraction["document_id"], "collection": QDRANT_COLLECTION,
            "chunks_indexed": count, "embedding_model": EMBEDDING_MODEL, "status": "indexed"}


def ingest_pdf(pdf_path: str | Path, *, document_id: str, title: str,
               category: str, use_async: bool = False,
               progress_callback: Callable[[str], None] | None = None) -> dict[str, Any]:
    if progress_callback:
        progress_callback("docling_submitted")
    extraction = extract_hierarchical(Path(pdf_path), document_id=document_id,
                                      title=title, category=category, use_async=use_async)
    if progress_callback:
        progress_callback("docling_complete_embedding_loading")
    indexed = index_to_qdrant(extraction)
    return {"extraction": {k:v for k,v in extraction.items() if k != "chunks"}, "index": indexed}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Docling chunk API → embeddings → Qdrant")
    parser.add_argument("pdf")
    parser.add_argument("--document-id", required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--category", required=True)
    parser.add_argument("--async-docling", action="store_true", help="Use Docling async endpoint")
    args = parser.parse_args()
    result = ingest_pdf(args.pdf, document_id=args.document_id, title=args.title,
                        category=args.category, use_async=args.async_docling)
    print(json.dumps(result, ensure_ascii=False, indent=2))
