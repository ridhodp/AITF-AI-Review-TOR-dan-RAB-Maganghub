"""Draf pengajuan Satker: pengajuan baru atau revisi yang disimpan dulu lalu dikirim nanti.

Hanya Satker pemilik yang bisa melihat dan mengubah drafnya; draf Satker lain dijawab 404. Isian boleh kosong saat
disimpan, tetapi isian yang diisi tetap diperiksa. Saat dikirim, aturannya sama persis dengan ``POST /review-requests``
(draf baru) atau ``POST /review-requests/{id}/resubmit`` (draf revisi).
"""
import logging
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.review_requests import DocumentKind, _content_disposition
from app.core.config import settings
from app.core.database import get_db
from app.core.input_validation import clean_text
from app.core.rbac import require_role
from app.models.review_request import ReviewRequest
from app.models.review_request_draft import ReviewRequestDraft
from app.schemas.category import CATEGORY_PATTERN
from app.schemas.review_request import ReviewRequestResponse
from app.schemas.review_request_draft import DraftHierarchy, ReviewRequestDraftResponse
from app.services import request_submission as submission
from app.services.file_storage import FileStorageService, get_file_storage_service
from app.services.review_trigger import ReviewScheduler, get_review_scheduler

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/review-request-drafts", tags=["review-request-drafts"])
NOT_FOUND = "Draf pengajuan tidak ditemukan"
FILE_KINDS = ("tor", "rab")


def _response(draft: ReviewRequestDraft) -> ReviewRequestDraftResponse:
    parent = draft.parent_request
    if parent is not None:
        snapshot = parent.hierarchy_snapshot or {}
    elif draft.master_ro_row is not None:
        snapshot = {name: getattr(draft.master_ro_row, name) for name in DraftHierarchy.model_fields}
    else:
        snapshot = None
    return ReviewRequestDraftResponse(
        id=draft.id, parent_request_id=draft.parent_request_id,
        parent_version_number=parent.version_number if parent is not None else None,
        parent_title=parent.title if parent is not None else None,
        master_ro_row_id=draft.master_ro_row_id, fiscal_year=draft.fiscal_year,
        hierarchy=DraftHierarchy(**{name: str(snapshot.get(name) or "") for name in DraftHierarchy.model_fields}) if snapshot else None,
        title=draft.title, description=draft.description, proposal_category=draft.proposal_category,
        tor_filename=draft.tor_filename, tor_size_bytes=draft.tor_size_bytes,
        rab_filename=draft.rab_filename, rab_size_bytes=draft.rab_size_bytes,
        created_at=draft.created_at, updated_at=draft.updated_at,
    )


def _owned(db: Session, user, draft_id: UUID, lock: bool = False) -> ReviewRequestDraft:
    draft = db.get(ReviewRequestDraft, draft_id, **({"with_for_update": True, "populate_existing": True} if lock else {}))
    if draft is None or draft.satker_id != user.id:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return draft


def _text(value: str | None, label: str) -> str | None:
    """Isian kosong disimpan sebagai belum diisi."""
    if value is None:
        return None
    return clean_text(value, label, required=False) or None


def _fill(db: Session, user, draft: ReviewRequestDraft, parent: ReviewRequest | None, master_ro_row_id: UUID | None,
          fiscal_year: int | None, title: str | None, description: str | None, proposal_category: str | None) -> None:
    """Periksa isian yang diisi lalu tulis ke draf (isian yang tidak dikirim dikosongkan)."""
    if parent is not None:
        if master_ro_row_id is not None or fiscal_year is not None:
            raise HTTPException(status_code=422, detail="Hierarki dan tahun draf revisi mengikuti versi yang direvisi")
        submission.check_revision_category(db, parent, proposal_category)
    else:
        if master_ro_row_id is not None:
            row = submission.check_ro_row(db, user, master_ro_row_id, fiscal_year)
            fiscal_year = row.fiscal_year
        if proposal_category is not None:
            submission.require_active_category(db, proposal_category)
        draft.master_ro_row_id, draft.fiscal_year = master_ro_row_id, fiscal_year
    draft.title = _text(title, "Judul pengajuan")
    draft.description = _text(description, "Deskripsi pengajuan")
    draft.proposal_category = proposal_category


def _attach(storage: FileStorageService, draft: ReviewRequestDraft, files: dict[str, UploadFile | None],
            removed: dict[str, bool], saved: list[str]) -> list[str]:
    """Simpan PDF baru ke draf. Mengembalikan kunci berkas lama yang dihapus setelah commit."""
    checked = {kind: submission.read_pdf(file, kind.upper()) for kind, file in files.items() if file is not None}
    replaced: list[str] = []
    for kind in FILE_KINDS:
        if kind not in checked and not removed.get(kind):
            continue
        replaced.append(getattr(draft, f"{kind}_storage_key"))
        attachment = submission.save_pdf(storage, files[kind], checked[kind], f"{kind}.pdf") if kind in checked else None
        if attachment is not None:
            saved.append(attachment.key)
        for field in ("storage_key", "sha256", "filename", "size_bytes"):
            source = {"storage_key": "key", "size_bytes": "size"}.get(field, field)
            setattr(draft, f"{kind}_{field}", getattr(attachment, source) if attachment else None)
    return [key for key in replaced if key]


