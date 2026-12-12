"""Endpoint tabel acuan SBM/BAS yang dibaca pemeriksaan IV.B dan IV.C.

SBM unik per tahun anggaran, BAS satu untuk semua tahun. ROCAN mengunggah PDF peraturan; worker mengekstraknya menjadi
draf pengganti. Draf diperiksa (peringatan ekstraksi dan isi tabel) lalu diaktifkan; saat itu versi aktif lama dihapus
(tabel bawaan sistem hanya disembunyikan). Tabel bawaan yang sedang dipakai ikut tampil di daftar (``id``
``bawaan-sbm-2027``/``bawaan-bas``) agar ROCAN tahu tabel yang sedang dipakai.

Satuan Kerja hanya membaca tabel yang sedang dipakai (versi aktif atau tabel bawaan); draf, unggahan yang diproses atau
gagal, serta unggah, aktifkan, dan hapus tetap untuk ROCAN.
"""
import hashlib
import json
from functools import lru_cache
from pathlib import PurePosixPath
from typing import Literal
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from fastapi.responses import JSONResponse
from sqlalchemy import Text, cast
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.input_validation import clean_text, validate_upload_name
from app.core.pagination import TOTAL_COUNT_HEADER, Page, paginate
from app.core.rbac import require_role
from app.core.search import ESCAPE, like_pattern
from app.models.reference_table import ReferenceTable, ReferenceTableRow, ReferenceTableStatus, ReferenceTableType
from app.models.user import User, UserRole
from app.schemas.reference_table import ReferenceTableResponse, ReferenceTableRowResponse
from app.services.file_storage import FileStorageService, get_file_storage_service
from app.services.reference_tables import versions
from app.services.reference_tables.builtin import BUILTIN, TableFile
from app.services.reference_tables.extraction import view_rows
from app.tasks.celery_app import celery_app

router = APIRouter(prefix="/reference-tables", tags=["reference-tables"])

TASK_NAME = "reference_table.extract"
BUILTIN_PREFIX = "bawaan-"
_BUSY = (ReferenceTableStatus.PENDING, ReferenceTableStatus.PROCESSING)


def builtin_id(table: TableFile) -> str:
    return f"{BUILTIN_PREFIX}{table.table_type}" + (f"-{table.fiscal_year}" if table.fiscal_year is not None else "")


def _resolve(db: Session, table_id: str, *, lock: bool = False) -> ReferenceTable | TableFile:
    """Versi unggahan ROCAN atau tabel bawaan yang sedang dipakai; 404 bila tidak ada atau tabel bawaannya sudah diganti."""
    builtin = next((table for table in BUILTIN if builtin_id(table) == table_id), None)
    if builtin is not None:
        if builtin.key in _active_keys(db):
            raise HTTPException(status_code=404, detail="Tabel bawaan ini sudah diganti tabel unggahan")
        return builtin
    try:
        version = db.get(ReferenceTable, UUID(table_id), with_for_update=lock)
    except ValueError:
        version = None
    if version is None:
        raise HTTPException(status_code=404, detail="Tabel acuan tidak ditemukan")
    return version


def _in_use(table: ReferenceTable | TableFile) -> bool:
    return isinstance(table, TableFile) or table.status == ReferenceTableStatus.ACTIVE


def _readable(db: Session, table_id: str, user: User) -> ReferenceTable | TableFile:
    """Seperti ``_resolve``; Satuan Kerja mendapat 404 untuk tabel yang belum atau tidak lagi dipakai."""
    table = _resolve(db, table_id)
    if user.role != UserRole.ROCAN and not _in_use(table):
        raise HTTPException(status_code=404, detail="Tabel acuan tidak ditemukan")
    return table


@lru_cache(maxsize=8)
def _builtin_rows(table: TableFile) -> list[dict]:
    return view_rows(table.table_type, json.loads(table.path.read_text(encoding="utf-8-sig")))


def _version_response(db: Session, table: ReferenceTable) -> ReferenceTableResponse:
    active = table.status == ReferenceTableStatus.ACTIVE
    return ReferenceTableResponse(
        id=str(table.id), table_type=table.table_type.value, fiscal_year=table.fiscal_year, legal_basis=table.legal_basis,
        status=table.status.value, is_builtin=False, filename=table.filename, row_count=table.row_count,
        warnings=table.warnings or [], error_message=table.error_message, uploaded_at=table.created_at,
        activated_at=table.activated_at, replacement=versions.replacement_label(db, table) if active else None)


def _builtin_response(table: TableFile) -> ReferenceTableResponse:
    return ReferenceTableResponse(
        id=builtin_id(table), table_type=table.table_type, fiscal_year=table.fiscal_year, legal_basis=table.legal_basis,
        status=ReferenceTableStatus.ACTIVE.value, is_builtin=True, filename=None, row_count=len(_builtin_rows(table)), warnings=[], error_message=None,
        uploaded_at=None, activated_at=None)


