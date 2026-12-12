from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

BASE_DIR = Path(os.getenv("EXTRACTOR_DATA_DIR", "./data")).resolve()
UPLOAD_DIR = BASE_DIR / "uploads"
RESULT_DIR = BASE_DIR / "extractions"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
RESULT_DIR.mkdir(parents=True, exist_ok=True)
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(100 * 1024 * 1024)))
ALLOWED_CATEGORIES = {
    "RPJMN", "RKP", "Renstra", "Perpres", "PKPN",
    "Prioritas Nasional", "SBM / Bagan Akun Standar", "Lainnya",
}

converter: Any | None = None
converter_lock = threading.Lock()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@asynccontextmanager
async def lifespan(app: FastAPI):
    global converter
    # Instantiate one reusable Docling converter when the API process starts.
    from docling.document_converter import DocumentConverter

    converter = DocumentConverter()
    yield
    converter = None


app = FastAPI(title="Reference Document Extractor API", version="0.1.0", lifespan=lifespan)


class IndexRequest(BaseModel):
    document_id: str
    chunk_chars: int = Field(default=1400, ge=300, le=6000)
    overlap_chars: int = Field(default=200, ge=0, le=1000)


class IndexResponse(BaseModel):
    document_id: str
    collection: str
    chunks_indexed: int
    status: str


def safe_id(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "-", value).strip("-.")
    return cleaned[:100] or str(uuid.uuid4())


def metadata_records(docling_doc: Any, *, document_id: str, title: str,
                     category: str, source_file: str, total_pages: int) -> list[dict[str, Any]]:
    """Export Docling items as provenance-preserving, section-sized JSONL records."""
    common = {
        "document_id": document_id,
        "title": title,
        "category": category,
        "source_file": source_file,
        "total_pages": total_pages,
    }
    records: list[dict[str, Any]] = []
    section_title = "Dokumen"
    section_id = "document"
    section_counter = 0
    try:
        from docling_core.types.doc import SectionHeaderItem, TableItem, TextItem
    except ImportError:
        SectionHeaderItem = TableItem = TextItem = ()  # fallback handled by item attributes

    for item, _level in docling_doc.iterate_items():
        text = getattr(item, "text", None)
        if not text and not hasattr(item, "data"):
            continue
        label = str(getattr(item, "label", "")).lower()
        if "section_header" in label or (SectionHeaderItem and isinstance(item, SectionHeaderItem)):
            text = str(text or "").strip()
            if text:
                section_title = text
                section_counter += 1
                section_id = f"section-{section_counter:04d}"
            continue

        page_no = None
        prov = getattr(item, "prov", None)
        if prov:
            page_no = getattr(prov[0], "page_no", None)
        kind = "table" if "table" in label or (TableItem and isinstance(item, TableItem)) else "paragraph"
        body = str(text or "").strip()
        if kind == "table" and not body:
            try:
                body = item.export_to_dataframe(doc=docling_doc).to_markdown(index=False)
            except Exception:
                body = ""
        if not body:
            continue
        records.append({
            **common,
            "section_id": section_id,
            "section_title": section_title,
            "parent_section": None,
            "page_start": page_no,
            "page_end": page_no,
            "type": kind,
            "context": body,
        })
    return records


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "docling_initialized": str(converter is not None).lower()}