def _store(db: Session, storage: FileStorageService, draft: ReviewRequestDraft, saved: list[str], replaced: list[str]) -> ReviewRequestDraftResponse:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        submission.discard_files(storage, saved)
        raise HTTPException(status_code=409, detail="Draf revisi untuk versi ini sudah ada")
    except Exception:
        db.rollback()
        submission.discard_files(storage, saved)
        raise
    submission.discard_files(storage, replaced)
    db.refresh(draft)
    return _response(draft)


@router.get("", response_model=list[ReviewRequestDraftResponse])
def list_drafts(
    parent_request_id: UUID | None = Query(None, description="Hanya draf revisi dari versi ini"),
    user=Depends(require_role("satker")),
    db: Session = Depends(get_db),
):
    """**Draf saya**, terakhir diubah lebih dulu."""
    query = db.query(ReviewRequestDraft).filter(ReviewRequestDraft.satker_id == user.id)
    if parent_request_id is not None:
        query = query.filter(ReviewRequestDraft.parent_request_id == parent_request_id)
    return [_response(draft) for draft in query.order_by(ReviewRequestDraft.updated_at.desc(), ReviewRequestDraft.id)]


@router.post("", response_model=ReviewRequestDraftResponse, status_code=status.HTTP_201_CREATED,
             responses={409: {"description": "Batas jumlah draf tercapai, atau draf revisi versi ini sudah ada"}})
def create_draft(
    parent_request_id: UUID | None = Form(None, description="Isi untuk draf revisi dari versi ini"),
    master_ro_row_id: UUID | None = Form(None),
    fiscal_year: int | None = Form(None, ge=2020, le=2100),
    title: str | None = Form(None, max_length=500),
    description: str | None = Form(None, max_length=10000),
    proposal_category: str | None = Form(None, pattern=CATEGORY_PATTERN, max_length=10),
    tor_file: UploadFile | None = File(None),
    rab_file: UploadFile | None = File(None),
    user=Depends(require_role("satker")),
    db: Session = Depends(get_db),
    storage: FileStorageService = Depends(get_file_storage_service),
):
    """**Simpan draf baru.** Semua isian opsional; yang diisi diperiksa seperti saat mengirim."""
    if db.query(ReviewRequestDraft).filter(ReviewRequestDraft.satker_id == user.id).count() >= settings.MAX_DRAF_PENGAJUAN:
        raise HTTPException(status_code=409, detail=f"Batas {settings.MAX_DRAF_PENGAJUAN} draf tercapai; kirim atau hapus draf lain lebih dulu")
    parent = None
    if parent_request_id is not None:
        parent, _ = submission.lock_revisable(db, user, parent_request_id)
        if parent.revision_draft is not None:
            raise HTTPException(status_code=409, detail="Draf revisi untuk versi ini sudah ada")
    # Draf baru belum dikaitkan ke versi induk sampai isiannya lolos: relasi itu memasukkannya ke sesi DB.
    draft = ReviewRequestDraft(satker_id=user.id, parent_request_id=parent.id if parent is not None else None)
    _fill(db, user, draft, parent, master_ro_row_id, fiscal_year, title, description, proposal_category)
    saved: list[str] = []
    try:
        _attach(storage, draft, {"tor": tor_file, "rab": rab_file}, {}, saved)
        db.add(draft)
    except Exception:
        db.rollback()
        submission.discard_files(storage, saved)
        raise
    return _store(db, storage, draft, saved, [])


@router.get("/{draft_id}", response_model=ReviewRequestDraftResponse)
def get_draft(draft_id: UUID, user=Depends(require_role("satker")), db: Session = Depends(get_db)):
    return _response(_owned(db, user, draft_id))


@router.put("/{draft_id}", response_model=ReviewRequestDraftResponse)
def update_draft(
    draft_id: UUID,
    master_ro_row_id: UUID | None = Form(None),
    fiscal_year: int | None = Form(None, ge=2020, le=2100),
    title: str | None = Form(None, max_length=500),
    description: str | None = Form(None, max_length=10000),
    proposal_category: str | None = Form(None, pattern=CATEGORY_PATTERN, max_length=10),
    tor_file: UploadFile | None = File(None),
    rab_file: UploadFile | None = File(None),
    remove_tor: bool = Form(False, description="Lepas PDF TOR yang tersimpan"),
    remove_rab: bool = Form(False, description="Lepas PDF RAB yang tersimpan"),
    user=Depends(require_role("satker")),
    db: Session = Depends(get_db),
    storage: FileStorageService = Depends(get_file_storage_service),
):
    """**Perbarui draf.** Isian teks yang tidak dikirim dikosongkan. PDF yang dikirim menggantikan yang lama; PDF yang
    tidak dikirim tetap tersimpan kecuali `remove_tor`/`remove_rab`."""
    draft = _owned(db, user, draft_id, lock=True)
    _fill(db, user, draft, draft.parent_request, master_ro_row_id, fiscal_year, title, description, proposal_category)
    saved: list[str] = []
    try:
        replaced = _attach(storage, draft, {"tor": tor_file, "rab": rab_file}, {"tor": remove_tor, "rab": remove_rab}, saved)
    except Exception:
        db.rollback()
        submission.discard_files(storage, saved)
        raise
    return _store(db, storage, draft, saved, replaced)


