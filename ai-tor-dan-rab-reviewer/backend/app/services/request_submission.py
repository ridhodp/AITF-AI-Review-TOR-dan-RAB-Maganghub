"""Aturan bersama pengajuan baru dan revisi: dipakai "Kirim" langsung dan "Kirim dari draf" agar keduanya tidak bisa
berbeda aturan. Masih melempar ``HTTPException`` seperti ``review_request_service``.
"""
import hashlib
import logging
from dataclasses import dataclass
from pathlib import PurePosixPath
from uuid import UUID

from fastapi import HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.input_validation import validate_upload_name
from app.models.master_ro import MasterRORow
from app.models.review_request import ReviewRequest, ReviewRequestStatus
from app.services import category_service
from app.services.file_storage import FileStorageService
from app.services.review_trigger import ReviewScheduler

logger = logging.getLogger(__name__)
SUBDIRECTORY = "tor_rab"  # draf memakai folder yang sama: berkasnya dipakai pengajuan tanpa disalin
SNAPSHOT_FIELDS = (
    "program_code", "program_name", "activity_code", "activity_name", "kro_code", "kro_name", "ro_code", "ro_name",
    "unit_eselon1_code", "unit_eselon1_name", "unit_eselon2_code", "unit_eselon2_name",
)


@dataclass(frozen=True)
class Attachment:
    """PDF yang sudah tersimpan di storage."""

    key: str
    sha256: str
    filename: str
    size: int


def read_pdf(file: UploadFile, label: str) -> bytes:
    """Baca berkas lalu periksa format dan ukurannya; posisi berkas dikembalikan ke awal."""
    validate_upload_name(file)
    if PurePosixPath(file.filename or "").suffix.lower() != ".pdf" or file.content_type != "application/pdf":
        raise HTTPException(status_code=422, detail=f"File {label} harus berformat PDF")
    contents: bytes = file.file.read(settings.max_file_size_bytes + 1)
    if not contents:
        raise HTTPException(status_code=422, detail=f"File {label} tidak boleh kosong")
    if len(contents) > settings.max_file_size_bytes:
        raise HTTPException(status_code=413, detail=f"Ukuran file {label} melebihi batas {settings.MAX_FILE_SIZE_MB} MB")
    if not contents.startswith(b"%PDF-"):
        raise HTTPException(status_code=422, detail=f"Isi file {label} bukan PDF yang valid")
    file.file.seek(0)
    return contents


def save_pdf(storage: FileStorageService, file: UploadFile, contents: bytes, fallback_name: str) -> Attachment:
    """Simpan PDF yang sudah diperiksa ``read_pdf``."""
    key = storage.save_file(file, SUBDIRECTORY)
    return Attachment(key, hashlib.sha256(contents).hexdigest(), file.filename or fallback_name, len(contents))


def discard_files(storage: FileStorageService, keys) -> None:
    """Hapus berkas yang tidak lagi dirujuk; berkas yang sudah tidak ada diabaikan."""
    for key in keys:
        if not key:
            continue
        try:
            storage.delete_file(key)
        except (FileNotFoundError, NotImplementedError):
            pass
        except OSError:
            logger.warning("Berkas %s tidak dapat dihapus dari storage", key)


def require_active_category(db: Session, category: str) -> None:
    """Kategori yang dinonaktifkan ROCAN tidak bisa diklaim di pengajuan baru."""
    if not category_service.is_active(db, category):
        raise HTTPException(status_code=422, detail=f"Kategori {category} sedang tidak dipakai; pilih kategori lain")


def find_root(db: Session, record: ReviewRequest) -> ReviewRequest:
    """Telusuri rantai induk sampai versi awal."""
    while record.parent_request_id is not None:
        parent = db.get(ReviewRequest, record.parent_request_id)
        if parent is None:
            break
        record = parent
    return record


def check_ro_row(db: Session, user, master_ro_row_id: UUID, fiscal_year: int | None) -> MasterRORow:
    """Baris Master RO harus ada, aktif, setahun dengan pengajuan, dan milik unit Satker (PRD K-05)."""
    row = db.get(MasterRORow, master_ro_row_id)
    if row is None:
        raise HTTPException(status_code=422, detail="Baris Master RO tidak ditemukan")
    if not row.is_active:
        raise HTTPException(status_code=422, detail="Baris Master RO tidak aktif")
    if fiscal_year is not None and row.fiscal_year != fiscal_year:
        raise HTTPException(status_code=422, detail="fiscal_year tidak sesuai dengan tahun baris Master RO")
    # Satker tanpa unit harus ditolak; kalau tidak, pengecekan unit di bawah terlewati.
    if not (user.unit_eselon1_code and user.unit_eselon2_code):
        raise HTTPException(status_code=422, detail="Akun Satker belum memiliki Unit Eselon I/II; hubungi Super Admin")
    # Kode Eselon II hanya unik di dalam Eselon I-nya, jadi unit dicocokkan sebagai pasangan.
    if (row.unit_eselon1_code, row.unit_eselon2_code) != (user.unit_eselon1_code, user.unit_eselon2_code):
        raise HTTPException(status_code=422, detail="Baris Master RO tidak tersedia untuk unit Anda")
    return row


