"""ROCAN endpoints for reference documents, the RAG corpus (contract §3.8, PRD FR-DOC-01..07)."""
import hashlib
from pathlib import PurePosixPath
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.input_validation import clean_text, validate_office_archive, validate_upload_name
from app.core.pagination import Page, paginate
from app.core.rbac import require_role
from app.models.reference_document import ReferenceDocument, ReferenceDocumentStatus, ReferenceDocumentValidity
from app.models.user import UserRole
from app.schemas.reference_document import ReferenceDocumentPublic, ReferenceDocumentResponse, ReferenceDocumentUpdate
from app.services.file_storage import FileStorageService, get_file_storage_service
from app.services.ingestion_data_acuan.categories import TABLE_ROWS_NOT_EMBEDDED, VALID_CATEGORIES
from app.services.ingestion_data_acuan.pipeline import delete_document_chunks, set_document_payload, set_document_status
from app.tasks.celery_app import celery_app

router = APIRouter(prefix="/reference-documents", tags=["reference-documents"])

# DOCX and XLSX are ZIP containers.
_SIGNATURES = {".pdf": b"%PDF-", ".docx": b"PK\x03\x04", ".xlsx": b"PK\x03\x04"}
_DUPLICATE = {409: {"description": "Dokumen dengan checksum sama sudah ada; body memuat `id` dokumen tersebut"}}


