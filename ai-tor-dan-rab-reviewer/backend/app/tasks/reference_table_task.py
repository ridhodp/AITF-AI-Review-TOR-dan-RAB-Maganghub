"""Celery task: ekstraksi PDF SBM/BAS unggahan ROCAN menjadi draf tabel acuan."""
import io
import json
import logging
from datetime import datetime, timezone
from uuid import UUID

from billiard.exceptions import WorkerLostError
from celery.signals import task_failure, worker_ready
from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, engine
from app.models.reference_table import ReferenceTable, ReferenceTableRow, ReferenceTableStatus, ReferenceTableType
from app.services.file_storage import LocalFileStorageService
from app.services.reference_tables.extraction import Extracted, ExtractionError, extract_bas, extract_sbm
from app.tasks.celery_app import celery_app

logger = logging.getLogger(__name__)

TASK_NAME = "reference_table.extract"
STORAGE_DIR = "reference_tables"
RESTART_MESSAGE = "Pemrosesan terhenti karena worker dimulai ulang (mis. saat deploy). Hapus lalu unggah ulang PDF-nya."
LOST_MESSAGE = "Pemrosesan terhenti karena proses worker dimatikan ({reason}). Hapus lalu unggah ulang PDF-nya."
UNEXPECTED_MESSAGE = "Ekstraksi gagal karena kesalahan sistem ({error}). Hubungi pengembang bila terulang."


def fail_processing(db: Session, message: str, table_id: UUID | None = None) -> int:
    """Tandai tabel ``processing`` sebagai gagal untuk proses yang sudah pasti tidak berjalan lagi."""
    query = db.query(ReferenceTable).filter(ReferenceTable.status == ReferenceTableStatus.PROCESSING)
    if table_id is not None:
        query = query.filter(ReferenceTable.id == table_id)
    tables = query.all()
    for table in tables:
        table.status, table.error_message, table.processed_at = ReferenceTableStatus.FAILED, message, datetime.now(timezone.utc)
    db.commit()
    return len(tables)


def _in_session(fn, *args):
    # Sama dengan ingestion_task: handler sinyal berjalan di proses utama Celery; koneksi dilepas agar tidak terwariskan.
    db = SessionLocal()
    try:
        return fn(db, *args)
    finally:
        db.close()
        engine.dispose()


def requeue_pending(db: Session) -> list[str]:
    """Kirim ulang tabel ``pending`` ke antrean. Pesannya bisa hilang (worker lama yang belum mengenal task ini, atau
    Redis dimulai ulang); tanpa ini tabel tertahan "Menunggu" selamanya, tidak bisa dihapus, dan menahan unggahan
    berikutnya. Pesan yang ternyata masih ada di antrean tidak memproses dua kali: ``process`` hanya mengambil ``pending``."""
    ids = [str(table_id) for (table_id,) in
           db.query(ReferenceTable.id).filter(ReferenceTable.status == ReferenceTableStatus.PENDING).all()]
    for table_id in ids:
        celery_app.send_task(TASK_NAME, args=[table_id])
    return ids


@worker_ready.connect
def recover_tables(**_kwargs):
    _in_session(fail_processing, RESTART_MESSAGE)
    requeued = _in_session(requeue_pending)
    if requeued:
        logger.info("Tabel acuan menunggu dikirim ulang ke antrean: %s", ", ".join(requeued))


def _store(db: Session, table: ReferenceTable, result: Extracted) -> None:
    name = f"sbm_{table.fiscal_year}.json" if table.table_type == ReferenceTableType.SBM else "bas_belanja.json"
    content = json.dumps(result.data, ensure_ascii=False).encode("utf-8")
    table.json_storage_key = LocalFileStorageService().save_file(UploadFile(io.BytesIO(content), filename=name), STORAGE_DIR)
    db.add_all(ReferenceTableRow(table_id=table.id, row_number=number, values=row["values"], source_page=row.get("source_page"))
               for number, row in enumerate(result.rows, start=1))
    table.row_count = len(result.rows)
    table.warnings = result.warnings
    table.status = ReferenceTableStatus.DRAFT
    table.error_message = None


def process(db: Session, table_id: UUID) -> ReferenceTable | None:
    """Ekstrak PDF tabel *table_id* menjadi draf, atau tandai gagal dengan pesan untuk ROCAN.
    Hanya tabel ``pending``: pesan ganda (lihat ``requeue_pending``) dilewati."""
    table = db.get(ReferenceTable, table_id, with_for_update=True)
    if table is None or table.status != ReferenceTableStatus.PENDING:  # dihapus, atau sudah diambil pesan lain
        return table
    table.status, table.error_message = ReferenceTableStatus.PROCESSING, None
    db.commit()
    pdf = LocalFileStorageService()._absolute_path(table.pdf_storage_key)
    try:
        result = extract_sbm(pdf, table.fiscal_year) if table.table_type == ReferenceTableType.SBM else extract_bas(pdf)
    except ExtractionError as exc:
        table.status, table.error_message = ReferenceTableStatus.FAILED, str(exc)
    except Exception as exc:
        logger.exception("Ekstraksi tabel acuan %s gagal", table_id)
        table.status, table.error_message = ReferenceTableStatus.FAILED, UNEXPECTED_MESSAGE.format(error=type(exc).__name__)
    else:
        _store(db, table, result)
    table.processed_at = datetime.now(timezone.utc)
    db.commit()
    return table


@celery_app.task(name=TASK_NAME)
def extract_reference_table_task(table_id: str) -> dict:
    """Tidak diulang otomatis: ekstraksi deterministik, jadi kegagalan yang sama akan terulang."""
    db = SessionLocal()
    try:
        table = process(db, UUID(table_id))
        return {"table_id": table_id, "status": table.status.value if table else "missing"}
    finally:
        db.close()


@task_failure.connect
def _fail_lost_table(sender=None, exception=None, args=None, **_kwargs):
    if getattr(sender, "name", None) == TASK_NAME and isinstance(exception, WorkerLostError) and args:
        _in_session(fail_processing, LOST_MESSAGE.format(reason=exception), UUID(args[0]))
