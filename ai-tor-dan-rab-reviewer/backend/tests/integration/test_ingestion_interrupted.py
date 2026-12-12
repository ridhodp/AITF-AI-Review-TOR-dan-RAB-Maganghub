"""Dokumen acuan tidak boleh tertahan di `processing` saat proses worker mati (OOM, deploy)."""
from types import SimpleNamespace
from uuid import uuid4

import pytest
from billiard.exceptions import WorkerLostError
from celery.signals import task_failure

from app.models.reference_document import ReferenceDocument, ReferenceDocumentStatus, ReferenceDocumentValidity
from app.models.user import User, UserRole
from app.tasks import ingestion_task
from app.tasks.ingestion_task import fail_processing, ingest_document_task

pytestmark = pytest.mark.integration

S = ReferenceDocumentStatus


@pytest.fixture
def docs(db_session, monkeypatch):
    # Handler sinyal membuka dan menutup sesi sendiri; di tes diarahkan ke sesi yang di-rollback,
    # yang tidak boleh ditutup handler karena tes masih memakainya.
    monkeypatch.setattr(ingestion_task, "SessionLocal", lambda: db_session)
    monkeypatch.setattr(db_session, "close", lambda: None)
    monkeypatch.setattr(ingestion_task, "engine", SimpleNamespace(dispose=lambda: None))
    rocan = User(username=f"R{uuid4().hex[:17]}", hashed_password="x", role=UserRole.ROCAN)
    db_session.add(rocan)
    db_session.flush()

    def make(status):
        doc = ReferenceDocument(
            title=f"Dok {status.value}", doc_type="perpres", validity=ReferenceDocumentValidity.BERLAKU,
            filename="a.pdf", sha256=uuid4().hex + uuid4().hex, storage_key=f"ref/{uuid4()}.pdf",
            status=status, uploaded_by=rocan.id,
        )
        db_session.add(doc)
        db_session.flush()
        return doc

    return SimpleNamespace(db=db_session, make=make)


def state(docs, doc):
    docs.db.refresh(doc)
    return doc.status, doc.error_message


def test_marks_only_the_named_processing_document_failed(docs):
    lost, other, done = docs.make(S.PROCESSING), docs.make(S.PROCESSING), docs.make(S.ACTIVE)

    assert fail_processing(docs.db, "habis memori", lost.id) == 1

    assert state(docs, lost) == (S.FAILED, "habis memori")
    assert lost.processed_at is not None
    assert state(docs, other) == (S.PROCESSING, None)
    assert state(docs, done) == (S.ACTIVE, None)


def test_without_an_id_marks_every_processing_document_failed(docs):
    a, b, waiting = docs.make(S.PROCESSING), docs.make(S.PROCESSING), docs.make(S.PENDING)

    assert fail_processing(docs.db, "worker dimulai ulang") == 2

    assert state(docs, a)[0] == state(docs, b)[0] == S.FAILED
    assert state(docs, waiting) == (S.PENDING, None)


def test_a_killed_worker_process_marks_its_document_failed_with_the_reason(docs):
    lost = docs.make(S.PROCESSING)

    task_failure.send(sender=ingest_document_task, task_id="t1", args=[str(lost.id)], kwargs={},
                      exception=WorkerLostError("Worker exited prematurely: signal 9 (SIGKILL) Job: 0."),
                      traceback=None, einfo=None)

    status, message = state(docs, lost)
    assert status == S.FAILED
    assert "memori" in message and "signal 9 (SIGKILL)" in message


def test_an_ordinary_task_error_is_left_to_the_task_itself(docs):
    doc = docs.make(S.PROCESSING)

    task_failure.send(sender=ingest_document_task, task_id="t2", args=[str(doc.id)], kwargs={},
                      exception=ValueError("Docling produced no chunks"), traceback=None, einfo=None)

    assert state(docs, doc) == (S.PROCESSING, None)


def test_a_restarted_worker_fails_documents_left_processing(docs):
    left = docs.make(S.PROCESSING)

    ingestion_task.fail_interrupted_documents()

    status, message = state(docs, left)
    assert status == S.FAILED
    assert "dimulai ulang" in message


# --- mengulang setelah gagal ----------------------------------------------------------

