"""Normalize Docling chunks and index them in the configured Qdrant collection."""
from __future__ import annotations

import re
import uuid
from typing import Any, Sequence

from qdrant_client import QdrantClient, models

from app.core.config import settings
from app.services.embedding import embed_passages, get_tokenizer

# Model limit minus room for the passage prefix and special tokens (460 at 512).
_SPLIT_MAX_TOKENS = settings.EMBEDDING_MAX_SEQ_LENGTH - 52
_SPLIT_OVERLAP = 50  # token overlap between consecutive windows
_MIN_WINDOW_TOKENS = 64  # floor when a long heading path eats the budget; keeps the loop moving
_UPSERT_BATCH_SIZE = 256
# Table-of-contents lines: dot leaders followed by a page number ("Pendahuluan ........ 12").
_TOC_LINE = re.compile(r"(?:\.\s?){6,}\s*\d+")


def make_point_id(document_id: str, chunk_index: int, sub_index: int = 0) -> str:
    key = (
        f"{document_id}:{chunk_index}"
        if sub_index == 0
        else f"{document_id}:{chunk_index}:{sub_index}"
    )
    return str(uuid.uuid5(uuid.NAMESPACE_URL, key))


def _document_line(title: str, effective_year: int | None) -> str:
    return f"{title}, tahun {effective_year}" if effective_year else title


def embedding_text(row: dict[str, Any]) -> str:
    """What gets embedded: the document (title, year) above the chunk, so an SBM row knows its year."""
    return f"{_document_line(row['title'], row.get('effective_year'))}\n{row['text']}"


def _split_overlong(text: str, prefix: str = "") -> list[str]:
    """Return text as-is for normal chunks; split into overlapping windows for overlong ones.

    `prefix` is embedded with every window (document line, headings), so it is left out of the
    window budget. Uses a 3 chars/token estimate to skip the tokenizer on the common case.
    """
    if len(prefix) + len(text) <= _SPLIT_MAX_TOKENS * 3:
        return [text]

    tokenizer = get_tokenizer()
    budget = max(_SPLIT_MAX_TOKENS - len(tokenizer.encode(prefix, add_special_tokens=False)), _MIN_WINDOW_TOKENS)
    token_ids = tokenizer.encode(text, add_special_tokens=False)
    if len(token_ids) <= budget:
        return [text]

    windows: list[str] = []
    start = 0
    while start < len(token_ids):
        end = min(start + budget, len(token_ids))
        window = tokenizer.decode(token_ids[start:end], skip_special_tokens=True).strip()
        if window:
            windows.append(window)
        if end >= len(token_ids):
            break
        start = end - _SPLIT_OVERLAP

    return windows or [text]


def normalize_chunks(response: dict[str, Any], *, document_id: str, title: str, category: str,
                     effective_year: int | None = None, number: str | None = None) -> list[dict[str, Any]]:
    chunks = response.get("chunks")
    if not isinstance(chunks, list):
        raise ValueError("Docling response has no chunks list")
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, tuple[Any, ...]]] = set()
    for pos, chunk in enumerate(chunks):
        if not isinstance(chunk, dict):
            continue
        body = str(chunk.get("text") or "").strip()
        if not body or len(_TOC_LINE.findall(body)) >= 2:
            continue
        pages = chunk.get("page_numbers") or []
        index = int(chunk.get("chunk_index", pos))
        headings = [str(h) for h in chunk.get("headings") or [] if str(h).strip()]
        # The heading path (sections, or Program > Kegiatan > Sasaran for a table row) stays in
        # the stored text: the LLM and the reviewer read the row together with what it belongs to.
        context = " > ".join(headings)

        for sub_idx, window in enumerate(_split_overlong(body, prefix=f"{_document_line(title, effective_year)}\n{context}")):
            text = f"{context}\n{window}" if context else window
            key = (text, tuple(pages))
            if key in seen:
                continue
            seen.add(key)
            rows.append({
                "id": make_point_id(document_id, index, sub_idx),
                "document_id": document_id,
                "title": title,
                "category": category,
                "effective_year": effective_year,
                "number": number,
                "source_file": chunk.get("filename"),
                "chunk_index": index,
                "sub_index": sub_idx,
                "text": text,
                "headings": headings,
                "page_numbers": pages,
                "doc_items": chunk.get("doc_items") or [],
                "source_metadata": chunk.get("metadata") or {},
            })
    return rows


def upsert_chunks(rows: list[dict[str, Any]]) -> int:
    if not rows:
        raise ValueError("No chunks to embed/index")
    return index_rows(rows, embed_passages([embedding_text(row) for row in rows]))


