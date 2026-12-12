"""Pydantic schema tabel acuan SBM/BAS (halaman Dokumen Acuan, ROCAN)."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class ReferenceTableWarning(BaseModel):
    kode: str
    judul: str
    penjelasan: str
    jumlah: int
    lokasi: list[str]
    halaman: list[int]


class ReferenceTableResponse(BaseModel):
    """Satu versi tabel. ``id`` berbentuk ``bawaan-sbm-2027``/``bawaan-bas`` untuk tabel bawaan sistem.

    ``status``: ``pending``/``processing`` (diekstrak), ``draft`` (perlu diperiksa), ``active`` (dipakai pemeriksaan),
    ``failed``. Per jenis dan tahun ada satu tabel aktif dan paling banyak satu calon penggantinya.
    """

    id: str
    table_type: Literal["sbm", "bas"]
    fiscal_year: int | None
    legal_basis: str
    status: str
    is_builtin: bool
    filename: str | None
    row_count: int
    warnings: list[ReferenceTableWarning]
    error_message: str | None
    uploaded_at: datetime | None
    activated_at: datetime | None
    # Hanya untuk versi aktif unggahan ROCAN: tabel yang dipakai pemeriksaan bila versi ini dihapus.
    replacement: str | None = None


class ReferenceTableRowResponse(BaseModel):
    """Baris isi tabel. SBM: ``no``, ``uraian``, ``satuan``, ``besaran``; BAS: ``kode_akun``, ``uraian``."""

    values: dict[str, str]
    source_page: int | None