def _run(docs, monkeypatch, error):
    from celery.exceptions import Retry

    from app.services.ingestion_data_acuan import doclingo

    def convert(path, doc_type):
        raise error

    monkeypatch.setattr(ingestion_task, "convert_pdf", convert)
    monkeypatch.setattr(ingestion_task.LocalFileStorageService, "_absolute_path", lambda self, key: "/tmp/x.pdf")
    doc = docs.make(S.PENDING)
    retried = []
    monkeypatch.setattr(ingest_document_task, "retry", lambda exc, countdown: retried.append(exc) or Retry())
    with pytest.raises((Retry, doclingo.DoclingoError)):
        ingest_document_task.run(str(doc.id))
    return doc, retried


def test_a_page_that_always_fails_is_not_retried(docs, monkeypatch):
    from app.services.ingestion_data_acuan.doclingo import PageFailed

    doc, retried = _run(docs, monkeypatch, PageFailed("Doclingo gagal mengonversi halaman 7 dari renstra.pdf: error"))

    assert retried == []
    status, message = state(docs, doc)
    assert status == S.FAILED and "halaman 7" in message


def test_a_temporary_failure_is_still_retried(docs, monkeypatch):
    from app.services.ingestion_data_acuan.doclingo import DoclingoError

    doc, retried = _run(docs, monkeypatch, DoclingoError("Doclingo 503 untuk renstra.pdf: sibuk"))

    assert len(retried) == 1
    status, message = state(docs, doc)
    assert status == S.PROCESSING  # masih diulang: jangan tampil gagal
    assert "mencoba lagi" in message and "sibuk" in message


# --- tugas yang hilang saat worker dimatikan paksa ----------------------------------------

def test_a_restarted_worker_sends_the_tasks_of_waiting_documents_again(docs, monkeypatch):
    sent = []
    monkeypatch.setattr(ingestion_task.celery_app, "send_task", lambda name, args: sent.append((name, args)))
    waiting, left, done = docs.make(S.PENDING), docs.make(S.PROCESSING), docs.make(S.ACTIVE)

    ingestion_task.fail_interrupted_documents()

    assert sent == [("reference_document.ingest", [str(waiting.id)])]
    assert state(docs, left)[0] == S.FAILED and state(docs, done)[0] == S.ACTIVE


def test_a_worker_still_starts_when_the_queue_is_down(docs, monkeypatch):
    def down(name, args):
        raise ConnectionError("redis mati")

    monkeypatch.setattr(ingestion_task.celery_app, "send_task", down)
    waiting = docs.make(S.PENDING)

    ingestion_task.fail_interrupted_documents()  # tidak melempar galat

    assert state(docs, waiting) == (S.PENDING, None)


@pytest.mark.parametrize("status", [S.ACTIVE, S.FAILED, S.INACTIVE, S.PROCESSING])
def test_a_duplicate_task_for_a_document_that_is_not_waiting_is_skipped(docs, monkeypatch, status):
    converted = []
    monkeypatch.setattr(ingestion_task, "convert_pdf", lambda path, doc_type: converted.append(path))
    doc = docs.make(status)

    result = ingest_document_task.run(str(doc.id))

    assert result == {"doc_id": str(doc.id), "status": status.value, "skipped": True}
    assert converted == [] and state(docs, doc) == (status, None)


def _converting(docs, monkeypatch, status, retries):
    monkeypatch.setattr(ingestion_task, "convert_pdf", lambda path, doc_type: {"chunks": [{"text": "isi"}]})
    monkeypatch.setattr(ingestion_task, "ingest_response", lambda payload, **kwargs: 1)
    monkeypatch.setattr(ingestion_task.LocalFileStorageService, "_absolute_path", lambda self, key: "/tmp/x.pdf")
    doc = docs.make(status)
    ingest_document_task.push_request(retries=retries)
    try:
        return doc, ingest_document_task.run(str(doc.id))
    finally:
        ingest_document_task.pop_request()


def test_a_waiting_document_is_processed(docs, monkeypatch):
    doc, result = _converting(docs, monkeypatch, S.PENDING, 0)
    assert result["status"] == "active" and state(docs, doc)[0] == S.ACTIVE


def test_a_retry_of_a_document_still_processing_goes_on(docs, monkeypatch):
    doc, result = _converting(docs, monkeypatch, S.PROCESSING, 1)
    assert result["status"] == "active" and state(docs, doc)[0] == S.ACTIVE
