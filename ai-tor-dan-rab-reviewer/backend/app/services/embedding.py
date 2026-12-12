"""Embedding service; model, prefixes and sequence length come from settings.

Dua cara, dipilih lewat ``EMBEDDING_API_URL``:

- Kosong: model ``EMBEDDING_MODEL_NAME`` dijalankan di proses ini (CPU, fp32, ~2,9 GB).
- Diisi: endpoint ``/v1/embeddings`` kompatibel OpenAI (mis. vLLM Komdigi) dengan model yang sama. Vektornya praktis
  sama dengan model lokal (cosine 0,9999 pada uji Nov 2026), jadi koleksi Qdrant yang ada tetap dipakai tanpa re-ingest.
  Teks dipotong di sini dengan tokenizer model (dari kanan, prefix tetap utuh) sampai ``EMBEDDING_MAX_SEQ_LENGTH``,
  sama dengan model lokal; ``truncate_prompt_tokens`` vLLM memotong dari kiri sehingga tidak dipakai.
  Potongan dikirim per ``EMBEDDING_API_BATCH_SIZE`` teks, paling banyak ``EMBEDDING_API_PARALLEL`` permintaan sekaligus
  (server melayani beberapa permintaan bersamaan); urutan vektor tetap urutan teks.
"""
from __future__ import annotations

import logging
import time
from functools import lru_cache
from typing import TYPE_CHECKING, Any, Sequence

import httpx

from app.core.config import settings
from app.services.llm.parallel import parallel_map

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

logger = logging.getLogger(__name__)

_SPECIAL_TOKENS = 2  # ruang untuk token khusus yang ditambahkan tokenizer, seperti pada model lokal
_RETRIES = 3


class EmbeddingError(RuntimeError):
    """Endpoint embedding gagal atau jawabannya tidak sesuai; pesannya aman ditampilkan di log."""


@lru_cache(maxsize=1)
def get_embedding_model() -> "SentenceTransformer":
    """Load the configured encoder once per worker process."""
    from sentence_transformers import SentenceTransformer  # imports torch; keep it out of processes that never embed

    # fp32: newer transformers load Qwen3's bf16 checkpoint as bf16, ~6x slower on CPU (bench Nov 2026);
    # fp32 on GPU too, so vectors from a Kaggle re-ingest match queries embedded on the CPU worker.
    model = SentenceTransformer(settings.EMBEDDING_MODEL_NAME).float()
    # encode() truncates to this many tokens from the right, so the prefix is always kept.
    model.max_seq_length = settings.EMBEDDING_MAX_SEQ_LENGTH
    return model


@lru_cache(maxsize=1)
def get_tokenizer() -> Any:
    """Tokenizer model embedding. Dengan endpoint, hanya tokenizer yang dimuat (beberapa MB), bukan modelnya."""
    if not settings.EMBEDDING_API_URL:
        return get_embedding_model().tokenizer
    from transformers import AutoTokenizer

    return AutoTokenizer.from_pretrained(settings.EMBEDDING_MODEL_NAME)


def _truncate(text: str) -> str:
    """Potong dari kanan sampai batas token model; teks pendek (perkiraan 3 karakter/token) tidak ditokenisasi."""
    limit = settings.EMBEDDING_MAX_SEQ_LENGTH - _SPECIAL_TOKENS
    if len(text) <= limit * 3:
        return text
    tokenizer = get_tokenizer()
    ids = tokenizer.encode(text, add_special_tokens=False)
    return text if len(ids) <= limit else tokenizer.decode(ids[:limit], skip_special_tokens=True)


def _post(batch: list[str]) -> list[list[float]]:
    headers = {"Authorization": f"Bearer {settings.EMBEDDING_API_KEY}"} if settings.EMBEDDING_API_KEY else {}
    url = settings.EMBEDDING_API_URL.rstrip("/") + "/embeddings"
    body = {"model": settings.EMBEDDING_API_MODEL, "input": batch}
    for attempt in range(1, _RETRIES + 1):
        try:
            response = httpx.post(url, json=body, headers=headers, timeout=settings.EMBEDDING_API_TIMEOUT_SECONDS)
            if response.status_code < 500 and response.status_code != 429:
                break
            problem = f"HTTP {response.status_code}"
        except httpx.TransportError as exc:
            problem = exc.__class__.__name__
        if attempt == _RETRIES:
            raise EmbeddingError(f"Endpoint embedding gagal: {problem}")
        logger.warning("Endpoint embedding: percobaan %d gagal (%s), diulang", attempt, problem)
        time.sleep(attempt)
    if response.status_code != 200:
        raise EmbeddingError(f"Endpoint embedding menolak permintaan: HTTP {response.status_code}")
    try:
        data = sorted(response.json()["data"], key=lambda item: item["index"])
        vectors = [[float(value) for value in item["embedding"]] for item in data]
    except (ValueError, KeyError, TypeError) as exc:
        raise EmbeddingError("Jawaban endpoint embedding tidak sesuai format") from exc
    if len(vectors) != len(batch) or any(len(vector) != settings.QDRANT_VECTOR_SIZE for vector in vectors):
        raise EmbeddingError(f"Endpoint embedding harus memberi {len(batch)} vektor {settings.QDRANT_VECTOR_SIZE} dimensi")
    return [_normalized(vector) for vector in vectors]


def _normalized(vector: list[float]) -> list[float]:
    norm = sum(value * value for value in vector) ** 0.5
    return [value / norm for value in vector] if norm else vector


def _encode_remote(texts: Sequence[str]) -> list[list[float]]:
    prepared = [_truncate(text) for text in texts]
    size = settings.EMBEDDING_API_BATCH_SIZE
    batches = [prepared[start:start + size] for start in range(0, len(prepared), size)]
    return [vector for vectors in parallel_map(_post, batches, settings.EMBEDDING_API_PARALLEL) for vector in vectors]


def _encode(texts: Sequence[str], batch_size: int | None = None) -> list[list[float]]:
    if settings.EMBEDDING_API_URL:
        return _encode_remote(texts)
    kwargs = {"batch_size": batch_size} if batch_size else {}
    vectors = get_embedding_model().encode(list(texts), normalize_embeddings=True, show_progress_bar=False, **kwargs)
    return vectors.tolist()


def embed_passages(texts: Sequence[str]) -> list[list[float]]:
    if not texts:
        return []
    return _encode([settings.EMBEDDING_PASSAGE_PREFIX + t for t in texts], settings.EMBEDDING_BATCH_SIZE)


def embed_query(text: str) -> list[float]:
    return _encode([settings.EMBEDDING_QUERY_PREFIX + text])[0]
