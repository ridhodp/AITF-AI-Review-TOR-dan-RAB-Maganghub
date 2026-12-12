"""RO category management and review snapshots."""
from __future__ import annotations

from typing import Any

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app.models.category import Category
from app.models.hasil_review import HasilReview
from app.models.review_request import ReviewRequest
from app.schemas.category import CategoryResponse

_CREATE_LOCK = 731920115
_FALLBACK_NAME = "RO Non-Strategis"
FALLBACK = "K4"  # Legacy snapshots
CODES = ("K1", "K2", "K3", "K4")


class CategoryNotFound(LookupError):
    pass


class CategoryLocked(Exception):
    """A protected category field cannot be changed."""


class InvalidCategoryOrder(ValueError):
    """Urutan baru tidak memuat tepat semua kategori selain kategori cadangan."""


def list_categories(db: Session) -> list[Category]:
    """Urutan katalog: ``position`` yang diatur ROCAN, kategori cadangan selalu terakhir."""
    return sorted(db.query(Category).all(), key=lambda row: (row.is_fallback, row.position, int(row.code[1:])))


def category_views(db: Session) -> list[CategoryResponse]:
    return [
        CategoryResponse(
            code=row.code, display_code=f"K{position}", is_fallback=row.is_fallback,
            name=row.name, description=row.description, traits=row.traits or [], example=row.example or "",
            reference_types=row.reference_types or [],
            is_active=row.is_active, updated_at=row.updated_at,
        )
        for position, row in enumerate(list_categories(db), start=1)
    ]


def create_category(db: Session, payload) -> Category:
    """Insert before the fallback without renumbering stored references."""
    db.execute(select(func.pg_advisory_xact_lock(_CREATE_LOCK)))
    rows = list_categories(db)
    number = max((int(row.code[1:]) for row in rows), default=0) + 1
    if number > 999_999_999:
        raise CategoryLocked("Jumlah kategori sudah mencapai batas")
    if payload.name.casefold() == _FALLBACK_NAME.casefold():
        raise CategoryLocked("Kategori cadangan sudah tersedia")
    position = max((row.position for row in rows if not row.is_fallback), default=0) + 1
    category = Category(code=f"K{number}", position=position, name=payload.name, description=payload.description,
                        traits=payload.traits, example=payload.example, reference_types=payload.reference_types,
                        is_active=True)
    db.add(category)
    db.commit()
    db.refresh(category)
    return category


def reorder_categories(db: Session, codes: list[str]) -> None:
    """Atur urutan kategori selain kategori cadangan (yang selalu terakhir).

    Kode tersimpan tidak berubah; nomor tampilan (K1, K2, ...) mengikuti urutan baru. Pengajuan yang sudah dikirim
    tetap menampilkan nomor saat diajukan (``ReviewRequest.category_snapshot``), dan review yang sudah berjalan
    memakai salinan kategori di ``provenance``.
    """
    db.execute(select(func.pg_advisory_xact_lock(_CREATE_LOCK)))  # bersamaan dengan tambah kategori
    rows = list_categories(db)
    movable = [row for row in rows if not row.is_fallback]
    if len(codes) != len(set(codes)) or set(codes) != {row.code for row in movable}:
        raise InvalidCategoryOrder("Urutan harus memuat setiap kategori selain RO Non-Strategis tepat satu kali")
    by_code = {row.code: row for row in movable}
    for position, code in enumerate(codes, start=1):
        by_code[code].position = position
    for row in rows:
        if row.is_fallback:
            row.position = len(codes) + 1
    db.commit()


def request_snapshot(db: Session) -> dict[str, dict[str, str]]:
    """Nomor tampilan dan nama setiap kategori saat ini, dibekukan di pengajuan saat dikirim."""
    return {row.code: {"display_code": row.display_code, "name": row.name} for row in category_views(db)}


def get_category(db: Session, code: str) -> Category:
    category = db.get(Category, code)
    if category is None:
        raise CategoryNotFound()
    return category


def update_category(db: Session, code: str, payload) -> Category:
    category = get_category(db, code)
    if (
        category.is_fallback and payload.name != category.name
        or not category.is_fallback and payload.name.casefold() == _FALLBACK_NAME.casefold()
    ):
        raise CategoryLocked("Nama kategori cadangan adalah RO Non-Strategis")
    category.name = payload.name
    category.description = payload.description
    category.traits = payload.traits
    category.example = payload.example
    category.reference_types = payload.reference_types
    db.commit()
    db.refresh(category)
    return category


def set_category_status(db: Session, code: str, active: bool) -> Category:
    category = get_category(db, code)
    if category.is_fallback and not active:
        raise CategoryLocked("Kategori cadangan selalu aktif")
    category.is_active = active
    db.commit()
    db.refresh(category)
    return category


def delete_category(db: Session, code: str) -> None:
    """Hapus kategori yang belum dipakai pengajuan. Kode tidak dipakai ulang, nomor tampilan menyesuaikan."""
    category = get_category(db, code)
    if category.is_fallback:
        raise CategoryLocked("Kategori cadangan tidak bisa dihapus")
    used = db.scalar(select(exists().where(ReviewRequest.proposal_category == code))) or db.scalar(
        select(exists().where(HasilReview.final_category == code))
    )
    if used:
        raise CategoryLocked("Kategori ini sudah dipakai pengajuan, sehingga tidak bisa dihapus; nonaktifkan saja")
    db.delete(category)
    db.commit()


def is_active(db: Session, code: str) -> bool:
    category = db.get(Category, code)
    return bool(category and category.is_active)


def snapshot(db: Session) -> list[dict[str, Any]]:
    """Salinan kategori saat review dimulai, disimpan di ``review_runs.provenance``.

    Dengan salinan ini, menonaktifkan atau mengubah kategori nanti tidak mengubah cara
    review yang sudah berjalan dinilai.
    """
    return [
        row.model_dump(exclude={"updated_at"}) for row in category_views(db)
    ]


def recommendation_from_matches(categories, matches: dict[str, bool | None]) -> str | None:
    """Choose the first matching active category after ruling out every earlier one.

    A missing or invalid decision means that evaluation is incomplete. The fallback
    is only reached when every active strategic category was explicitly ruled out.
    """
    fallback = None
    for row in categories:
        if not row.get("is_active", True):
            continue
        code = row["code"]
        if row.get("is_fallback"):
            fallback = code
            continue
        decision = matches.get(code)
        if decision is True:
            return code
        if decision is not False:
            return None
    return fallback


def redirect_recommendation(recommended: str | None, active_codes) -> str | None:
    """Kategori yang dipakai bila AI merekomendasikan kategori yang sedang nonaktif.

    Dialihkan ke kategori aktif berikutnya (K3 nonaktif → K4; K2 dan K3 nonaktif → K4).
    K4 selalu aktif sebagai cadangan. ``None`` dan kode tak dikenal dikembalikan apa adanya.
    """
    if recommended not in CODES:
        return recommended
    active = set(active_codes) | {FALLBACK}
    for code in CODES[CODES.index(recommended):]:
        if code in active:
            return code
    return FALLBACK
