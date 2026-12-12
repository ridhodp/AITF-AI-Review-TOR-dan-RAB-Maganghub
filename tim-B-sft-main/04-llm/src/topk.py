"""Retrieval adapter over Top-K files exported by the retrieval team (sft.zip).

Files (one list of query entries each):
  tor_s1_substansi.json                 TOR hits, Screening 1 queries (GEN-*)
  acuan_s1_substansi_docling_kepmen.json reference hits, Screening 1 queries
  tor_s2_kategori.json                  TOR hits, Screening 2 queries (KAT-K1..K4)
  acuan_s2_kategori_docling_kepmen.json reference hits, Screening 2 queries

The adapter replays these hits; it does not search. It maps our criterion IDs to
the retrieval team's query IDs. Hits carry no RAB channel, so RAB criteria get none.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .adapter import DatabaseAdapter, RetrievalAdapter
from .schemas import CriterionSpec, EvidenceItem, RabItem, RuleResult

TOR_FILES = ("tor_s1_substansi.json", "tor_s2_kategori.json")
REF_FILES = ("acuan_s1_substansi_docling_kepmen.json", "acuan_s2_kategori_docling_kepmen.json")

# Our checklist IDs (XLSX "Screening satu") -> retrieval team query IDs, matched by question text.
S1_QUERY_MAP = {
    "II.A.1": "GEN-II.A.1",
    "II.C.1": "GEN-II.B.1",
    "II.C.2": "GEN-II.B.2",
}
S1_ROLES = {
    "II.A.1": ["TOR", "REFERENCE"],
    "II.C.1": ["TOR"],
    "II.C.2": ["TOR", "REFERENCE"],
}
S2_CATEGORY_GROUPS = {1: ["KAT-K1"], 2: ["KAT-K2"], 3: ["KAT-K3"], 4: ["KAT-K4"]}


def _load(directory: Path, names: tuple[str, ...]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for name in names:
        path = directory / name
        if path.exists():
            for entry in json.loads(path.read_text(encoding="utf-8")):
                out[entry["query_id"]] = entry
    return out


def _pages(value) -> list[int]:
    if isinstance(value, list):
        return [int(p) for p in value]
    return []


@dataclass
class TopKBundle:
    directory: Path
    tor: dict[str, dict]
    reference: dict[str, dict]

    @property
    def tor_meta(self) -> dict:
        first = next(iter(self.tor.values()), {})
        return first.get("tor", {})

    @property
    def review_id(self) -> str:
        key = self.tor_meta.get("file", "") or "REV-TOPK"
        return key.split(" ")[0]

    def describe(self) -> dict:
        any_tor = next(iter(self.tor.values()), {})
        any_ref = next(iter(self.reference.values()), {})
        return {
            "tor_file": self.tor_meta.get("file", ""),
            "tor_title": self.tor_meta.get("judul", ""),
            "tor_retrieval": {k: any_tor.get(k) for k in ("chunking", "metode", "top_k_n")},
            "reference_retrieval": {k: any_ref.get(k) for k in ("dokumen", "chunking", "metode", "embedding", "top_k_n")},
            "queries": sorted(set(self.tor) | set(self.reference)),
        }


def load_topk(directory: str | Path) -> TopKBundle:
    directory = Path(directory)
    return TopKBundle(directory, _load(directory, TOR_FILES), _load(directory, REF_FILES))


def topk_checklist(bundle: TopKBundle, screening1: list[CriterionSpec]) -> tuple[list[CriterionSpec], list[CriterionSpec]]:
    """S1: our XLSX criteria that have Top-K hits. S2: the 4 'Screening 2 baru' categories."""
    s1 = []
    for spec in screening1:
        if spec.criterion_id in S1_QUERY_MAP:
            s1.append(CriterionSpec(spec.criterion_id, spec.question, spec.rubric,
                                    list(S1_ROLES[spec.criterion_id])))
    s2 = []
    for qid in [q for group in S2_CATEGORY_GROUPS.values() for q in group]:
        entry = bundle.tor.get(qid) or bundle.reference.get(qid) or {}
        question = entry.get("query", "")
        rubric = entry.get("query_tor") or question
        s2.append(CriterionSpec(qid, question, rubric, ["TOR"]))
    return s1, s2


class TopKFileRetrievalAdapter(RetrievalAdapter):
    """Replay Top-K hits keyed by query text of the checklist criterion."""

    def __init__(self, bundle: TopKBundle, screening1: list[CriterionSpec], screening2: list[CriterionSpec]):
        self.bundle = bundle
        self.top_k_tor = max((len(e["top_k"]) for e in bundle.tor.values()), default=0)
        self.top_k_reference = max((len(e["top_k"]) for e in bundle.reference.values()), default=0)
        self.top_k_rab = 0
        self._query_to_id: dict[str, str] = {}
        for spec in screening1:
            if spec.criterion_id in S1_QUERY_MAP:
                self._query_to_id[spec.question] = S1_QUERY_MAP[spec.criterion_id]
        for spec in screening2:
            self._query_to_id[spec.question] = spec.criterion_id

    def query_id_for(self, query: str) -> str:
        return self._query_to_id.get(query, "")

    def _evidence(self, entry: dict | None, role: str, prefix: str) -> list[EvidenceItem]:
        if not entry:
            return []
        source = entry.get("tor", {}).get("file") if role == "TOR" else entry.get("dokumen", "")
        items = []
        for hit in entry["top_k"]:
            rank = int(hit["peringkat"])
            chunk_ref = hit.get("section_id") or f"chunk-{hit.get('chunk_index')}"
            items.append(EvidenceItem(
                evidence_id=f"{prefix}{rank}",
                chunk_id=f"{chunk_ref}#{rank}",
                document_id=source or "",
                document_version_id="",
                rank=rank,
                score=float(hit.get("skor", 0.0)),
                text=hit.get("teks", ""),
                source_file=source or "",
                page_numbers=_pages(hit.get("halaman")),
                headings=[hit["bagian"]] if hit.get("bagian") else [],
                role=role,
                authority="object" if role == "TOR" else ("draft" if "draft" in (source or "").lower() else "final"),
                applicability="confirmed",
            ))
        return items

    def search_tor(self, query: str, review_id: str, top_k: int = 5) -> list[EvidenceItem]:
        return self._evidence(self.bundle.tor.get(self.query_id_for(query)), "TOR", "TOR")[:top_k]

    def search_reference(self, query: str, top_k: int = 6) -> list[EvidenceItem]:
        return self._evidence(self.bundle.reference.get(self.query_id_for(query)), "REFERENCE", "REF")[:top_k]


class TopKDatabaseAdapter(DatabaseAdapter):
    def __init__(self, screening1: list[CriterionSpec], screening2: list[CriterionSpec]):
        self._s1, self._s2 = screening1, screening2

    def get_checklist(self, screening: str) -> list[CriterionSpec]:
        return self._s1 if screening == "screening1" else self._s2

    def get_rab_items(self, review_id: str) -> list[RabItem]:
        return []

    def get_rule_results(self, review_id: str) -> list[RuleResult]:
        return []
