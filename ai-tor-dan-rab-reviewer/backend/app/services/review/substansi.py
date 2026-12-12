"""Penilaian substansi: membagi item ke LLM Tim A atau Tim B.

- Butir TOR bawaan I.M-I.R: LLM Tim A (``tim_a``).
- Item buatan ROCAN ``llm`` (mis. keselarasan TOR dan RAB): LLM Tim B tanpa dokumen acuan (``tim_b``).
- Item ``llm_rag``: LLM Tim B dengan potongan dokumen acuan hasil retrieval. Hanya bila pencarian itu sendiri gagal
  hasilnya ``Terjadi Kesalahan pada proses`` dengan alasan yang jelas. Pencarian yang tidak menghasilkan potongan
  bukan error: item dinilai dari bukti TOR.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Sequence

from app.core.config import get_settings
from app.schemas.result import ERROR_STATUS
from app.services.llm import LLMClient, merge_traces, parallel_map
from app.services.review import tim_a, tim_b
from app.services.review.documents import RabDocument, TorDocument, TorIdentity
from app.services.review.references import Reference
from app.services.review.tim_a_criteria import TIM_A_CRITERIA

TOR_MISSING = "TOR tidak berhasil diekstrak"
RAG_UNAVAILABLE = "Pencarian dokumen acuan belum tersedia"
NO_EXECUTOR = "Belum ada pelaksana yang memeriksa item ini"


def is_tim_a_item(item: dict[str, Any]) -> bool:
    return bool(item.get("builtin")) and item.get("display_code") in TIM_A_CRITERIA


def _error(item: dict[str, Any], reason: str) -> dict[str, Any]:
    return {"item_id": item["item_id"], "status": ERROR_STATUS, "explanation": "", "recommendation": "",
            "evidence": [], "calculation": None, "error_reason": reason}


def run_substance(
    items: Sequence[dict[str, Any]], tor: TorDocument | None, rab: RabDocument | None, snapshot: dict[str, Any],
    client_a: LLMClient | None, client_b: LLMClient | None,
    references: Mapping[str, Sequence[Reference]] | None = None, retrieval_errors: Mapping[str, str] | None = None,
    trace: dict[str, Any] | None = None, tor_identity: TorIdentity | None = None,
) -> list[dict[str, Any]]:
    """Satu hasil untuk setiap item yang dikirim. Kegagalan satu item tidak menggagalkan yang lain.

    ``references``: item_id -> potongan acuan. ``retrieval_errors``: item_id -> alasan pencarian acuannya gagal.
    ``trace``: diisi jawaban mentah model per item (Tim B) atau per bagian (Tim A), untuk ``provenance``.
    ``tor_identity``: identitas RO hasil parsing TOR, untuk prompt Tim A.
    """
    tim_a_items = [item for item in items if is_tim_a_item(item)]
    tim_b_items = [item for item in items if not is_tim_a_item(item) and tim_b.is_tim_b_item(item)]
    results: list[dict[str, Any]] = []
    unsearched = [item for item in tim_b_items if item["item_id"] in (retrieval_errors or {})]
    results += [_error(item, retrieval_errors[item["item_id"]]) for item in unsearched]
    tim_b_items = [item for item in tim_b_items if item not in unsearched]
    if tor is None:
        results += [_error(item, TOR_MISSING) for item in tim_a_items]
        # item yang hanya memeriksa RAB tidak bergantung pada TOR
        needs_tor = [item for item in tim_b_items if (item.get("applies_to") or "tor") != "rab"]
        results += [_error(item, TOR_MISSING) for item in needs_tor]
        tim_b_items = [item for item in tim_b_items if item not in needs_tor]
    # Tim A dan Tim B memakai server berbeda, jadi dijalankan bersamaan; hasil dan jejak tetap Tim A lalu Tim B.
    teams = []
    if tor is not None:
        teams.append(lambda local: tim_a.review_tim_a(tim_a_items, tor, snapshot, rab, client_a, local, tor_identity))
    teams.append(lambda local: tim_b.review_tim_b(tim_b_items, tor, rab, snapshot, client_b, references, local))

    def run(team):
        local: dict[str, Any] = {}
        return team(local), local

    done = parallel_map(run, teams, 2 if get_settings().LLM_MAX_PARALLEL > 1 else 1)  # 1 = semuanya berurutan seperti dulu
    merge_traces(trace, (local for _, local in done))
    results += [result for team_results, _ in done for result in team_results]
    handled = {result["item_id"] for result in results}
    for item in items:
        if item["item_id"] in handled:
            continue
        results.append(_error(item, RAG_UNAVAILABLE if item.get("method") == "llm_rag" else NO_EXECUTOR))
    return results
