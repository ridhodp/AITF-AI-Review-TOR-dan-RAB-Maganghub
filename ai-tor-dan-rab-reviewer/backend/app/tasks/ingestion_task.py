"""Celery task driving ReferenceDocument state through Docling and Qdrant indexing."""
import logging
import time
from datetime import datetime, timezone
from uuid import UUID

from billiard.exceptions import WorkerLostError
from celery.signals import task_failure, worker_ready
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, engine
from app.models.reference_document import ReferenceDocument, ReferenceDocumentStatus
from app.services.file_storage import LocalFileStorageService
from app.services.ingestion_data_acuan.docling import convert_pdf
from app.services.ingestion_data_acuan.pipeline import ingest_response
from app.tasks.celery_app import celery_app

logger = logging.getLogger(__name__)

TASK_NAME = "reference_document.ingest"

LOST_MESSAGE = (
    "Pemrosesan terhenti karena proses worker dimatikan ({reason}), biasanya karena memori server habis "
    "untuk dokumen sebesar ini. Coba Proses ulang, atau unggah dokumen yang lebih kecil."
)
RESTART_MESSAGE = "Pemrosesan terhenti karena worker dimulai ulang (mis. saat deploy). Klik Proses ulang."
RETRY_DELAY_SECONDS = 60


def failure_state(exc: Exception, attempt: int, max_retries: int) -> tuple[ReferenceDocumentStatus, str, bool]:
    """Status dan pesan dokumen setelah satu percobaan gagal; ``attempt`` = jumlah pengulangan yang sudah terjadi.

    Selama task masih akan mengulang, dokumen tetap ``processing`` (pesannya mencatat percobaan yang gagal). ``failed``
    hanya bila tidak ada lagi percobaan, atau galatnya tidak layak diulang. Sebelumnya dokumen ditandai ``failed`` pada
    tiap percobaan, sehingga tampak gagal padahal worker masih mengulang.
    """
    will_retry = getattr(exc, "retryable", True) is not False and attempt < max_retries
    message = f"{type(exc).__name__}: {exc}"
    if will_retry:
        message = (f"Percobaan {attempt + 1} dari {max_retries + 1} gagal, mencoba lagi dalam {RETRY_DELAY_SECONDS} detik. "
                   + message)
    status = ReferenceDocumentStatus.PROCESSING if will_retry else ReferenceDocumentStatus.FAILED
    return status, message[:4000], will_retry


def fail_processing(db: Session, message: str, doc_id: UUID | None = None) -> int:
    """Tandai dokumen `processing` sebagai gagal, untuk proses yang sudah pasti tidak berjalan lagi.

    Tanpa ini statusnya tertahan selamanya: tugas sudah di-ack saat diterima, jadi tidak ada yang
    mengulang atau menandainya ketika proses worker mati.
    """
    query = db.query(ReferenceDocument).filter(ReferenceDocument.status == ReferenceDocumentStatus.PROCESSING)
    if doc_id is not None:
        query = query.filter(ReferenceDocument.id == doc_id)
    docs = query.all()
    now = datetime.now(timezone.utc)
    for doc in docs:
        doc.status, doc.error_message, doc.processed_at = ReferenceDocumentStatus.FAILED, message, now
    db.commit()
    return len(docs)


def _in_session(fn, *args):
    # Handler sinyal berjalan di proses utama Celery, yang mem-fork proses worker baru;
    # koneksi dilepas agar tidak terwariskan ke proses anak.
    db = SessionLocal()
    try:
        return fn(db, *args)
    finally:
        db.close()
        engine.dispose()


def requeue_pending(db: Session) -> int:
    """Kirim ulang tugas setiap dokumen `pending`, untuk dokumen yang tugasnya bisa saja hilang.

    Worker mengambil beberapa tugas dari antrean sebelum mengerjakannya. Bila worker dimatikan paksa (deploy menunggu
    ±10 detik, padahal konversi bisa berjam-jam), tugas yang sudah diambil itu baru dikembalikan Redis setelah batas waktunya
    (1 jam), atau hilang bila Redis ikut dimulai ulang; dokumennya tertahan "Menunggu". Tugas kembar aman: tugas yang
    datang setelah dokumennya selesai dilewati (``ingest_document_task``).
    """
    ids = [str(doc_id) for (doc_id,) in db.query(ReferenceDocument.id).filter(ReferenceDocument.status == ReferenceDocumentStatus.PENDING)]
    for doc_id in ids:
        celery_app.send_task(TASK_NAME, args=[doc_id])
    return len(ids)


