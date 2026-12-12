"""Angka dashboard untuk satu tahun anggaran.

- Pengajuan dihitung per usulan: hanya versi terakhir (baris yang tidak menjadi
  induk resubmisi lain), sehingga usulan yang direvisi lalu disetujui terhitung sekali.
- Lolos = ``selesai_disetujui``, Tidak lolos = ``selesai_revisi``; status lain
  (termasuk ``gagal``) Dalam proses.
- Grafik menghitung usulan baru (versi 1) per hari kalender WIB.
- Satker (``satker_id`` diisi) hanya melihat pengajuannya sendiri, tanpa data master
  dan tanpa ringkasan per satuan kerja.
"""
from typing import Any
from uuid import UUID

from sqlalchemy import and_, exists, func, select
from sqlalchemy.orm import Session, aliased

from app.models.category import Category
from app.models.master_ro import MasterRORow
from app.models.reference_document import ReferenceDocument, ReferenceDocumentStatus
from app.models.review_request import ReviewRequest, ReviewRequestStatus
from app.models.unit import UnitEselon1, UnitEselon2
from app.services.checklist_service import items_view

LOCAL_TZ = "Asia/Jakarta"
_SNAPSHOT_UNIT = ("unit_eselon1_code", "unit_eselon1_name", "unit_eselon2_code", "unit_eselon2_name")


def _status_counts(status) -> tuple:
    """total, menunggu_verifikasi, lolos, tidak_lolos untuk kolom ``status``."""
    return (
        func.count(),
        func.count().filter(status == ReviewRequestStatus.SIAP_DIVERIFIKASI),
        func.count().filter(status == ReviewRequestStatus.SELESAI_DISETUJUI),
        func.count().filter(status == ReviewRequestStatus.SELESAI_REVISI),
    )


def _outcome(total: int, lolos: int, tidak_lolos: int) -> dict[str, int]:
    return {"total": total, "lolos": lolos, "tidak_lolos": tidak_lolos, "dalam_proses": total - lolos - tidak_lolos}


def _in_year(column, fiscal_year: int | None) -> list:
    """Syarat tahun anggaran; ``None`` = semua tahun."""
    return [column == fiscal_year] if fiscal_year is not None else []


def _latest_versions(fiscal_year: int | None, satker_id: UUID | None):
    """Versi terakhir setiap usulan pada tahun itu (``None`` = semua tahun), dengan unit dari snapshot."""
    child = aliased(ReviewRequest)
    snapshot = ReviewRequest.hierarchy_snapshot
    query = select(ReviewRequest.status, *(snapshot[key].astext.label(key) for key in _SNAPSHOT_UNIT)).where(
        *_in_year(ReviewRequest.fiscal_year, fiscal_year),
        ~exists().where(child.parent_request_id == ReviewRequest.id),
    )
    if satker_id is not None:
        query = query.where(ReviewRequest.satker_id == satker_id)
    return query.subquery()


def _requests(db: Session, latest) -> dict[str, int]:
    total, waiting, lolos, tidak_lolos = db.execute(select(*_status_counts(latest.c.status))).one()
    return {"menunggu_verifikasi": waiting, **_outcome(total, lolos, tidak_lolos)}


def _units(db: Session, latest) -> list[dict[str, Any]]:
    """Per pasangan unit di snapshot; nama dari daftar satuan kerja sekarang, bila masih ada."""
    total, _waiting, lolos, tidak_lolos = _status_counts(latest.c.status)
    e1_name = func.coalesce(func.max(UnitEselon1.name), func.max(latest.c.unit_eselon1_name))
    e2_name = func.coalesce(func.max(UnitEselon2.name), func.max(latest.c.unit_eselon2_name))
    rows = db.execute(
        select(latest.c.unit_eselon1_code, e1_name, latest.c.unit_eselon2_code, e2_name, total, lolos, tidak_lolos)
        .outerjoin(UnitEselon1, UnitEselon1.code == latest.c.unit_eselon1_code)
        .outerjoin(UnitEselon2, and_(UnitEselon2.eselon1_id == UnitEselon1.id,
                                     UnitEselon2.code == latest.c.unit_eselon2_code))
        .group_by(latest.c.unit_eselon1_code, latest.c.unit_eselon2_code)
        .order_by(total.desc(), e2_name)
    ).all()
    return [
        {"unit_eselon1_code": e1, "unit_eselon1_name": e1n, "unit_eselon2_code": e2, "unit_eselon2_name": e2n,
         **_outcome(count, ok, not_ok)}
        for e1, e1n, e2, e2n, count, ok, not_ok in rows
    ]


def _daily(db: Session, fiscal_year: int | None, satker_id: UUID | None) -> list[dict[str, Any]]:
    day = func.date(func.timezone(LOCAL_TZ, ReviewRequest.submitted_at)).label("day")
    new = select(day).where(*_in_year(ReviewRequest.fiscal_year, fiscal_year), ReviewRequest.parent_request_id.is_(None))
    if satker_id is not None:
        new = new.where(ReviewRequest.satker_id == satker_id)
    new = new.subquery()
    rows = db.execute(select(new.c.day, func.count()).group_by(new.c.day).order_by(new.c.day)).all()
    return [{"date": d, "count": count} for d, count in rows]


def _active_count(db: Session, model, active, inactive, *where) -> dict[str, int]:
    total, on, off = db.execute(select(func.count(), func.count().filter(active), func.count().filter(inactive))
                                .select_from(model).where(*where)).one()
    return {"total": total, "active": on, "inactive": off}


def _master_data(db: Session, fiscal_year: int | None) -> dict[str, Any]:
    items = items_view(db)["items"]
    inactive = sum(item.get("enabled") is False for item in items)
    status = ReferenceDocument.status
    return {
        "checklist": {"total": len(items), "active": len(items) - inactive, "inactive": inactive},
        # Dokumen yang masih diproses atau gagal hanya masuk total.
        "reference_documents": _active_count(db, ReferenceDocument, status == ReferenceDocumentStatus.ACTIVE,
                                             status == ReferenceDocumentStatus.INACTIVE),
        "categories": _active_count(db, Category, Category.is_active, ~Category.is_active),
        "master_ro": _active_count(db, MasterRORow, MasterRORow.is_active, ~MasterRORow.is_active,
                                   *_in_year(MasterRORow.fiscal_year, fiscal_year)),
    }


def summary(db: Session, fiscal_year: int | None, satker_id: UUID | None = None) -> dict[str, Any]:
    """Ringkasan satu tahun anggaran, atau semua tahun bila ``fiscal_year`` = ``None``."""
    latest = _latest_versions(fiscal_year, satker_id)
    rocan = satker_id is None
    return {
        "fiscal_year": fiscal_year,
        "requests": _requests(db, latest),
        "master_data": _master_data(db, fiscal_year) if rocan else None,
        "units": _units(db, latest) if rocan else None,
        "daily": _daily(db, fiscal_year, satker_id),
    }