def _active_keys(db: Session) -> set:
    return {(version.table_type.value, version.fiscal_year) for version in versions.active_versions(db)}


def _response(db: Session, table: ReferenceTable | TableFile) -> ReferenceTableResponse:
    return _builtin_response(table) if isinstance(table, TableFile) else _version_response(db, table)


def _commit(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:  # perubahan bersamaan: indeks "satu aktif dan satu calon per jenis dan tahun"
        db.rollback()
        raise HTTPException(status_code=409, detail="Tabel ini baru saja diubah pengguna lain; muat ulang halaman") from exc


def _delete_files(storage: FileStorageService, keys: list[str]) -> None:
    for key in keys:
        try:
            storage.delete_file(key)
        except (FileNotFoundError, NotImplementedError):
            pass


@router.get("", response_model=list[ReferenceTableResponse])
def list_reference_tables(user=Depends(require_role("rocan", "satker")), db: Session = Depends(get_db)):
    """SBM (tahun terbaru dulu) lalu BAS. Per jenis dan tahun: calon pengganti (bila ada, hanya untuk ROCAN) lalu tabel
    yang dipakai, yaitu versi aktif unggahan atau tabel bawaan."""
    active_keys = _active_keys(db)
    uploads = db.query(ReferenceTable)
    if user.role != UserRole.ROCAN:
        uploads = uploads.filter(ReferenceTable.status == ReferenceTableStatus.ACTIVE)
    items = [_version_response(db, table) for table in uploads.all()]
    items += [_builtin_response(table) for table in BUILTIN if table.key not in active_keys]
    items.sort(key=lambda item: (item.table_type != "sbm", -(item.fiscal_year or 0), item.status == ReferenceTableStatus.ACTIVE.value))
    return items


@router.post("", response_model=ReferenceTableResponse, status_code=status.HTTP_202_ACCEPTED,
             responses={409: {"description": "PDF yang sama sudah diunggah untuk tabel ini (body memuat `id`-nya), atau unggahan "
                                             "sebelumnya untuk jenis dan tahun ini masih diproses"}})
def upload_reference_table(
    file: UploadFile = File(...),
    table_type: Literal["sbm", "bas"] = Form(...),
    legal_basis: str = Form(..., min_length=1, max_length=255),
    fiscal_year: int | None = Form(None, ge=2000, le=2100),
    user=Depends(require_role("rocan")),
    db: Session = Depends(get_db),
    storage: FileStorageService = Depends(get_file_storage_service),
):
    """Unggah PDF SBM (wajib dengan tahun anggaran) atau BAS (berlaku untuk semua tahun); diekstrak asinkron menjadi draf
    pengganti tabel yang sedang dipakai. Draf atau unggahan gagal yang sudah ada untuk jenis dan tahun ini dihapus."""
    legal_basis = clean_text(legal_basis, "Dasar hukum")
    if table_type == "sbm" and fiscal_year is None:
        raise HTTPException(status_code=422, detail="Tahun anggaran wajib diisi untuk SBM")
    if table_type == "bas":
        fiscal_year = None
    validate_upload_name(file)
    if PurePosixPath(file.filename or "").suffix.lower() != ".pdf":
        raise HTTPException(status_code=422, detail="File harus berformat PDF")
    limit = settings.REFERENCE_DOCUMENT_MAX_FILE_SIZE_MB * 1024 * 1024
    contents = file.file.read(limit + 1)
    if not contents:
        raise HTTPException(status_code=422, detail="File tidak boleh kosong")
    if len(contents) > limit:
        raise HTTPException(status_code=413, detail=f"Ukuran file melebihi batas {settings.REFERENCE_DOCUMENT_MAX_FILE_SIZE_MB} MB")
    if not contents.startswith(b"%PDF-"):
        raise HTTPException(status_code=422, detail="Isi file tidak sesuai dengan formatnya")
    file.file.seek(0)

    kind = ReferenceTableType(table_type)
    sha256 = hashlib.sha256(contents).hexdigest()
    duplicate = versions.same_key(db.query(ReferenceTable), kind, fiscal_year).filter(
        ReferenceTable.sha256 == sha256, ReferenceTable.status != ReferenceTableStatus.FAILED).first()
    if duplicate is not None:
        return JSONResponse(status_code=409, content={"detail": "PDF yang sama sudah diunggah untuk tabel ini", "id": str(duplicate.id)})

    previous = versions.candidate(db, kind, fiscal_year)
    if previous is not None and previous.status in _BUSY:
        raise HTTPException(status_code=409, detail="Unggahan sebelumnya untuk tabel ini masih diproses; tunggu sampai selesai")

    stale = versions.remove(db, previous) if previous is not None else []
    key = storage.save_file(file, "reference_tables")
    table = ReferenceTable(table_type=kind, fiscal_year=fiscal_year, legal_basis=legal_basis, filename=file.filename,
                           sha256=sha256, pdf_storage_key=key, status=ReferenceTableStatus.PENDING, created_by=user.id)
    db.add(table)
    try:
        _commit(db)
    except HTTPException:
        _delete_files(storage, [key])
        raise
    _delete_files(storage, stale)
    db.refresh(table)
    try:
        celery_app.send_task(TASK_NAME, args=[str(table.id)])
    except Exception as exc:
        table.status = ReferenceTableStatus.FAILED
        table.error_message = "Antrean pemrosesan tidak tersedia. Hapus lalu unggah ulang PDF-nya beberapa saat lagi."
        db.commit()
        raise HTTPException(status_code=503, detail="Antrean pemrosesan tidak tersedia; coba beberapa saat lagi") from exc
    return _version_response(db, table)


@router.get("/{table_id}", response_model=ReferenceTableResponse)
def get_reference_table(table_id: str, user=Depends(require_role("rocan", "satker")), db: Session = Depends(get_db)):
    return _response(db, _readable(db, table_id, user))


@router.get("/{table_id}/rows", response_model=list[ReferenceTableRowResponse])
def list_reference_table_rows(
    table_id: str,
    response: Response,
    search: str | None = Query(None, max_length=200),
    page: Page = Depends(),
    user=Depends(require_role("rocan", "satker")),
    db: Session = Depends(get_db),
):
    """Isi tabel seperti urutan di dokumen; `search` mencari di semua kolom. Paginasi `limit`/`offset`; total di `X-Total-Count`."""
    table = _readable(db, table_id, user)
    needle = " ".join((search or "").split())
    if isinstance(table, TableFile):
        rows = _builtin_rows(table)
        if needle:
            rows = [row for row in rows if any(needle.casefold() in value.casefold() for value in row["values"].values())]
        response.headers[TOTAL_COUNT_HEADER] = str(len(rows))
        return rows[page.offset:page.offset + page.limit]
    query = db.query(ReferenceTableRow).filter(ReferenceTableRow.table_id == table.id)
    if needle:
        query = query.filter(cast(ReferenceTableRow.values, Text).ilike(like_pattern(needle), escape=ESCAPE))
    return paginate(query.order_by(ReferenceTableRow.row_number, ReferenceTableRow.id), page, response)


@router.get("/{table_id}/file", response_class=Response, responses={404: {"description": "Tabel atau PDF-nya tidak ada"}})
def get_reference_table_file(
    table_id: str,
    user=Depends(require_role("rocan", "satker")),
    db: Session = Depends(get_db),
    storage: FileStorageService = Depends(get_file_storage_service),
) -> Response:
    """PDF sumber, untuk mencocokkan hasil ekstraksi. Tabel bawaan tidak punya PDF di aplikasi."""
    table = _readable(db, table_id, user)
    if isinstance(table, TableFile):
        raise HTTPException(status_code=404, detail="Tabel bawaan tidak punya berkas PDF")
    try:
        content = storage.get_file(table.pdf_storage_key)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Berkas PDF tidak tersedia")
    ascii_name = "".join(c if c.isascii() and c.isprintable() and c not in '"\\' else "_" for c in table.filename)
    return Response(content=content, media_type="application/pdf", headers={
        "Content-Disposition": f"inline; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(table.filename, safe='')}",
        "X-Content-Type-Options": "nosniff"})




@router.post("/{table_id}/activate", response_model=ReferenceTableResponse)
def activate_reference_table(
    table_id: str,
    _user=Depends(require_role("rocan")),
    db: Session = Depends(get_db),
    storage: FileStorageService = Depends(get_file_storage_service),
):
    """Pakai draf ini untuk pemeriksaan berikutnya. Versi aktif lama untuk jenis dan tahun yang sama dihapus beserta
    berkasnya (tabel bawaan hanya disembunyikan). Hasil reviu yang sudah selesai tidak berubah."""
    table = _resolve(db, table_id, lock=True)
    if isinstance(table, TableFile) or table.status != ReferenceTableStatus.DRAFT:
        raise HTTPException(status_code=409, detail="Hanya draf yang dapat diaktifkan")
    stale = versions.activate(db, table)
    _commit(db)
    _delete_files(storage, stale)
    return _response(db, table)


@router.delete("/{table_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_reference_table(
    table_id: str,
    _user=Depends(require_role("rocan")),
    db: Session = Depends(get_db),
    storage: FileStorageService = Depends(get_file_storage_service),
) -> None:
    """Hapus draf, unggahan yang gagal, atau versi aktif unggahan (pemeriksaan lalu memakai `replacement`). Tabel bawaan
    tidak bisa dihapus; unggahan yang masih diproses ditunggu dulu."""
    table = _resolve(db, table_id, lock=True)
    if isinstance(table, TableFile):
        raise HTTPException(status_code=409, detail="Tabel bawaan tidak dapat dihapus; unggah dokumen baru untuk menggantinya")
    if table.status in _BUSY:
        raise HTTPException(status_code=409, detail="Tabel ini masih diproses; tunggu sampai selesai")
    stale = versions.remove(db, table)
    db.commit()
    _delete_files(storage, stale)
