"""Review format dan kelengkapan (Lapis A): hasil Tim A dipetakan ke item checklist bawaan.

Pemetaan (kontrak: ``docs/api/team-a-extraction.md`` bagian 5):

- ``format_check.items[].item_code`` dicocokkan dengan ``display_code`` item checklist aktif ber-``executor = team1_lapis_a``.
- Item yang tidak ada di hasil Lapis A menjadi ``Terjadi Kesalahan pada proses`` ("Item tidak ada pada hasil Lapis A").
- ``item_code`` yang tidak ada di checklist aktif diabaikan dan dicatat di log.
- Dipakai dua tahap: ``format_check`` (butir ``team1_lapis_a``) dan ``reference_table_check`` (IV.B-D); keduanya membaca
  ``format_check`` yang sama, masing-masing hanya untuk butir tahapnya.
- ``format_check`` bernilai ``None`` (mis. jalur cadangan): tahap ``dilewati`` (``StageSkipped`` di orkestrator), dan semua item
  ``team1_lapis_a`` menjadi ``Terjadi Kesalahan pada proses``.
"""
from __future__ import annotations

import logging
from typing import Any, Sequence

from app.schemas.result import ERROR_STATUS
from app.services.review.documents import FormatCheck, RabDocument, TorDocument

logger = logging.getLogger(__name__)

NOT_IN_RESULT = "Item tidak ada pada hasil Lapis A"
_SOURCES = {"TOR": "tor", "RAB": "rab"}


def _page(entry: dict[str, Any], source: str, tor: TorDocument | None, rab: RabDocument | None) -> int | None:
    """Halaman bukti: dari Tim A (``halaman``, mis. baris anggaran RAB), atau dicari dari kutipan di teks TOR/RAB per
    halaman (mis. identitas dan penandatangan RAB)."""
    page = entry.get("halaman")
    if isinstance(page, int) and not isinstance(page, bool) and page >= 1:
        return page
    document = tor if source == "tor" else rab
    return document.page_of(entry.get("kutipan"), entry.get("bagian")) if document is not None else None


def _evidence(bukti: Sequence[dict[str, Any]], tor: TorDocument | None = None, rab: RabDocument | None = None) -> list[dict[str, Any]]:
    evidence = []
    for entry in bukti:
        source = _SOURCES.get(str(entry.get("dokumen") or "").upper())
        if source is None:
            continue
        item = {"source": source, "section": entry.get("bagian"), "quote": entry.get("kutipan"), "page": _page(entry, source, tor, rab)}
        evidence.append({key: value for key, value in item.items() if value})
    return evidence


def run_format_check(format_check: FormatCheck, checklist_items: Sequence[dict[str, Any]],
                     tor: TorDocument | None = None, rab: RabDocument | None = None) -> list[dict[str, Any]]:
    """Satu ``ResultItem`` untuk tiap item ``team1_lapis_a``; ``format_check`` sudah diperiksa ``parse_format_check``.

    ``tor``/``rab``: untuk mencari halaman kutipan bukti TOR/RAB (``page_of``) yang halamannya tidak dicatat Tim A;
    tanpa itu bukti tersebut tanpa halaman.
    """
    by_code = format_check.by_code()
    wanted = {item.get("display_code") for item in checklist_items}
    for code in sorted(set(by_code) - wanted):
        logger.debug("Hasil Tim A memuat butir %s yang bukan butir tahap ini; diabaikan", code)
    results = []
    for item in checklist_items:
        found = by_code.get(item.get("display_code"))
        if found is None:
            results.append({"item_id": item["item_id"], "status": ERROR_STATUS, "explanation": "", "evidence": [],
                            "calculation": None, "error_reason": NOT_IN_RESULT})
            continue
        if found.status == ERROR_STATUS:
            result = {"item_id": item["item_id"], "status": ERROR_STATUS, "explanation": "", "evidence": [],
                      "calculation": None, "error_reason": found.alasan or "Pemeriksaan butir ini gagal"}
        else:
            result = {"item_id": item["item_id"], "status": found.status, "explanation": found.alasan,
                      "recommendation": found.saran, "evidence": _evidence(found.bukti, tor, rab), "calculation": None, "error_reason": None}
        if found.rincian:  # juga untuk butir yang tidak bisa diputuskan Tim A: barisnya menunjukkan yang perlu diperiksa
            result["detail_table"] = found.rincian
        results.append(result)
    return results
