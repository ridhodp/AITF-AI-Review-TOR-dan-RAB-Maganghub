"""Memulai review otomatis: membuat run baru lalu menitipkannya ke worker (task 17.2).

Dipakai saat Satker submit/resubmit dan saat ROCAN ``retry-review`` (PRD K-25,
kontrak §3.5). Pembuatan run dan pengiriman ke antrean sengaja dipisah:

1. ``create_run`` dijalankan di dalam transaksi pemanggil, sehingga pengajuan,
   run, dan perubahan status tersimpan bersama atau tidak sama sekali.
2. ``enqueue`` dipanggil **setelah commit**. Bila dikirim sebelum commit, worker
   bisa mengambil tugas sebelum run-nya terlihat di database.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.review_request import ReviewRequest, ReviewRequestStatus
from app.models.review_run import PipelineStage, PipelineStageEnum, PipelineStageStatus, ReviewRun
from app.services.category_service import snapshot as category_snapshot
from app.services.checklist_service import get_active_checklist
from app.services.review_request_service import transition_status
from app.tasks.celery_app import celery_app

logger = logging.getLogger(__name__)

REVIEW_TASK_NAME = "review_request.run"
ENQUEUE_FAILED_MESSAGE = "Review gagal dijadwalkan; ROCAN dapat menjalankan ulang"


class ReviewScheduler:
    """Pemicu review. Dibuat sebagai kelas agar bisa diganti tiruan di test API."""

    def create_run(self, db: Session, request: ReviewRequest, started_by=None) -> ReviewRun | None:
        """Buat run baru beserta 8 tahapnya dan pindahkan pengajuan ke ``dalam_proses``.

        Mengembalikan ``None`` tanpa mengubah apa pun bila belum ada checklist aktif:
        pengajuan tetap ``menunggu_review`` (kontrak §3.5). Tidak melakukan commit.
        """
        checklist = get_active_checklist(db)
        if checklist is None:
            logger.warning("Review %s tidak dijalankan: belum ada checklist aktif", request.id)
            return None
        transition_status(request, ReviewRequestStatus.DALAM_PROSES)
        run = ReviewRun(
            review_request=request,
            checklist_version_id=checklist.id,
            # Kategori saat review dimulai: pengalihan rekomendasi memakai salinan ini, jadi
            # mengubah kategori nanti tidak mengubah penilaian review yang sudah berjalan.
            provenance={"categories": category_snapshot(db)},
            started_by=started_by,
            started_at=datetime.now(timezone.utc),
            stages=[PipelineStage(stage=stage) for stage in PipelineStageEnum],
        )
        db.add(run)
        return run

    def enqueue(self, db: Session, run: ReviewRun) -> bool:
        """Kirim run ke worker. Bila antrean tidak bisa dihubungi, run ditandai gagal.

        Tanpa penanda gagal, pengajuan akan tertahan di ``dalam_proses`` selamanya,
        dan ``retry-review`` tidak bisa dipakai karena hanya berlaku dari ``gagal``.
        """
        try:
            celery_app.send_task(REVIEW_TASK_NAME, args=[str(run.id)])
            return True
        except Exception as exc:
            logger.error("Review run %s gagal dijadwalkan: %s", run.id, type(exc).__name__)
            mark_enqueue_failed(db, run)
            return False


def mark_enqueue_failed(db: Session, run: ReviewRun) -> None:
    now = datetime.now(timezone.utc)
    for stage in run.stages:
        stage.status = PipelineStageStatus.DILEWATI
        stage.finished_at = now
    first = min(run.stages, key=lambda s: list(PipelineStageEnum).index(s.stage))
    first.message = ENQUEUE_FAILED_MESSAGE
    run.finished_at = now
    transition_status(run.review_request, ReviewRequestStatus.GAGAL)
    db.commit()


def get_review_scheduler() -> ReviewScheduler:
    """FastAPI dependency."""
    return ReviewScheduler()
