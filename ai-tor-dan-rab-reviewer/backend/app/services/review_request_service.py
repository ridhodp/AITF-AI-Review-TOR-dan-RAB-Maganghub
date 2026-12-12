"""Review-request lifecycle rules and transactional status transition helper."""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import exists
from sqlalchemy.orm import Query, Session, aliased

from app.core.search import contains_text
from app.models.review_request import ReviewRequest, ReviewRequestStatus
from app.models.user import UserRole

# Tanggal filter dibaca sebagai hari kalender WIB, sama seperti tampilan frontend.
LOCAL_TZ = ZoneInfo("Asia/Jakarta")
HIERARCHY_FILTERS = ("program_code", "activity_code", "kro_code", "ro_code")
# Kunci snapshot yang ikut dicari ``q`` (nilai saat diajukan).
SEARCHED_SNAPSHOT_KEYS = ("ro_code", "ro_name", "unit_eselon1_name", "unit_eselon2_name")


@dataclass(frozen=True)
class RequestFilters:
    status: ReviewRequestStatus | None = None
    fiscal_year: int | None = None
    program_code: str | None = None
    activity_code: str | None = None
    kro_code: str | None = None
    ro_code: str | None = None
    proposal_category: str | None = None
    submitted_from: date | None = None
    submitted_to: date | None = None
    q: str | None = None  # judul, kode atau nama RO, atau nama satuan kerja (sebagian kata)


def _local_midnight(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=LOCAL_TZ)


def list_query(db: Session, user, filters: RequestFilters) -> Query:
    """Daftar pengajuan yang boleh dilihat ``user``, tersaring dan berurutan stabil.

    Satker hanya miliknya, ROCAN semua, peran lain 403. Filter hierarki memakai
    ``hierarchy_snapshot`` (nilai saat diajukan), bukan Master RO yang sekarang.
    ``submitted_to`` inklusif: seluruh hari itu (WIB) ikut.
    Hanya versi terbaru tiap usulan (yang belum punya resubmisi); versi lama ada di riwayat versi.
    Filter lain berlaku pada versi terbaru itu.
    """
    if user.role not in (UserRole.SATKER, UserRole.ROCAN):
        raise HTTPException(status_code=403, detail="Akses ditolak")
    newer = aliased(ReviewRequest)
    query = db.query(ReviewRequest).filter(~exists().where(newer.parent_request_id == ReviewRequest.id))
    if user.role == UserRole.SATKER:
        query = query.filter(ReviewRequest.satker_id == user.id)

    if filters.status is not None:
        query = query.filter(ReviewRequest.status == filters.status)
    if filters.fiscal_year is not None:
        query = query.filter(ReviewRequest.fiscal_year == filters.fiscal_year)
    if filters.proposal_category is not None:
        query = query.filter(ReviewRequest.proposal_category == filters.proposal_category)
    for key in HIERARCHY_FILTERS:
        value = getattr(filters, key)
        if value is not None:
            query = query.filter(ReviewRequest.hierarchy_snapshot[key].astext == value)
    if filters.q:  # hanya spasi = pola "%%", cocok dengan semua
        snapshot = ReviewRequest.hierarchy_snapshot
        query = query.filter(contains_text(filters.q, (
            ReviewRequest.title, *(snapshot[key].astext for key in SEARCHED_SNAPSHOT_KEYS))))
    if filters.submitted_from is not None:
        query = query.filter(ReviewRequest.submitted_at >= _local_midnight(filters.submitted_from))
    if filters.submitted_to is not None:
        query = query.filter(ReviewRequest.submitted_at < _local_midnight(filters.submitted_to + timedelta(days=1)))

    # id sebagai pemecah seri: urutan harus unik agar paginasi tidak melompati baris.
    return query.order_by(ReviewRequest.submitted_at.desc(), ReviewRequest.id.desc())


def get_readable_request(db: Session, request_id: UUID, user) -> ReviewRequest:
    """Aturan baca bersama: ROCAN semua, Satker hanya miliknya, peran lain 403.

    Peran dicek lebih dulu agar respons untuk peran lain tidak membedakan ID yang
    ada dan tidak ada. Pengajuan milik Satker lain dijawab 404 (bukan 403) supaya
    keberadaannya tidak bocor.

    Dipakai oleh router pengajuan dan router hasil review. Masih melempar
    ``HTTPException`` agar perilaku kedua router identik.
    """
    if user.role not in (UserRole.SATKER, UserRole.ROCAN):
        raise HTTPException(status_code=403, detail="Akses ditolak")
    record = db.get(ReviewRequest, request_id)
    if record is None or (user.role == UserRole.SATKER and record.satker_id != user.id):
        raise HTTPException(status_code=404, detail="Permintaan review tidak ditemukan")
    return record


class InvalidStatusTransition(ValueError):
    """Raised when a request status transition is not permitted."""


VALID_TRANSITIONS = {
    (ReviewRequestStatus.MENUNGGU_REVIEW, ReviewRequestStatus.DALAM_PROSES),
    (ReviewRequestStatus.DALAM_PROSES, ReviewRequestStatus.SIAP_DIVERIFIKASI),
    (ReviewRequestStatus.DALAM_PROSES, ReviewRequestStatus.GAGAL),
    (ReviewRequestStatus.SIAP_DIVERIFIKASI, ReviewRequestStatus.SELESAI_REVISI),
    (ReviewRequestStatus.SIAP_DIVERIFIKASI, ReviewRequestStatus.SELESAI_DISETUJUI),
    (ReviewRequestStatus.SELESAI_REVISI, ReviewRequestStatus.MENUNGGU_REVIEW),
    # ROCAN retry-review dari status gagal (PRD K-25, kontrak §3.5)
    (ReviewRequestStatus.GAGAL, ReviewRequestStatus.DALAM_PROSES),
    # ROCAN memverifikasi tanpa AI karena review gagal (kontrak §3.6)
    (ReviewRequestStatus.GAGAL, ReviewRequestStatus.SIAP_DIVERIFIKASI),
}


def transition_status(review_request: ReviewRequest, new_status: ReviewRequestStatus) -> ReviewRequest:
    """Validate and apply one permitted transition to an ORM request object."""
    source = review_request.status
    if (source, new_status) not in VALID_TRANSITIONS:
        raise InvalidStatusTransition(f"Transisi status tidak valid: {source.value} → {new_status.value}")
    review_request.status = new_status
    return review_request


def transition_status_by_id(db: Session, review_request_id, new_status: ReviewRequestStatus) -> ReviewRequest:
    """Lock the request row, apply one permitted transition and flush it.

    Commit is left to the caller so the transition can join a larger transaction.
    """
    request = db.query(ReviewRequest).filter(ReviewRequest.id == review_request_id).with_for_update().first()
    if request is None:
        raise LookupError("Permintaan review tidak ditemukan")
    transition_status(request, new_status)
    db.flush()
    return request
