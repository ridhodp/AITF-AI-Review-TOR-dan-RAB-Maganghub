"""Bagian "Metode Pelaksanaan" TOR, bukti TOR untuk IV.A.1 (keterkaitan TOR dan RAB).

ROCAN menilai IV.A.1 dengan membandingkan kegiatan di bagian berjudul persis "Metode Pelaksanaan" dengan komponen RAB,
jadi hanya bagian itu yang dikirim ke LLM sebagai bukti TOR.

Bagian dibaca dari teks per halaman TOR (``tor_halaman``, lihat ``page_sections``), bukan dari ``sections`` ekstraktor:
ekstraktor bisa memisahkan subjudul Metode Pelaksanaan menjadi bagian sendiri sehingga isinya terbaca kosong.
"""
from __future__ import annotations

from app.services.review import page_sections
from app.services.review.documents import TorDocument, TorSection

TITLE = "Metode Pelaksanaan"


def find_section(tor: TorDocument) -> TorSection | None:
    """Bagian "Metode Pelaksanaan" dari teks halaman; ``None`` bila TOR tidak memuatnya."""
    return page_sections.find_section(tor, TITLE)
