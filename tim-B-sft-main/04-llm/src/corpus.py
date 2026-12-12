"""Corpus-backed adapters for the Kaggle demo.

Demo-only. Production retrieval stays with the Top-K TOR/reference service and
PostgreSQL; this module exists so the notebook can run end-to-end on a private
Kaggle dataset without those services.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .adapter import DatabaseAdapter, RetrievalAdapter
from .schemas import CriterionSpec, EvidenceItem, RabItem, RuleResult

TOKEN_RE = re.compile(r"[a-z0-9]+")
STOPWORDS = {
    "dan", "yang", "untuk", "dengan", "pada", "dari", "dalam", "atau", "ini",
    "itu", "adalah", "akan", "tidak", "telah", "juga", "serta", "oleh", "ke",
    "di", "sebagai", "sesuai", "bagi", "agar", "dapat", "harus", "jika",
}


def tokenize(text: str) -> list[str]:
    return [t for t in TOKEN_RE.findall((text or "").lower()) if t not in STOPWORDS and len(t) > 2]


def load_chunks(path: str | Path) -> list[dict]:
    rows = []
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def checklist_to_specs(checklist: dict) -> tuple[list[CriterionSpec], list[CriterionSpec]]:
    screening1 = [
        CriterionSpec(
            criterion_id=item["criterion_id"],
            question=item["question"],
            rubric=item["rubric"],
            required_roles=list(item.get("required_roles") or ["TOR"]),
        )
        for item in checklist.get("screening1", [])
    ]
    screening2 = [
        CriterionSpec(
            criterion_id=item["criterion_id"],
            question=item["question"],
            rubric=item["rubric"],
            required_roles=list(item.get("required_roles") or ["TOR"]),
            retrieval_query=item.get("retrieval_query", ""),
        )
        for item in checklist.get("screening2", [])
    ]
    return screening1, screening2


class BM25Index:
    def __init__(self, documents: list[list[str]], k1: float = 1.4, b: float = 0.75):
        self.documents = documents
        self.k1, self.b = k1, b
        self.freqs = [Counter(doc) for doc in documents]
        self.lengths = [len(doc) for doc in documents]
        self.average = (sum(self.lengths) / len(self.lengths)) if self.lengths else 0.0
        df: Counter = Counter()
        for doc in documents:
            df.update(set(doc))
        total = len(documents) or 1
        self.idf = {term: math.log(1 + (total - count + 0.5) / (count + 0.5)) for term, count in df.items()}

    def search(self, query: str, limit: int) -> list[tuple[int, float]]:
        terms = tokenize(query)
        if not terms or not self.documents:
            return []
        scored = []
        for index, freq in enumerate(self.freqs):
            length = self.lengths[index] or 1
            score = 0.0
            for term in terms:
                tf = freq.get(term, 0)
                if not tf:
                    continue
                denom = tf + self.k1 * (1 - self.b + self.b * length / (self.average or 1))
                score += self.idf.get(term, 0.0) * tf * (self.k1 + 1) / denom
            if score > 0:
                scored.append((index, score))
        scored.sort(key=lambda pair: pair[1], reverse=True)
        return scored[:limit]


class EmbeddingIndex:
    """Optional dense index. Requires sentence-transformers."""

    def __init__(self, texts: list[str], model_name: str = "intfloat/multilingual-e5-small", batch_size: int = 32):
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model_name)
        self.matrix = self.model.encode(
            [f"passage: {text}" for text in texts],
            batch_size=batch_size, normalize_embeddings=True, show_progress_bar=False,
        )

    def search(self, query: str, limit: int) -> list[tuple[int, float]]:
        vector = self.model.encode([f"query: {query}"], normalize_embeddings=True)[0]
        scores = self.matrix @ vector
        order = scores.argsort()[::-1][:limit]
        return [(int(i), float(scores[i])) for i in order if scores[i] > 0]


class CorpusRetrievalAdapter(RetrievalAdapter):
    """Search TOR chunks and reference/RAB chunks from a flat corpus."""

    def __init__(
        self,
        chunks: list[dict],
        top_k_tor: int = 5,
        top_k_reference: int = 6,
        top_k_rab: int = 4,
        use_embeddings: bool = False,
        embedding_model: str = "intfloat/multilingual-e5-small",
    ):
        self.top_k_tor = top_k_tor
        self.top_k_reference = top_k_reference
        self.top_k_rab = top_k_rab
        self._tor = [c for c in chunks if c.get("role") == "TOR"]
        self._reference = [c for c in chunks if c.get("role") == "REFERENCE"]
        self._rab = [c for c in chunks if c.get("role") == "RAB"]
        self._indexes: dict[str, BM25Index | EmbeddingIndex] = {}
        self._use_embeddings = use_embeddings
        self._embedding_model = embedding_model

    def _index(self, name: str, chunks: list[dict]) -> BM25Index | EmbeddingIndex:
        if name not in self._indexes:
            if self._use_embeddings:
                self._indexes[name] = EmbeddingIndex(
                    [c.get("text", "") for c in chunks], model_name=self._embedding_model
                )
            else:
                self._indexes[name] = BM25Index([tokenize(c.get("text", "")) for c in chunks])
        return self._indexes[name]

    def _to_evidence(self, chunks: list[dict], hits: list[tuple[int, float]], prefix: str) -> list[EvidenceItem]:
        items = []
        for rank, (index, score) in enumerate(hits, 1):
            chunk = chunks[index]
            items.append(EvidenceItem(
                evidence_id=chunk.get("chunk_id") or f"{prefix}{rank}",
                chunk_id=chunk.get("chunk_id", ""),
                document_id=chunk.get("document_id", ""),
                document_version_id=chunk.get("document_version_id", ""),
                rank=rank,
                score=round(float(score), 6),
                text=chunk.get("text", ""),
                source_file=chunk.get("source_file", ""),
                page_numbers=list(chunk.get("page_numbers") or []),
                headings=list(chunk.get("headings") or []),
                role=chunk.get("role", "REFERENCE"),
                authority=chunk.get("authority", "final"),
                applicability=chunk.get("applicability", "confirmed"),
            ))
        return items

    def search_tor(self, query: str, review_id: str, top_k: int = 5) -> list[EvidenceItem]:
        limit = min(top_k or self.top_k_tor, self.top_k_tor)
        hits = self._index("tor", self._tor).search(query, limit)
        return self._to_evidence(self._tor, hits, "TOR")

    def search_reference(self, query: str, top_k: int = 6) -> list[EvidenceItem]:
        limit = min(top_k or self.top_k_reference, self.top_k_reference)
        hits = self._index("reference", self._reference).search(query, limit)
        return self._to_evidence(self._reference, hits, "REF")

    def search_rab(self, query: str, top_k: int = 4) -> list[EvidenceItem]:
        limit = min(top_k or self.top_k_rab, self.top_k_rab)
        hits = self._index("rab", self._rab).search(query, limit)
        return self._to_evidence(self._rab, hits, "RAB")


class ChecklistDatabaseAdapter(DatabaseAdapter):
    def __init__(
        self,
        screening1: list[CriterionSpec] | None = None,
        screening2: list[CriterionSpec] | None = None,
        rab_items: list[RabItem] | None = None,
        rule_results: list[RuleResult] | None = None,
    ):
        self._screening1 = screening1 or []
        self._screening2 = screening2 or []
        self._rab = rab_items or []
        self._rules = rule_results or []

    def get_checklist(self, screening: str) -> list[CriterionSpec]:
        return self._screening1 if screening == "screening1" else self._screening2

    def get_rab_items(self, review_id: str) -> list[RabItem]:
        return self._rab

    def get_rule_results(self, review_id: str) -> list[RuleResult]:
        return self._rules


@dataclass
class Corpus:
    chunks: list[dict]
    screening1: list[CriterionSpec]
    screening2: list[CriterionSpec]
    manifest: dict


def load_corpus(directory: str | Path) -> Corpus:
    directory = Path(directory)
    checklist = json.loads((directory / "checklist.json").read_text(encoding="utf-8"))
    screening1, screening2 = checklist_to_specs(checklist)
    manifest_path = directory / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    return Corpus(
        chunks=load_chunks(directory / "chunks.jsonl"),
        screening1=screening1,
        screening2=screening2,
        manifest=manifest,
    )
