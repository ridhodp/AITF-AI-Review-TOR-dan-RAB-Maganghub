"""Versi tabel acuan: tabel yang dipakai pemeriksaan, aktivasi, dan penghapusan.

SBM unik per tahun anggaran dan BAS satu untuk semua tahun. Untuk tiap jenis dan tahun yang dipakai adalah versi aktif
unggahan ROCAN, atau tabel bawaan bila tidak ada. Unggahan baru menjadi calon pengganti (paling banyak satu); setelah
diperiksa dan diaktifkan, versi aktif lama dihapus beserta berkasnya. Versi lama tidak disimpan: hasil reviu yang sudah
selesai menyimpan rincian pemeriksaannya sendiri, dan nama serta dasar hukum tabelnya tercatat di provenance.
Tabel bawaan tidak bisa dihapus, hanya tersembunyi selama ada versi aktif unggahan. Menghapus versi aktif membuat
pemeriksaan kembali ke tabel bawaan, atau untuk tahun tanpa tabel bawaan ke SBM tahun lain (``replacement_label``).
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from app.models.reference_table import ReferenceTable, ReferenceTableStatus, ReferenceTableType
from app.services.file_storage import LocalFileStorageService
from app.services.reference_tables.builtin import BUILTIN, TableFile, builtin_for

NAMES = {"sbm": "SBM", "bas": "BAS"}


def describe(table_type: str, fiscal_year: int | None, legal_basis: str, builtin: bool = False) -> str:
    """Mis. "SBM 2027 (KMK 296/2026, bawaan sistem)"."""
    name = f"{NAMES[table_type]} {fiscal_year}" if fiscal_year is not None else NAMES[table_type]
    details = ", ".join(part for part in (legal_basis, "bawaan sistem" if builtin else "") if part)
    return f"{name} ({details})" if details else name


def json_path(table: ReferenceTable) -> Path:
    return LocalFileStorageService()._absolute_path(table.json_storage_key)


def same_key(query, table_type: ReferenceTableType, fiscal_year: int | None):
    query = query.filter(ReferenceTable.table_type == table_type)
    return query.filter(ReferenceTable.fiscal_year.is_(None) if fiscal_year is None else ReferenceTable.fiscal_year == fiscal_year)


def active_versions(db: Session) -> list[ReferenceTable]:
    return db.query(ReferenceTable).filter(ReferenceTable.status == ReferenceTableStatus.ACTIVE).all()


def tables_in_use(db: Session) -> list[TableFile]:
    """Tabel yang dibaca ``checklist_rab``: versi aktif unggahan ROCAN, selebihnya tabel bawaan."""
    chosen = {table.key: table for table in BUILTIN}
    for version in active_versions(db):
        table = TableFile(version.table_type.value, version.fiscal_year, version.legal_basis, json_path(version), str(version.id))
        chosen[table.key] = table
    return sorted(chosen.values(), key=lambda table: (table.table_type, table.fiscal_year or 0))


def candidate(db: Session, table_type: ReferenceTableType, fiscal_year: int | None) -> ReferenceTable | None:
    """Calon pengganti untuk jenis dan tahun ini (sedang diproses, draf, atau gagal); paling banyak satu."""
    return same_key(db.query(ReferenceTable), table_type, fiscal_year).filter(
        ReferenceTable.status != ReferenceTableStatus.ACTIVE).with_for_update().first()


def replacement_label(db: Session, table: ReferenceTable) -> str:
    """Tabel yang dipakai pemeriksaan bila versi aktif *table* dihapus; untuk dialog konfirmasi."""
    builtin = builtin_for(table.table_type.value, table.fiscal_year)
    if builtin is not None:
        return describe(builtin.table_type, builtin.fiscal_year, builtin.legal_basis, builtin=True)
    # Tahun tanpa SBM: checklist_rab.resolve_tahun_sbm memakai SBM terbaru yang tahunnya <= TA, atau yang paling awal.
    others = [other for other in tables_in_use(db) if other.table_type == "sbm" and other.fiscal_year != table.fiscal_year]
    if not others:
        return "tidak ada SBM lain"
    earlier = [other for other in others if other.fiscal_year < table.fiscal_year]
    fallback = max(earlier, key=lambda other: other.fiscal_year) if earlier else min(others, key=lambda other: other.fiscal_year)
    label = describe(fallback.table_type, fallback.fiscal_year, fallback.legal_basis, builtin=fallback.version_id is None)
    return f"{label}; tidak ada SBM {table.fiscal_year} lain"


def storage_keys(table: ReferenceTable) -> list[str]:
    return [key for key in (table.pdf_storage_key, table.json_storage_key) if key]


def remove(db: Session, table: ReferenceTable) -> list[str]:
    """Hapus *table* (baris ikut terhapus); kembalikan berkas storage-nya untuk dihapus setelah commit."""
    keys = storage_keys(table)
    db.delete(table)
    db.flush()  # indeks unik diperiksa per pernyataan: baris lama harus hilang sebelum penggantinya disimpan
    return keys


def activate(db: Session, table: ReferenceTable) -> list[str]:
    """Aktifkan draf *table*; versi aktif unggahan untuk jenis dan tahun yang sama dihapus (tabel bawaan tersembunyi).
    Mengembalikan berkas storage versi lama untuk dihapus setelah commit."""
    keys: list[str] = []
    for version in same_key(db.query(ReferenceTable), table.table_type, table.fiscal_year).filter(
            ReferenceTable.status == ReferenceTableStatus.ACTIVE).with_for_update().all():
        keys += remove(db, version)
    table.status = ReferenceTableStatus.ACTIVE
    table.activated_at = datetime.now(timezone.utc)
    return keys
