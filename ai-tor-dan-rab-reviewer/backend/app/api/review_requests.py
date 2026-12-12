"""Satker review-request submission and listing endpoints (PRD v2)."""
import enum
import logging
from datetime import date, datetime
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.input_validation import clean_text
from app.core.pagination import TOTAL_COUNT_HEADER, Page, paginate
from app.core.rbac import get_current_user, require_role
from app.models.category import Category
from app.models.review_request import ReviewRequest, ReviewRequestStatus
from app.models.review_run import PipelineStageEnum, PipelineStageStatus, ReviewRun
from app.schemas.category import CATEGORY_PATTERN
from app.schemas.review_request import ProgressResponse, RetryReviewResponse, ReviewRequestResponse, StageProgress
from app.services import request_submission as submission
from app.services.file_storage import FileStorageService, get_file_storage_service
from app.services.review_request_service import RequestFilters, get_readable_request, list_query
from app.services.review_trigger import ReviewScheduler, get_review_scheduler

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/review-requests", tags=["review-requests"])


@router.post("", response_model=ReviewRequestResponse, status_code=status.HTTP_201_CREATED)
def create_review_request(
    master_ro_row_id: UUID = Form(...),
    fiscal_year: int = Form(..., ge=2020, le=2100),
    title: str = Form(..., min_length=1, max_length=500),
    description: str = Form(..., min_length=1, max_length=10000),
    proposal_category: str = Form(..., pattern=CATEGORY_PATTERN, max_length=10),
    tor_file: UploadFile = File(...),
    rab_file: UploadFile = File(...),
    user=Depends(require_role("satker")),
    db: Session = Depends(get_db),
    storage: FileStorageService = Depends(get_file_storage_service),
    scheduler: ReviewScheduler = Depends(get_review_scheduler),
):
    """Ajukan TOR/RAB. Review AI langsung dijalankan otomatis (PRD K-25).

    Status awal `dalam_proses`; tetap `menunggu_review` bila belum ada checklist
    aktif, atau `gagal` bila antrean worker tidak bisa dihubungi (ROCAN dapat
    menjalankan ulang lewat `retry-review`).
    """
    title = clean_text(title, "Judul pengajuan")
    description = clean_text(description, "Deskripsi pengajuan")
    tor_bytes = submission.read_pdf(tor_file, "TOR")
    rab_bytes = submission.read_pdf(rab_file, "RAB")
    row = submission.check_ro_row(db, user, master_ro_row_id, fiscal_year)
    submission.require_active_category(db, proposal_category)

    saved: list[str] = []
    try:
        tor = submission.save_pdf(storage, tor_file, tor_bytes, "tor.pdf")
        saved.append(tor.key)
        rab = submission.save_pdf(storage, rab_file, rab_bytes, "rab.pdf")
        saved.append(rab.key)
        record = submission.new_request(db, user, row, fiscal_year, title, description, proposal_category, tor, rab)
        db.add(record)
        run = scheduler.create_run(db, record)
        db.commit()
        db.refresh(record)
    except Exception:
        db.rollback()
        submission.discard_files(storage, saved)
        raise
    # Setelah commit: worker tidak boleh mengambil run yang belum tersimpan.
    submission.enqueue(db, scheduler, run, record)
    return record