@router.delete("/{draft_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_draft(
    draft_id: UUID,
    user=Depends(require_role("satker")),
    db: Session = Depends(get_db),
    storage: FileStorageService = Depends(get_file_storage_service),
) -> Response:
    draft = _owned(db, user, draft_id, lock=True)
    keys = (draft.tor_storage_key, draft.rab_storage_key)
    db.delete(draft)
    db.commit()
    submission.discard_files(storage, keys)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{draft_id}/documents/{kind}",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}, 404: {"description": "Draf tidak ditemukan atau PDF belum dilampirkan"}},
)
def get_draft_document(
    draft_id: UUID,
    kind: DocumentKind,
    user=Depends(require_role("satker")),
    db: Session = Depends(get_db),
    storage: FileStorageService = Depends(get_file_storage_service),
) -> Response:
    draft = _owned(db, user, draft_id)
    key, filename = getattr(draft, f"{kind.value}_storage_key"), getattr(draft, f"{kind.value}_filename")
    if not key:
        raise HTTPException(status_code=404, detail="PDF belum dilampirkan di draf ini")
    try:
        content = storage.get_file(key)
    except FileNotFoundError:
        logger.error("File %s hilang dari storage untuk draf %s", kind.value, draft.id)
        raise HTTPException(status_code=404, detail="File dokumen tidak tersedia")
    return Response(content=content, media_type="application/pdf",
                    headers={"Content-Disposition": _content_disposition(filename or f"{kind.value}.pdf"),
                             "X-Content-Type-Options": "nosniff"})


def _missing(draft: ReviewRequestDraft) -> list[str]:
    fields = [("PDF TOR", draft.tor_storage_key), ("PDF RAB", draft.rab_storage_key)]
    if draft.parent_request_id is None:
        fields = [("Rincian Output", draft.master_ro_row_id), ("Judul usulan", draft.title), ("Deskripsi", draft.description),
                  ("Kategori usulan", draft.proposal_category)] + fields
    return [label for label, value in fields if not value]


def _attachment(draft: ReviewRequestDraft, kind: str) -> submission.Attachment:
    return submission.Attachment(getattr(draft, f"{kind}_storage_key"), getattr(draft, f"{kind}_sha256"),
                                 getattr(draft, f"{kind}_filename"), getattr(draft, f"{kind}_size_bytes"))


@router.post(
    "/{draft_id}/submit",
    response_model=ReviewRequestResponse,
    status_code=status.HTTP_201_CREATED,
    responses={422: {"description": "Draf belum lengkap atau isiannya tidak lagi berlaku"},
               409: {"description": "Versi induk draf revisi tidak bisa direvisi lagi"}},
)
def submit_draft(
    draft_id: UUID,
    user=Depends(require_role("satker")),
    db: Session = Depends(get_db),
    scheduler: ReviewScheduler = Depends(get_review_scheduler),
):
    """**Kirim draf.** Pemeriksaannya sama dengan "Kirim pengajuan"/"Kirim revisi"; PDF draf dipakai tanpa diunggah
    ulang, lalu draf dihapus dan reviu dijalankan."""
    draft = _owned(db, user, draft_id)
    # Versi induk dikunci lebih dulu, sama urutannya dengan resubmit langsung (induk lalu draf).
    revising = submission.lock_revisable(db, user, draft.parent_request_id) if draft.parent_request_id else None
    draft = _owned(db, user, draft_id, lock=True)
    missing = _missing(draft)
    if missing:
        raise HTTPException(status_code=422, detail=f"Draf belum lengkap: {', '.join(missing)}")
    tor, rab = _attachment(draft, "tor"), _attachment(draft, "rab")
    if revising is not None:
        current, root = revising
        submission.check_revision_category(db, current, draft.proposal_category)
        record = submission.new_revision(db, current, draft.title, draft.description, draft.proposal_category, tor, rab)
        root.resubmission_count += 1
    else:
        row = submission.check_ro_row(db, user, draft.master_ro_row_id, draft.fiscal_year)
        submission.require_active_category(db, draft.proposal_category)
        record = submission.new_request(db, user, row, row.fiscal_year, draft.title, draft.description, draft.proposal_category, tor, rab)
    try:
        db.add(record)
        # Berkas berpindah ke pengajuan, jadi tidak ikut dihapus bersama draf.
        db.delete(draft)
        run = scheduler.create_run(db, record)
        db.commit()
        db.refresh(record)
    except Exception:
        db.rollback()
        raise
    submission.enqueue(db, scheduler, run, record)
    return record