@worker_ready.connect
def fail_interrupted_documents(**_kwargs):
    """Saat worker menyala ulang (deploy, crash): dokumen yang tertinggal `processing` ditandai gagal, dan tugas dokumen
    yang masih `pending` dikirim ulang."""
    # shortcut: menganggap hanya satu worker ingestion (concurrency=1); dengan beberapa worker, simpan worker pemilik tiap dokumen.
    _in_session(fail_processing, RESTART_MESSAGE)
    try:
        count = _in_session(requeue_pending)
    except Exception:  # antrean tidak tersedia: worker tetap menyala; dokumen bisa diproses ulang dari halaman
        logger.exception("Tugas dokumen acuan yang menunggu gagal dikirim ulang")
    else:
        if count:
            logger.info("%d dokumen acuan yang menunggu dikirim ulang ke antrean", count)


@celery_app.task(bind=True, name=TASK_NAME, max_retries=3)
def ingest_document_task(self, doc_id: str) -> dict:
    db = SessionLocal()
    try:
        doc = db.get(ReferenceDocument, UUID(doc_id))
        if doc is None:
            raise ValueError(f"Document not found: {doc_id}")
        # Setiap pengiriman tugas menjadikan dokumen `pending` dulu; pengulangan berjalan saat dokumen `processing`.
        # Selain itu tugas kembar (dikirim ulang saat worker menyala, atau dikembalikan Redis) untuk dokumen yang
        # sudah selesai, gagal, atau dinonaktifkan: dilewati, jangan memproses ulang tanpa diminta.
        waiting = doc.status == ReferenceDocumentStatus.PENDING
        retrying = doc.status == ReferenceDocumentStatus.PROCESSING and self.request.retries > 0
        if not (waiting or retrying):
            logger.info("Tugas dokumen acuan %s dilewati: statusnya %s", doc_id, doc.status.value)
            return {"doc_id": doc_id, "status": doc.status.value, "skipped": True}
        doc.status = ReferenceDocumentStatus.PROCESSING
        doc.error_message = None
        db.commit()
        path = LocalFileStorageService()._absolute_path(doc.storage_key)
        started = time.monotonic()
        payload = convert_pdf(path, doc.doc_type)
        converted = time.monotonic()
        count = ingest_response(payload, document_id=str(doc.id), title=doc.title,
                                category=doc.doc_type, effective_year=doc.effective_year, number=doc.number)
        # Untuk menelusuri dokumen yang lama diproses: konversi (Doclingo) atau embedding (CPU worker).
        logger.info("Dokumen acuan %s: konversi %.0f detik (%d potongan), embedding dan simpan %.0f detik (%d titik)",
                    doc_id, converted - started, len(payload.get("chunks", [])), time.monotonic() - converted, count)
        doc = db.get(ReferenceDocument, UUID(doc_id))
        doc.status = ReferenceDocumentStatus.ACTIVE
        doc.chunks_count = count
        doc.processed_at = datetime.now(timezone.utc)
        doc.error_message = None
        db.commit()
        return {"doc_id": doc_id, "status": "active", "chunks_count": count}
    except Exception as exc:
        db.rollback()
        status, message, will_retry = failure_state(exc, self.request.retries, self.max_retries)
        doc = db.get(ReferenceDocument, UUID(doc_id))
        if doc is not None:
            doc.status = status
            doc.error_message = message
            if status == ReferenceDocumentStatus.FAILED:
                doc.processed_at = datetime.now(timezone.utc)
            db.commit()
        if getattr(exc, "retryable", True) is False:  # mis. satu halaman tetap gagal: mengulang seluruh dokumen sia-sia
            raise
        raise self.retry(exc=exc, countdown=RETRY_DELAY_SECONDS)
    finally:
        db.close()


@task_failure.connect
def _fail_lost_document(sender=None, exception=None, args=None, **_kwargs):
    """Proses anak yang dibunuh (mis. OOM) tidak sempat menjalankan `except` di task;
    Celery melaporkannya dari proses utama sebagai WorkerLostError."""
    if getattr(sender, "name", None) == TASK_NAME and isinstance(exception, WorkerLostError) and args:
        _in_session(fail_processing, LOST_MESSAGE.format(reason=exception), UUID(args[0]))