@app.post("/v1/documents/extract", status_code=201)
async def extract_document(
    file: UploadFile = File(...),
    title: str = Form(...),
    category: str = Form(...),
    document_id: str | None = Form(default=None),
) -> dict[str, Any]:
    """Upload and extract a PDF to JSONL; return a document ID and result handles."""
    if converter is None:
        raise HTTPException(503, "Docling converter is not initialized")
    if category not in ALLOWED_CATEGORIES:
        raise HTTPException(422, f"category must be one of: {', '.join(sorted(ALLOWED_CATEGORIES))}")
    original_name = Path(file.filename or "document.pdf").name
    if Path(original_name).suffix.lower() != ".pdf":
        raise HTTPException(415, "Only PDF files are currently supported")
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if not content:
        raise HTTPException(400, "Empty upload")
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"File exceeds configured limit ({MAX_UPLOAD_BYTES} bytes)")

    doc_id = safe_id(document_id or f"DOC-{uuid.uuid4().hex[:12]}")
    file_hash = hashlib.sha256(content).hexdigest()
    source_path = UPLOAD_DIR / f"{doc_id}-{safe_id(original_name)}"
    source_path.write_bytes(content)
    try:
        with converter_lock:
            result = converter.convert(source_path)
        doc = result.document
        pages = len(getattr(doc, "pages", {}) or {})
        records = metadata_records(doc, document_id=doc_id, title=title,
                                   category=category, source_file=original_name,
                                   total_pages=pages)
        out_dir = RESULT_DIR / doc_id
        out_dir.mkdir(parents=True, exist_ok=True)
        jsonl_path = out_dir / "records.jsonl"
        raw_json_path = out_dir / "docling_raw.json"
        markdown_path = out_dir / "document.md"
        write_jsonl(jsonl_path, records)
        raw_json_path.write_text(json.dumps(doc.export_to_dict(), ensure_ascii=False), encoding="utf-8")
        markdown_path.write_text(doc.export_to_markdown(), encoding="utf-8")
        metadata = {
            "document_id": doc_id,
            "title": title,
            "category": category,
            "source_file": original_name,
            "source_sha256": file_hash,
            "source_bytes": len(content),
            "total_pages": pages,
            "record_count": len(records),
            "extracted_at": utc_now(),
            "parser": "docling",
            "status": "extracted",
        }
        (out_dir / "metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as exc:
        source_path.unlink(missing_ok=True)
        raise HTTPException(422, f"Extraction failed: {type(exc).__name__}: {exc}") from exc
    return {**metadata, "records_jsonl": str(jsonl_path), "raw_docling_json": str(raw_json_path),
            "markdown_preview": str(markdown_path)}


def split_text(text: str, chunk_chars: int, overlap_chars: int) -> list[str]:
    text = text.strip()
    if not text:
        return []
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + chunk_chars, len(text))
        if end < len(text):
            boundary = max(text.rfind("\n", start, end), text.rfind(". ", start, end))
            if boundary > start + chunk_chars // 2:
                end = boundary + 1
        part = text[start:end].strip()
        if part:
            chunks.append(part)
        if end >= len(text):
            break
        start = max(end - overlap_chars, start + 1)
    return chunks


@app.post("/v1/index", response_model=IndexResponse)
def index_document(request: IndexRequest) -> IndexResponse:
    """Chunk extracted JSONL, embed and upsert to Qdrant (local persistent by default)."""
    records_path = RESULT_DIR / safe_id(request.document_id) / "records.jsonl"
    if not records_path.is_file():
        raise HTTPException(404, "No extracted JSONL found for document_id")
    try:
        from qdrant_client import QdrantClient, models
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise HTTPException(503, "Indexing dependencies missing; install qdrant-client and sentence-transformers") from exc

    embed_model_name = os.getenv("EMBEDDING_MODEL", "intfloat/multilingual-e5-small")
    collection = os.getenv("QDRANT_COLLECTION", "reference_documents")
    qdrant_path = Path(os.getenv("QDRANT_PATH", str(BASE_DIR / "qdrant"))).resolve()
    qdrant_path.mkdir(parents=True, exist_ok=True)
    # Simple MVP cache: avoid reloading the embedding model for each index request.
    global _embedding_model, _embedding_name
    if _embedding_model is None or _embedding_name != embed_model_name:
        with _embedding_lock:
            if _embedding_model is None or _embedding_name != embed_model_name:
                _embedding_model = SentenceTransformer(embed_model_name)
                _embedding_name = embed_model_name
    model = _embedding_model

    records = [json.loads(line) for line in records_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    payloads: list[dict[str, Any]] = []
    texts: list[str] = []
    for record_idx, record in enumerate(records):
        for chunk_idx, chunk in enumerate(split_text(record["context"], request.chunk_chars, request.overlap_chars)):
            texts.append(chunk)
            payloads.append({k: v for k, v in record.items() if k != "context"} | {
                "context": chunk,
                "record_index": record_idx,
                "chunk_index": chunk_idx,
            })
    if not texts:
        raise HTTPException(422, "No non-empty text records to index")

    try:
        vectors = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        client = QdrantClient(path=str(qdrant_path))
        dim = len(vectors[0])
        if not client.collection_exists(collection):
            client.create_collection(collection_name=collection,
                vectors_config=models.VectorParams(size=dim, distance=models.Distance.COSINE))
        client.upsert(collection_name=collection, points=[
            models.PointStruct(id=str(uuid.uuid5(uuid.NAMESPACE_URL,
                f"{request.document_id}:{i}:{hashlib.sha256(text.encode()).hexdigest()}")),
                vector=vector.tolist(), payload=payload)
            for i, (text, vector, payload) in enumerate(zip(texts, vectors, payloads))
        ])
        client.close()
    except Exception as exc:
        raise HTTPException(500, f"Indexing failed: {type(exc).__name__}: {exc}") from exc
    return IndexResponse(document_id=request.document_id, collection=collection,
                         chunks_indexed=len(texts), status="indexed")


_embedding_model: Any | None = None
_embedding_name: str | None = None
_embedding_lock = threading.Lock()