@router.get(
    "",
    response_model=list[ReviewRequestResponse],
    responses={
        200: {"headers": {TOTAL_COUNT_HEADER: {"description": "Jumlah total hasil sebelum limit/offset", "schema": {"type": "integer"}}}},
        403: {"description": "Peran selain Satker/ROCAN"},
        422: {"description": "Query tidak valid, mis. submitted_from setelah submitted_to"},
    },
)
def list_review_requests(
    response: Response,
    status_filter: ReviewRequestStatus | None = Query(None, alias="status"),
    fiscal_year: int | None = Query(None),
    program_code: str | None = Query(None, min_length=1),
    activity_code: str | None = Query(None, min_length=1),
    kro_code: str | None = Query(None, min_length=1),
    ro_code: str | None = Query(None, min_length=1),
    proposal_category: str | None = Query(None, pattern=CATEGORY_PATTERN, max_length=10),
    submitted_from: date | None = Query(None, description="Tanggal (WIB), inklusif, mis. 2026-11-01"),
    submitted_to: date | None = Query(None, description="Tanggal (WIB), inklusif"),
    q: str | None = Query(None, max_length=200, description="Cari judul, kode atau nama RO, atau nama satuan kerja"),
    page: Page = Depends(),
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """**Daftar pengajuan**, terbaru lebih dulu.

    Satker hanya melihat miliknya; ROCAN melihat semua. Filter hierarki memakai
    nilai saat pengajuan dibuat. Paginasi dengan `limit` (bawaan 50, maks 200) dan
    `offset`; jumlah total ada di header `X-Total-Count`.
    """
    if proposal_category is not None and db.get(Category, proposal_category) is None:
        raise HTTPException(status_code=422, detail="Kategori pengajuan tidak ditemukan")
    if submitted_from and submitted_to and submitted_from > submitted_to:
        raise HTTPException(status_code=422, detail="submitted_from tidak boleh setelah submitted_to")
    filters = RequestFilters(
        status=status_filter, fiscal_year=fiscal_year, program_code=program_code,
        activity_code=activity_code, kro_code=kro_code, ro_code=ro_code,
        proposal_category=proposal_category, submitted_from=submitted_from, submitted_to=submitted_to, q=q,
    )
    return paginate(list_query(db, user, filters), page, response)


class DocumentKind(str, enum.Enum):
    TOR = "tor"
    RAB = "rab"


def _content_disposition(filename: str) -> str:
    """Header unduhan yang aman untuk nama file berisi kutip, spasi, atau non-ASCII (RFC 6266)."""
    ascii_fallback = "".join(c if c.isascii() and c.isprintable() and c not in '"\\' else "_" for c in filename)
    return f"inline; filename=\"{ascii_fallback}\"; filename*=UTF-8''{quote(filename, safe='')}"


@router.get("/{request_id}", response_model=ReviewRequestResponse)
def get_review_request(
    request_id: UUID,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return get_readable_request(db, request_id, user)


@router.get(
    "/{request_id}/documents/{kind}",
    response_class=Response,
    responses={
        200: {"content": {"application/pdf": {}}, "description": "Isi PDF TOR atau RAB"},
        404: {"description": "Pengajuan tidak ditemukan / bukan milik Anda, atau file tidak tersedia"},
    },
)
def get_review_request_document(
    request_id: UUID,
    kind: DocumentKind,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: FileStorageService = Depends(get_file_storage_service),
) -> Response:
    """Kirim PDF TOR/RAB versi ini. Path storage tidak pernah diekspos ke client."""
    record = get_readable_request(db, request_id, user)
    if kind is DocumentKind.TOR:
        key, filename = record.tor_storage_key, record.tor_filename
    else:
        key, filename = record.rab_storage_key, record.rab_filename
    try:
        content = storage.get_file(key)
    except FileNotFoundError:
        # Record ada tetapi file hilang dari storage: masalah server, dicatat untuk ditelusuri.
        logger.error("File %s hilang dari storage untuk review_request %s", kind.value, record.id)
        raise HTTPException(status_code=404, detail="File dokumen tidak tersedia")
    return Response(
        content=content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": _content_disposition(filename),
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/{request_id}/versions", response_model=list[ReviewRequestResponse])
def list_review_request_versions(
    request_id: UUID,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Seluruh rantai versi pengajuan ini (dari versi awal), urut ``version_number``.

    Rantai ditelusuri dari akar ke semua turunan, sehingga tetap lengkap walaupun
    satu versi pernah di-resubmit lebih dari sekali.
    """
    record = get_readable_request(db, request_id, user)
    root = submission.find_root(db, record)
    versions, frontier = [], [root]
    while frontier:
        versions.extend(frontier)
        frontier = [child for node in frontier for child in node.resubmissions]
    return sorted(versions, key=lambda v: (v.version_number, v.submitted_at))


@router.post("/{request_id}/resubmit", response_model=ReviewRequestResponse, status_code=status.HTTP_201_CREATED)
def resubmit_review_request(
    request_id: UUID,
    title: str | None = Form(None, min_length=1, max_length=500),
    description: str | None = Form(None, min_length=1, max_length=10000),
    proposal_category: str | None = Form(None, pattern=CATEGORY_PATTERN, max_length=10),
    tor_file: UploadFile = File(...),
    rab_file: UploadFile = File(...),
    user=Depends(require_role("satker")),
    db: Session = Depends(get_db),
    storage: FileStorageService = Depends(get_file_storage_service),
    scheduler: ReviewScheduler = Depends(get_review_scheduler),
):
    """Create a revision version. Hierarchy cannot change; create a new request to change RO."""
    current, root = submission.lock_revisable(db, user, request_id)
    submission.check_revision_category(db, current, proposal_category)
    if title is not None:
        title = clean_text(title, "Judul pengajuan")
    if description is not None:
        description = clean_text(description, "Deskripsi pengajuan")
    tor_bytes = submission.read_pdf(tor_file, "TOR")
    rab_bytes = submission.read_pdf(rab_file, "RAB")

    saved: list[str] = []
    try:
        tor = submission.save_pdf(storage, tor_file, tor_bytes, "tor.pdf")
        saved.append(tor.key)
        rab = submission.save_pdf(storage, rab_file, rab_bytes, "rab.pdf")
        saved.append(rab.key)
        child = submission.new_revision(db, current, title, description, proposal_category, tor, rab)
        root.resubmission_count += 1
        db.add(child)
        # Revisi dikirim langsung: draf revisi versi ini tidak dipakai lagi.
        draft = current.revision_draft
        if draft is not None:
            db.delete(draft)
        run = scheduler.create_run(db, child)
        db.commit()
        db.refresh(child)
    except Exception:
        db.rollback()
        submission.discard_files(storage, saved)
        raise
    if draft is not None:
        submission.discard_files(storage, (draft.tor_storage_key, draft.rab_storage_key))
    submission.enqueue(db, scheduler, run, child)
    return child


@router.post(
    "/{request_id}/retry-review",
    response_model=RetryReviewResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        404: {"description": "Pengajuan tidak ditemukan"},
        409: {"description": "Status bukan gagal, atau belum ada checklist aktif"},
        503: {"description": "Antrean worker tidak tersedia"},
    },
)
def retry_review(
    request_id: UUID,
    user=Depends(require_role("rocan")),
    db: Session = Depends(get_db),
    scheduler: ReviewScheduler = Depends(get_review_scheduler),
):
    """**Jalankan ulang review** pengajuan berstatus `gagal` (khusus ROCAN, PRD K-25).

    Membuat run baru dengan checklist yang aktif saat ini; run lama tetap tersimpan
    sebagai riwayat.
    """
    # Dikunci agar dua klik bersamaan tidak membuat dua run.
    request = db.get(ReviewRequest, request_id, with_for_update=True, populate_existing=True)
    if request is None:
        raise HTTPException(status_code=404, detail="Permintaan review tidak ditemukan")
    if request.status != ReviewRequestStatus.GAGAL:
        raise HTTPException(
            status_code=409,
            detail=f"Review hanya dapat dijalankan ulang dari status gagal (status sekarang: {request.status.value})",
        )
    run = scheduler.create_run(db, request, started_by=user.id)
    if run is None:
        raise HTTPException(status_code=409, detail="Belum ada checklist aktif; aktifkan checklist lebih dulu")
    db.commit()
    if not scheduler.enqueue(db, run):
        raise HTTPException(status_code=503, detail="Antrean review tidak tersedia; coba beberapa saat lagi")
    return RetryReviewResponse(
        review_request_id=request.id, run_id=run.id, status=request.status, started_at=run.started_at,
    )


@router.get(
    "/{request_id}/progress",
    response_model=ProgressResponse,
    responses={403: {"description": "Peran selain Satker/ROCAN"}, 404: {"description": "Pengajuan tidak ditemukan"}},
)
def get_review_progress(
    request_id: UUID,
    user=Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """**Kemajuan review** untuk polling (kontrak §3.5).

    Menampilkan 8 tahap run terakhir beserta statusnya. Tidak ada persentase,
    perkiraan waktu, atau hasil per item. Pengajuan yang belum pernah dijalankan
    menampilkan `run_id: null` dan semua tahap `menunggu`.
    """
    request = get_readable_request(db, request_id, user)
    run = db.query(ReviewRun).filter(ReviewRun.review_request_id == request.id) \
        .order_by(ReviewRun.started_at.desc(), ReviewRun.id.desc()).first()
    order = list(PipelineStageEnum)
    if run is None:
        stages = [StageProgress(stage=stage, status=PipelineStageStatus.MENUNGGU,
                                started_at=None, finished_at=None, message=None) for stage in order]
        return ProgressResponse(
            review_request_id=request.id, run_id=None, request_status=request.status,
            extraction_path=None, stages=stages, started_at=None, updated_at=request.updated_at,
        )

    rows = sorted(run.stages, key=lambda row: order.index(row.stage))
    stamps: list[datetime] = [request.updated_at, run.started_at, run.finished_at]
    stamps += [t for row in rows for t in (row.started_at, row.finished_at)]
    return ProgressResponse(
        review_request_id=request.id,
        run_id=run.id,
        request_status=request.status,
        extraction_path=run.extraction_path,
        stages=[StageProgress(stage=row.stage, status=row.status, started_at=row.started_at,
                              finished_at=row.finished_at, message=row.message) for row in rows],
        started_at=run.started_at,
        updated_at=max(t for t in stamps if t is not None),
    )