def index_rows(rows: list[dict[str, Any]], vectors: Sequence[Sequence[float]]) -> int:
    """Upsert rows with precomputed vectors (embedded here or on a Kaggle GPU), then drop stale chunks."""
    if not rows:
        raise ValueError("No chunks to index")
    if len(vectors) != len(rows):
        raise ValueError(f"{len(vectors)} vectors for {len(rows)} chunks")
    dimension = len(vectors[0])
    if dimension != settings.QDRANT_VECTOR_SIZE:
        raise ValueError(f"Embedding dimension {dimension} does not match configured Qdrant dimension {settings.QDRANT_VECTOR_SIZE}")
    client = QdrantClient(url=settings.QDRANT_URL, api_key=settings.QDRANT_API_KEY or None)
    try:
        collection = settings.QDRANT_COLLECTION_NAME
        if not client.collection_exists(collection):
            client.create_collection(collection_name=collection, vectors_config=models.VectorParams(size=dimension, distance=models.Distance.COSINE))
        for field, schema in (("category", models.PayloadSchemaType.KEYWORD),
                              ("document_id", models.PayloadSchemaType.KEYWORD),
                              ("effective_year", models.PayloadSchemaType.INTEGER)):
            client.create_payload_index(collection_name=collection, field_name=field, field_schema=schema, wait=False)
        points = [
            models.PointStruct(id=row["id"], vector=list(vector), payload={
                "doc_id": row["document_id"], "document_id": row["document_id"],
                "title": row["title"], "category": row["category"],
                "effective_year": row.get("effective_year"), "number": row.get("number"),
                "source_file": row["source_file"], "chunk_index": row["chunk_index"],
                "sub_index": row["sub_index"],
                "chunk_text": row["text"], "headings": row["headings"],
                "page_numbers": row["page_numbers"], "doc_items": row["doc_items"],
                "source_metadata": row["source_metadata"], "doc_acuan_status": "active",
            }) for row, vector in zip(rows, vectors)
        ]
        # Qdrant rejects request bodies over 32 MB; large documents must be sent in batches.
        for start in range(0, len(points), _UPSERT_BATCH_SIZE):
            client.upsert(collection_name=collection, points=points[start:start + _UPSERT_BATCH_SIZE])
        # Old chunks are removed only after the new ones are in, so a failed re-ingest never leaves the document empty.
        client.delete(
            collection_name=collection,
            points_selector=models.FilterSelector(filter=models.Filter(
                must=[models.FieldCondition(key="document_id", match=models.MatchAny(any=sorted({row["document_id"] for row in rows})))],
                must_not=[models.HasIdCondition(has_id=[row["id"] for row in rows])],
            )),
            wait=True,
        )
        return len(rows)
    finally:
        client.close()


def set_document_status(document_id: str, status: str) -> None:
    """Set doc_acuan_status on every chunk of a document; retrieval skips "inactive" chunks."""
    set_document_payload(document_id, {"doc_acuan_status": status})


def set_document_payload(document_id: str, payload: dict[str, Any]) -> None:
    """Overwrite these payload fields on every chunk of a document (vectors are left as they are)."""
    client = QdrantClient(url=settings.QDRANT_URL, api_key=settings.QDRANT_API_KEY or None)
    try:
        client.set_payload(
            collection_name=settings.QDRANT_COLLECTION_NAME,
            payload=payload,
            points=models.Filter(must=[models.FieldCondition(key="document_id", match=models.MatchValue(value=document_id))]),
            wait=True,
        )
    finally:
        client.close()


def delete_document_chunks(document_id: str) -> None:
    """Remove every chunk of a document from Qdrant."""
    client = QdrantClient(url=settings.QDRANT_URL, api_key=settings.QDRANT_API_KEY or None)
    try:
        if client.collection_exists(settings.QDRANT_COLLECTION_NAME):  # nothing indexed yet on a fresh install
            client.delete(
                collection_name=settings.QDRANT_COLLECTION_NAME,
                points_selector=models.FilterSelector(filter=models.Filter(
                    must=[models.FieldCondition(key="document_id", match=models.MatchValue(value=document_id))])),
                wait=True,
            )
    finally:
        client.close()


def ingest_response(response: dict[str, Any], *, document_id: str, title: str, category: str,
                    effective_year: int | None = None, number: str | None = None) -> int:
    rows = normalize_chunks(response, document_id=document_id, title=title, category=category,
                            effective_year=effective_year, number=number)
    if not rows:
        raise ValueError("Docling returned zero non-empty unique chunks; do not index")
    return upsert_chunks(rows)