def _get_or_404(db: Session, doc_id: UUID) -> ReferenceDocument:
    doc = db.get(ReferenceDocument, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Dokumen acuan tidak ditemukan")
    return doc


def _duplicate(doc_id: UUID) -> JSONResponse:
    return JSONResponse(status_code=409, content={"detail": "Dokumen dengan isi yang sama sudah diunggah", "id": str(doc_id)})


def _enqueue(db: Session, doc: ReferenceDocument) -> ReferenceDocument:
    try:
        celery_app.send_task("reference_document.ingest", args=[str(doc.id)])
    except Exception as exc:
        # Broker down: mark failed so the document can be re-ingested instead of sitting in pending forever.
        doc.status = ReferenceDocumentStatus.FAILED
        doc.error_message = f"Gagal menjadwalkan ingestion: {exc}"[:4000]
        db.commit()
        raise HTTPException(status_code=503, detail="Antrean ingestion tidak tersedia; coba reingest beberapa saat lagi") from exc
    return doc


def _reprocess(db: Session, doc: ReferenceDocument) -> ReferenceDocument:
    doc.status = ReferenceDocumentStatus.PENDING
    doc.error_message = None
    doc.needs_reingest = False  # this run embeds the current title and year
    db.commit()
    db.refresh(doc)
    return _enqueue(db, doc)


@router.post("", response_model=ReferenceDocumentResponse, status_code=status.HTTP_202_ACCEPTED, responses=_DUPLICATE)
def upload_reference_document(
    file: UploadFile = File(...),
    title: str = Form(..., min_length=1, max_length=500),
    doc_type: str = Form(...),
    validity: ReferenceDocumentValidity = Form(...),
    number: str | None = Form(None, max_length=255),
    effective_year: int | None = Form(None, ge=1945, le=2100),
    user=Depends(require_role("rocan")),
    db: Session = Depends(get_db),
    storage: FileStorageService = Depends(get_file_storage_service),
):
    """Unggah dokumen acuan; ingestion berjalan asinkron (status awal `pending`)."""
    if doc_type not in VALID_CATEGORIES:
        raise HTTPException(status_code=422, detail=f"doc_type harus salah satu dari: {', '.join(VALID_CATEGORIES)}")
    title = clean_text(title, "Judul dokumen")
    number = clean_text(number, "Nomor dokumen", required=False) if number is not None else None
    validate_upload_name(file)
    suffix = PurePosixPath(file.filename or "").suffix.lower()
    if suffix not in _SIGNATURES:
        raise HTTPException(status_code=422, detail="File harus berformat PDF, DOCX, atau XLSX")
    limit = settings.REFERENCE_DOCUMENT_MAX_FILE_SIZE_MB * 1024 * 1024
    contents = file.file.read(limit + 1)
    if not contents:
        raise HTTPException(status_code=422, detail="File tidak boleh kosong")
    if len(contents) > limit:
        raise HTTPException(status_code=413, detail=f"Ukuran file melebihi batas {settings.REFERENCE_DOCUMENT_MAX_FILE_SIZE_MB} MB")
    if not contents.startswith(_SIGNATURES[suffix]):
        raise HTTPException(status_code=422, detail="Isi file tidak sesuai dengan formatnya")
    if suffix != ".pdf":
        validate_office_archive(contents, suffix, limit)
    file.file.seek(0)

    sha256 = hashlib.sha256(contents).hexdigest()
    existing = db.query(ReferenceDocument).filter(ReferenceDocument.sha256 == sha256).first()
    if existing is not None:
        return _duplicate(existing.id)

    key = storage.save_file(file, "reference_documents")
    doc = ReferenceDocument(
        title=title, doc_type=doc_type, number=number or None, effective_year=effective_year,
        validity=validity, filename=file.filename, sha256=sha256, storage_key=key,
        status=ReferenceDocumentStatus.PENDING, uploaded_by=user.id,
    )
    try:
        db.add(doc)
        db.commit()
    except Exception as exc:
        db.rollback()
        try:
            storage.delete_file(key)
        except (FileNotFoundError, NotImplementedError):
            pass
        # Same file uploaded concurrently: the unique sha256 constraint caught it.
        if isinstance(exc, IntegrityError):
            existing = db.query(ReferenceDocument).filter(ReferenceDocument.sha256 == sha256).first()
            if existing is not None:
                return _duplicate(existing.id)
        raise
    db.refresh(doc)
    return _enqueue(db, doc)


@router.get("", response_model=list[ReferenceDocumentResponse])
def list_reference_documents(
    response: Response,
    status_filter: ReferenceDocumentStatus | None = Query(None, alias="status"),
    doc_type: str | None = Query(None),
    validity: ReferenceDocumentValidity | None = Query(None),
    page: Page = Depends(),
    _user=Depends(require_role("rocan")),
    db: Session = Depends(get_db),
):
    """Daftar dokumen acuan, terbaru dulu. Paginasi `limit`/`offset`; total di `X-Total-Count`."""
    query = db.query(ReferenceDocument)
    if status_filter is not None:
        query = query.filter(ReferenceDocument.status == status_filter)
    if doc_type is not None:
        query = query.filter(ReferenceDocument.doc_type == doc_type)
    if validity is not None:
        query = query.filter(ReferenceDocument.validity == validity)
    return paginate(query.order_by(ReferenceDocument.uploaded_at.desc(), ReferenceDocument.id.desc()), page, response)


# Didefinisikan sebelum "/{doc_id}" agar "active" tidak dibaca sebagai doc_id.
@router.get("/active", response_model=list[ReferenceDocumentPublic])
def list_active_reference_documents(
    response: Response,
    doc_type: str | None = Query(None),
    validity: ReferenceDocumentValidity | None = Query(None),
    page: Page = Depends(),
    _user=Depends(require_role("rocan", "satker")),
    db: Session = Depends(get_db),
):
    """**Dokumen acuan yang dipakai** (aktif), untuk dibaca Satuan Kerja. Hanya metadata; tidak bisa diubah dari sini.

    Dokumen yang gagal diproses, menunggu, atau dinonaktifkan tidak ditampilkan. Paginasi `limit`/`offset`; total di `X-Total-Count`.
    """
    query = db.query(ReferenceDocument).filter(ReferenceDocument.status == ReferenceDocumentStatus.ACTIVE)
    if doc_type is not None:
        query = query.filter(ReferenceDocument.doc_type == doc_type)
    if validity is not None:
        query = query.filter(ReferenceDocument.validity == validity)
    return paginate(query.order_by(ReferenceDocument.title, ReferenceDocument.id), page, response)


@router.get("/{doc_id}", response_model=ReferenceDocumentResponse)
def get_reference_document(doc_id: UUID, _user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    return _get_or_404(db, doc_id)


_MEDIA_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


@router.get("/{doc_id}/file", response_class=Response, responses={404: {"description": "Dokumen atau berkasnya tidak ada"}})
def get_reference_document_file(
    doc_id: UUID,
    user=Depends(require_role("rocan", "satker")),
    db: Session = Depends(get_db),
    storage: FileStorageService = Depends(get_file_storage_service),
) -> Response:
    """Berkas asli dokumen acuan (PDF ditampilkan di browser, DOCX/XLSX diunduh). Path storage tidak diekspos.

    Satuan Kerja hanya bisa membuka dokumen yang sedang dipakai (aktif), seperti di daftar ``/active``.
    """
    doc = _get_or_404(db, doc_id)
    if user.role != UserRole.ROCAN and doc.status != ReferenceDocumentStatus.ACTIVE:
        raise HTTPException(status_code=404, detail="Dokumen acuan tidak ditemukan")
    try:
        content = storage.get_file(doc.storage_key)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Berkas dokumen acuan tidak tersedia")
    suffix = PurePosixPath(doc.filename).suffix.lower()
    ascii_name = "".join(c if c.isascii() and c.isprintable() and c not in '"\\' else "_" for c in doc.filename)
    disposition = "inline" if suffix == ".pdf" else "attachment"
    return Response(
        content=content,
        media_type=_MEDIA_TYPES.get(suffix, "application/octet-stream"),
        headers={
            "Content-Disposition": f"{disposition}; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(doc.filename, safe='')}",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/{doc_id}/reingest", response_model=ReferenceDocumentResponse, status_code=status.HTTP_202_ACCEPTED)
def reingest_reference_document(doc_id: UUID, _user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    """Ingest ulang; chunk lama baru diganti setelah ingestion baru berhasil.

    Dokumen `pending` juga boleh: tugasnya bisa hilang saat worker dimatikan paksa (deploy), lalu tertahan "Menunggu".
    Tugas kembar aman: yang datang setelah dokumennya selesai dilewati.
    """
    doc = _get_or_404(db, doc_id)
    # shortcut: check-then-set is not atomic; a double click can enqueue twice (harmless: point ids are deterministic).
    if doc.status not in (ReferenceDocumentStatus.ACTIVE, ReferenceDocumentStatus.FAILED, ReferenceDocumentStatus.PENDING):
        raise HTTPException(status_code=409, detail=f"Dokumen berstatus {doc.status.value} tidak dapat di-ingest ulang")
    return _reprocess(db, doc)


@router.put("/{doc_id}", response_model=ReferenceDocumentResponse)
def update_reference_document(
    doc_id: UUID, body: ReferenceDocumentUpdate, _user=Depends(require_role("rocan")), db: Session = Depends(get_db),
):
    """Ubah metadata. Label chunk di Qdrant ikut diperbarui; vektornya tidak (judul dan tahun lama tetap di
    teks yang di-embed sampai Proses ulang, ditandai `needs_reingest`). Pindah jenis ke/dari SBM/BAS mengubah
    isi chunk, jadi dokumen aktif langsung di-ingest ulang."""
    # Row lock: the ingestion worker must not read the old metadata while it is being changed.
    doc = db.get(ReferenceDocument, doc_id, with_for_update=True)
    if doc is None:
        raise HTTPException(status_code=404, detail="Dokumen acuan tidak ditemukan")
    if body.doc_type not in VALID_CATEGORIES:
        raise HTTPException(status_code=422, detail=f"doc_type harus salah satu dari: {', '.join(VALID_CATEGORIES)}")
    if doc.status in (ReferenceDocumentStatus.PENDING, ReferenceDocumentStatus.PROCESSING):
        raise HTTPException(status_code=409, detail="Dokumen sedang diproses; ubah setelah pemrosesan selesai")
    rechunk = (doc.doc_type in TABLE_ROWS_NOT_EMBEDDED) != (body.doc_type in TABLE_ROWS_NOT_EMBEDDED)
    if rechunk and doc.status == ReferenceDocumentStatus.INACTIVE:
        raise HTTPException(
            status_code=409,
            detail="Aktifkan dokumen lebih dulu: mengubah jenis ke atau dari SBM/BAS memproses ulang dokumen",
        )
    if doc.status in (ReferenceDocumentStatus.ACTIVE, ReferenceDocumentStatus.INACTIVE):
        try:
            set_document_payload(str(doc.id), {"title": body.title, "category": body.doc_type,
                                               "effective_year": body.effective_year, "number": body.number})
        except Exception as exc:
            raise HTTPException(status_code=503, detail="Qdrant tidak dapat dihubungi; metadata tidak diubah") from exc
        # Judul and tahun are part of the embedded text, so the vectors are outdated until Proses ulang.
        # shortcut: changing them back keeps the mark; store the embedded values if that ever matters.
        if (body.title, body.effective_year) != (doc.title, doc.effective_year):
            doc.needs_reingest = True
    for field, value in body.model_dump().items():
        setattr(doc, field, value)
    if rechunk and doc.status == ReferenceDocumentStatus.ACTIVE:
        return _reprocess(db, doc)
    db.commit()
    db.refresh(doc)
    return doc


@router.delete("/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_reference_document(
    doc_id: UUID,
    _user=Depends(require_role("rocan")),
    db: Session = Depends(get_db),
    storage: FileStorageService = Depends(get_file_storage_service),
) -> None:
    """Hapus dokumen beserta berkas dan chunk-nya; berkas yang sama lalu bisa diunggah lagi. Dokumen yang sedang diproses tidak bisa dihapus."""
    # Row lock: a Celery retry that flips it to processing now waits, then finds the row gone and indexes nothing.
    doc = db.get(ReferenceDocument, doc_id, with_for_update=True)
    if doc is None:
        raise HTTPException(status_code=404, detail="Dokumen acuan tidak ditemukan")
    if doc.status in (ReferenceDocumentStatus.PENDING, ReferenceDocumentStatus.PROCESSING):
        raise HTTPException(status_code=409, detail=f"Dokumen berstatus {doc.status.value} tidak dapat dihapus; tunggu sampai selesai diproses")
    try:
        # A failed re-ingest keeps the previous chunks, and retrieval still serves them.
        delete_document_chunks(str(doc.id))
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Qdrant tidak dapat dihubungi; dokumen tidak dihapus") from exc
    key = doc.storage_key
    db.delete(doc)
    db.commit()
    try:
        storage.delete_file(key)
    except (FileNotFoundError, NotImplementedError):
        pass


def _switch(db: Session, doc_id: UUID, required: ReferenceDocumentStatus, target: ReferenceDocumentStatus) -> ReferenceDocument:
    doc = _get_or_404(db, doc_id)
    if doc.status != required:
        raise HTTPException(status_code=409, detail=f"Hanya dokumen berstatus {required.value} yang dapat diubah menjadi {target.value}")
    try:
        set_document_status(str(doc.id), target.value)  # Qdrant first: retrieval must never serve chunks the DB calls inactive
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Qdrant tidak dapat dihubungi; status dokumen tidak diubah") from exc
    doc.status = target
    db.commit()
    db.refresh(doc)
    return doc


@router.post("/{doc_id}/deactivate", response_model=ReferenceDocumentResponse)
def deactivate_reference_document(doc_id: UUID, _user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    """Nonaktifkan; chunk dokumen tidak lagi diambil retrieval."""
    return _switch(db, doc_id, ReferenceDocumentStatus.ACTIVE, ReferenceDocumentStatus.INACTIVE)


@router.post("/{doc_id}/activate", response_model=ReferenceDocumentResponse)
def activate_reference_document(doc_id: UUID, _user=Depends(require_role("rocan")), db: Session = Depends(get_db)):
    """Aktifkan kembali dokumen yang sebelumnya dinonaktifkan."""
    return _switch(db, doc_id, ReferenceDocumentStatus.INACTIVE, ReferenceDocumentStatus.ACTIVE)
