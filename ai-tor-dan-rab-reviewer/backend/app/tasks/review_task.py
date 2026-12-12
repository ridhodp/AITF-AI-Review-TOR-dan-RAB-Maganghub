"""Celery task yang menjalankan satu review run (PRD §7.4, kontrak §3.5)."""
from uuid import UUID

from billiard.exceptions import WorkerLostError
from celery.signals import task_failure, worker_ready

from app.core.database import SessionLocal, engine
from app.services.review_orchestrator import (
    WORKER_LOST_MESSAGE,
    WORKER_RESTART_MESSAGE,
    fail_interrupted_runs,
    run_review,
)
from app.services.review_trigger import REVIEW_TASK_NAME
from app.tasks.celery_app import celery_app


# Tanpa retry otomatis: kegagalan sudah dicatat per tahap dan pengajuan menjadi
# gagal, lalu ROCAN yang memutuskan menjalankan ulang lewat retry-review.
@celery_app.task(name=REVIEW_TASK_NAME)
def review_task(run_id: str) -> None:
    db = SessionLocal()
    try:
        run_review(db, UUID(run_id))
    finally:
        db.close()


def _in_session(fn, *args):
    # Handler sinyal berjalan di proses utama Celery, yang mem-fork proses worker baru;
    # koneksi dilepas agar tidak terwariskan ke proses anak.
    db = SessionLocal()
    try:
        return fn(db, *args)
    finally:
        db.close()
        engine.dispose()


@worker_ready.connect
def fail_interrupted_reviews(**_kwargs):
    """Review yang sedang berjalan saat worker mati (deploy, crash) ditandai gagal ketika worker menyala lagi."""
    # shortcut: menganggap hanya satu worker review (--concurrency=1, seperti ingestion_task);
    # dengan beberapa worker, simpan worker pemilik tiap run agar run milik worker lain yang
    # masih hidup tidak ikut digagalkan.
    _in_session(fail_interrupted_runs, WORKER_RESTART_MESSAGE)


@task_failure.connect
def _fail_lost_review(sender=None, exception=None, args=None, **_kwargs):
    """Proses anak yang dibunuh (mis. OOM) tidak sempat menjalankan penanganan di orkestrator;
    Celery melaporkannya dari proses utama sebagai WorkerLostError."""
    if getattr(sender, "name", None) == REVIEW_TASK_NAME and isinstance(exception, WorkerLostError) and args:
        _in_session(fail_interrupted_runs, WORKER_LOST_MESSAGE, UUID(args[0]))
