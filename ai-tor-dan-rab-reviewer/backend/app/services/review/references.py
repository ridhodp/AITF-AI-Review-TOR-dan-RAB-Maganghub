"""Dokumen acuan yang dicari untuk item ``llm_rag`` (Qdrant ``doc_acuan``).

Item ``llm_rag`` berkode II.A.1, II.B.1, II.B.2 memakai Screening 1 apa adanya (query, jenis acuan, dan butir tanpa acuan
dari ``CHECKLISTS_SCREENING1``). Item lain memakai bagian TOR pilihan ROCAN sebagai *query* (PRD K-27).
Kategorisasi memakai Screening 2 sebagai konteks. Sebuah potongan acuan membawa judul dokumen, jalur judul bagian, dan
nomor halaman, sehingga jawaban model dapat ditelusuri.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping, Sequence

from app.core.config import settings
from app.services.retrieval.config import CHECKLISTS_SCREENING1
from app.services.retrieval.rujukan_tor import RUJUKAN_SLOT, item_rujukan
from app.services.retrieval.retrieval_screening1 import pencari_acuan, screening1
from app.services.retrieval.retrieval_screening2 import run_semua_kategori, screening2
from app.services.review.documents import TorDocument
from app.services.review.sections import ALL_TOR, TOR_SECTIONS

Search = Callable[..., list[dict[str, Any]]]

CATEGORY_REFERENCES = 2  # potongan acuan per kategori di prompt kategorisasi
CATEGORY_REFERENCE_CHARS = 500  # konteks model 16K token: acuan tidak boleh mendesak TOR


@dataclass(frozen=True)
class Reference:
    chunk_id: str
    document_id: str | None
    title: str
    section: str
    pages: tuple[int, ...]
    text: str
    score: float
    category: str | None = None
    number: str | None = None


def from_hit(hit: dict[str, Any]) -> Reference:
    payload: dict[str, Any] = hit["payload"]
    pages = tuple(page for page in (payload.get("page_numbers") or []) if isinstance(page, int))
    headings = [str(h) for h in payload.get("headings") or [] if str(h).strip()]
    return Reference(
        chunk_id=hit["chunk_id"], document_id=str(payload["document_id"]) if payload.get("document_id") else None,
        title=str(payload.get("title") or "Dokumen acuan"), section=" > ".join(headings), pages=pages,
        text=payload.get("chunk_text") or payload.get("text") or "", score=hit["skor"] if hit["skor"] is not None else 0.0,
        category=payload.get("category"), number=payload.get("number"),
    )


def _rows(sections) -> list[dict[str, Any]]:
    """Baris ekstraktor seperti yang dibaca ``Screener.prepare``."""
    return [{"section_title": section.title, "context": section.text, "type": section.type, "page_numbers": list(section.pages)}
            for section in sections]


def _rujukan(hit: dict[str, Any]) -> bool:
    """Item slot rujukan II.A.1; aturannya di ``rujukan_tor.item_rujukan`` (sama dengan adaptor_llm)."""
    return item_rujukan(hit)


def _top_hits(result: dict[str, Any] | None, limit: int, rujukan_slot: int = 0,
              min_score: float | None = None) -> list[dict[str, Any]]:
    """``top_k`` semua chunk TOR satu butir -> potongan acuan unik.

    Narasi: skor tertinggi per potongan, urut skor, di bawah ``min_score`` dibuang. Rujukan: paling banyak
    ``rujukan_slot`` potongan (urut kemunculan, yang sudah terpilih sebagai narasi dilewati), selalu di posisi terakhir
    dan tidak terkena ``min_score``. Ada rujukan -> (limit - rujukan) narasi + rujukan.
    """
    best: dict[str, dict[str, Any]] = {}
    rujukan: dict[str, dict[str, Any]] = {}
    for query in (result or {}).get("hasil_per_chunk_tor", []):
        for chunk in query["chunk_tor"]:
            for hit in chunk.get("top_k", []):
                if _rujukan(hit):
                    rujukan.setdefault(hit["id"], hit)
                elif hit["id"] not in best or hit["skor"] > best[hit["id"]]["skor"]:
                    best[hit["id"]] = hit
    narasi = sorted((hit for hit in best.values() if min_score is None or hit["skor"] >= min_score), key=lambda hit: -hit["skor"])
    rujukan_slot = min(rujukan_slot, limit)
    kept = {hit["id"] for hit in narasi[:limit - rujukan_slot]}  # narasi yang pasti terpilih
    slot = [hit for hit_id, hit in rujukan.items() if hit_id not in kept][:rujukan_slot]
    taken = {hit["id"] for hit in slot}
    return [hit for hit in narasi if hit["id"] not in taken][:limit - len(slot)] + slot


def _screening1_butir(code: str, tor: TorDocument, screener: Any = None) -> list[Reference]:
    """Butir bawaan Screening 1: pencarian section lewat judul atas seluruh TOR, sama dengan versi eksperimen."""
    checklist = CHECKLISTS_SCREENING1[code]
    if not checklist.get("acuan"):
        return []  # butir ini dinilai dari TOR saja
    if screener is None:
        # Dibuat per pencarian agar jenis dokumen yang baru diunggah ikut terbaca; model dan koneksi dipakai bersama.
        base = pencari_acuan()
        screener = screening1(checklists={code: checklist}, client=base.client, embedder=base.embedder)
    result = screener.run(screener.prepare(_rows(tor.sections), "TOR"), [code]).get(code)
    if result and result.get("error"):
        raise RuntimeError(result["error"])
    # Narasi tersaring RAG_MIN_SCORE; slot rujukan (II.A.1) tetap ikut di posisi terakhir.
    hits = _top_hits(result, settings.RAG_TOP_K, rujukan_slot=RUJUKAN_SLOT, min_score=settings.RAG_MIN_SCORE)
    if not hits:
        return []
    # Keluaran screening tidak memuat id dokumen dan nomor aturan; diambil dari payload potongannya.
    payloads = _payloads(screener, [hit["id"] for hit in hits])
    return [from_hit({"chunk_id": hit["id"], "skor": hit["skor"], "payload": payloads.get(hit["id"], {})}) for hit in hits]


def _payloads(screener: Any, ids: Sequence[str]) -> dict[str, dict[str, Any]]:
    """Payload Qdrant potongan hasil screening, per id."""
    points = screener.client.retrieve(screener.cfg.acuan_collection, ids=[int(i) if i.isdigit() else i for i in ids],
                                      with_payload=True)
    return {str(point.id): point.payload or {} for point in points}


def _search_screening1(rows: list[dict[str, str]], **kwargs: Any) -> list[dict[str, Any]]:
    return pencari_acuan().search("TOR", rows, **kwargs)


def retrieve_for_item(item: dict[str, Any], tor: TorDocument, fiscal_year: int | None, search: Search = _search_screening1,
                      screener: Any = None) -> list[Reference]:
    """Potongan acuan untuk satu item.

    Butir di ``CHECKLISTS_SCREENING1`` mengikuti konfigurasi screening (``tor_sections`` dan ``reference_types`` item tidak
    dipakai). Item lain: query dari bagian TOR yang dipilih, dibatasi jenis dokumen yang dipilih ROCAN.
    """
    if item.get("display_code") in CHECKLISTS_SCREENING1:
        return _screening1_butir(item["display_code"], tor, screener)
    requirements = item.get("evidence_requirements") or {}
    selection = tor.select(requirements.get("tor_sections") or [ALL_TOR])
    hits = search(_rows(selection.sections), categories=requirements.get("reference_types") or None,
                  fiscal_year=fiscal_year, limit=settings.RAG_TOP_K)
    return [ref for ref in map(from_hit, hits) if ref.score >= settings.RAG_MIN_SCORE]


# Bagian TOR yang dipakai mencari dokumen acuan kategori: bagian yang biasanya memuat ciri kategori.
_DEFAULT_CATEGORY_SECTIONS = ("rincian_output", "latar_belakang", "gambaran_umum")


def screening2_checklists(categories: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """Konfigurasi Screening 2 untuk mesin pencarian acuan Tim B, dari data halaman Kategori.

    Hanya kategori strategis yang punya jenis dokumen acuan. ``queries`` = kata kunci judul bagian TOR
    ``_DEFAULT_CATEGORY_SECTIONS`` (``rincian output`` = sampul TOR, seperti konfigurasi Tim B).
    """
    checklists: dict[str, dict[str, Any]] = {}
    for number, row in enumerate(categories, start=1):
        types = list(row.get("reference_types") or [])
        if row.get("is_fallback") or not types:
            continue
        keys = [key for key in _DEFAULT_CATEGORY_SECTIONS if key in TOR_SECTIONS]
        queries = {key.upper(): "rincian output" if key == "rincian_output" else ", ".join(TOR_SECTIONS[key][1]) for key in keys}
        checklists[row["code"]] = {"kategori": number, "acuan": types, "teks": row.get("name") or "",
                                   "queries": queries}
    return checklists


def _pages(value: Any) -> list[int]:
    """``halaman`` hasil pencarian (satu angka, atau ``[awal, akhir]``) sebagai daftar halaman unik."""
    values = value if isinstance(value, (list, tuple)) else [value]
    return list(dict.fromkeys(page for page in values if isinstance(page, int)))


def retrieve_for_categories(categories: Sequence[Mapping[str, Any]], tor: TorDocument, screener: Any = None) -> dict[str, list[dict[str, Any]]]:
    """Screening 2 untuk kategori yang punya jenis dokumen acuan: kode -> potongan teratas (judul, bagian, halaman, skor,
    teks, dan id dokumen agar ROCAN bisa membuka berkasnya)."""
    wanted = screening2_checklists(categories)
    if not wanted:
        return {}
    # Dibuat per review: Screener membaca daftar kategori acuan yang ada saat dibuat, jadi perubahan dokumen langsung terbaca.
    screener = screener or screening2(checklists=wanted)
    context = screener.prepare(_rows(tor.sections), "TOR")  # apa adanya: judul section dipakai untuk mencari
    found: dict[str, list[dict[str, Any]]] = {}
    for code, result in run_semua_kategori(screener, context)["screening2"]["dicek"].items():
        top = _top_hits(result, CATEGORY_REFERENCES)
        if top:
            found[code] = [{"id": hit["id"], "title": hit["dokumen"], "section": hit["bagian"],
                            "pages": _pages(hit.get("halaman")), "score": hit.get("skor"),
                            "text": hit["text"][:CATEGORY_REFERENCE_CHARS]} for hit in top]
    if found:
        payloads = _payloads(screener, list({hit["id"] for hits in found.values() for hit in hits}))
        for hit in (hit for hits in found.values() for hit in hits):
            hit["document_id"] = payloads.get(hit["id"], {}).get("document_id")
    return found
