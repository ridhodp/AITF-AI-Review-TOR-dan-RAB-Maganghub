"""Kontrak fungsi modul ingestion TOR/RAB milik Tim A.

``extract()`` dikerjakan oleh ``app.services.ingestion_tor_rab.tima``, yang memanggil kode Tim A di
``backend/third_party/tima``. ``index()`` masih stub dan tidak dipanggil backend (K-27).
Aplikasi hanya boleh bergantung pada signature dan bentuk data yang didokumentasikan di sini.

Kontrak resmi: `docs/api/team-a-extraction.md` (versi 2.0). Pembacanya di aplikasi:
`app.services.review.documents.parse_extraction`; periksa keluaran dengan
`python scripts/check_extraction.py`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.services.reference_tables.builtin import TableFile

_NOT_IMPLEMENTED_MSG = (
    "Modul ingestion_tor_rab belum diimplementasikan. "
    "Fungsi ini adalah kontrak antar-tim yang harus diisi oleh Tim 1."
)  # hanya untuk index()


def extract(tor_path: str, rab_path: str, tables: list[TableFile] | None = None) -> dict[str, Any]:
    """Ekstraksi TOR dan RAB menjadi satu dict hasil.

    Args:
        tor_path: path berkas PDF TOR di storage aplikasi.
        rab_path: path berkas PDF RAB di storage aplikasi.
        tables: tabel SBM/BAS untuk IV.B/IV.C (``reference_tables.versions.tables_in_use``); ``None`` = yang sedang dipakai.

    Returns:
        dict dengan bentuk::

            {
              "schema_version": "2.0",
              "tor": [{"section_title": str, "context": str}, ...] | None,
              "rab": {"parser_version", "metadata", "struktur", "peringatan"} | None,
              "format_check": {"ruleset_version", "items": [...], "peringatan": [...]} | None,
              "extraction_path": "team1" | "docling_fallback",
              "warnings": ["string", ...]
            }

    Catatan kontrak:
        - Dokumen yang gagal diekstrak bernilai ``None`` dengan alasan di ``warnings``;
          lempar exception hanya bila keduanya gagal.
        - Pemilihan jalur ekstraksi utama vs cadangan (Docling) adalah urusan
          internal modul ini; pemanggil tidak memilih jalur.
        - Kegagalan total dinyatakan dengan melempar exception. Pemanggil
          menandai Run_Review `gagal` dan memberi tahu ROCAN.
        - Identitas pengguna (NIP, nama, email) tidak boleh dipakai di dalam
          modul ini.
    """
    from app.services.ingestion_tor_rab.tima import extract_documents  # impor malas: kode Tim A besar

    return extract_documents(tor_path, rab_path, tables)


def index(review_request_id: str, extracted: dict[str, Any]) -> dict[str, Any]:
    """Chunk, embed, dan upsert hasil ekstraksi ke Qdrant collection `tor_rab`.

    Args:
        review_request_id: UUID Review_Request sebagai penanda payload.
        extracted: keluaran `extract()`.

    Returns:
        dict::

            {"collection": "tor_rab", "points_upserted": int}

    Catatan kontrak:
        - Idempoten: pemanggilan ulang untuk `review_request_id` yang sama
          menimpa titik lama (point id deterministik dari
          `review_request_id:source:chunk_index`).
        - Payload wajib tiap titik: `review_request_id`, `source` (`tor`/`rab`),
          `page`, `block_id`, `chunk_index`.
        - Pemanfaatan chunk TOR sebagai query retrieval masih wacana dan belum
          menjadi bagian alur resmi tahap T5.
    """
    raise NotImplementedError(_NOT_IMPLEMENTED_MSG)