def new_request(db: Session, user, row: MasterRORow, fiscal_year: int, title: str, description: str, category: str,
                tor: Attachment, rab: Attachment) -> ReviewRequest:
    """Pengajuan versi 1 dengan snapshot hierarki, unit, dan nomor+nama kategori saat ini."""
    return ReviewRequest(
        satker_id=user.id, master_ro_row_id=row.id, fiscal_year=fiscal_year,
        title=title, description=description, proposal_category=category,
        hierarchy_snapshot={name: getattr(row, name) for name in SNAPSHOT_FIELDS},
        category_snapshot=category_service.request_snapshot(db),
        **_files(tor, rab),
        status=ReviewRequestStatus.MENUNGGU_REVIEW, verified_without_ai=False, version_number=1, resubmission_count=0,
    )


def lock_revisable(db: Session, user, request_id: UUID) -> tuple[ReviewRequest, ReviewRequest]:
    """Versi yang boleh direvisi Satker ini, dikunci sampai commit, beserta versi awalnya."""
    # Dua resubmit bersamaan (mis. klik ganda) diproses bergantian, sehingga yang kedua melihat turunan yang pertama.
    current = db.get(ReviewRequest, request_id, with_for_update=True)
    if current is None or current.satker_id != user.id:
        raise HTTPException(status_code=404, detail="Permintaan review tidak ditemukan")
    if current.status != ReviewRequestStatus.SELESAI_REVISI:
        raise HTTPException(status_code=409, detail="Resubmisi hanya dapat dilakukan setelah status selesai_revisi")
    # Status versi lama tidak berubah setelah resubmit; tanpa cek ini riwayat versinya bisa bercabang.
    if current.resubmissions:
        raise HTTPException(status_code=409, detail="Versi ini sudah direvisi; resubmisi hanya dapat dilakukan dari versi terbaru")
    # Jumlah resubmisi tidak dibatasi (permintaan ROCAN, PRD K-35); hitungannya tetap dicatat di versi awal.
    return current, find_root(db, current)


def check_revision_category(db: Session, current: ReviewRequest, category: str | None) -> None:
    """Kategori lama tetap boleh dipakai walau kini nonaktif; kategori baru harus aktif."""
    if category is not None and category != current.proposal_category:
        require_active_category(db, category)


def new_revision(db: Session, current: ReviewRequest, title: str | None, description: str | None, category: str | None,
                 tor: Attachment, rab: Attachment) -> ReviewRequest:
    """Versi berikutnya; hierarki tidak berubah, isian kosong ikut versi induk. Nomor+nama kategori diambil saat
    revisi dikirim (versi ini diajukan dengan katalog saat itu)."""
    return ReviewRequest(
        satker_id=current.satker_id, master_ro_row_id=current.master_ro_row_id, fiscal_year=current.fiscal_year,
        title=title if title is not None else current.title,
        description=description if description is not None else current.description,
        proposal_category=category or current.proposal_category,
        hierarchy_snapshot=current.hierarchy_snapshot,
        category_snapshot=category_service.request_snapshot(db),
        **_files(tor, rab),
        status=ReviewRequestStatus.MENUNGGU_REVIEW, verified_without_ai=False,
        version_number=current.version_number + 1, parent_request_id=current.id, resubmission_count=0,
    )


def enqueue(db: Session, scheduler: ReviewScheduler, run, record: ReviewRequest) -> None:
    """Kirim run ke worker setelah commit. Pengajuan tetap tersimpan walau antrean gagal (status jadi gagal)."""
    if run is not None and not scheduler.enqueue(db, run):
        db.refresh(record)


def _files(tor: Attachment, rab: Attachment) -> dict:
    return {
        "tor_storage_key": tor.key, "tor_sha256": tor.sha256, "tor_filename": tor.filename, "tor_size_bytes": tor.size,
        "rab_storage_key": rab.key, "rab_sha256": rab.sha256, "rab_filename": rab.filename, "rab_size_bytes": rab.size,
    }
