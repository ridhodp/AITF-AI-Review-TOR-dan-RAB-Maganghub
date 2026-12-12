"""Celery application factory for background tasks."""
from celery import Celery

from app.core.config import settings

celery_app = Celery(
    "tor_rab_review",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=["app.tasks.ingestion_task", "app.tasks.reference_table_task", "app.tasks.review_task"],
)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    task_default_retry_delay=settings.CELERY_TASK_RETRY_DELAY_SECONDS,
    task_max_retries=settings.CELERY_TASK_MAX_RETRIES,
    # Worker hanya mendengarkan antrean ini (-Q ingestion,review di docker-compose.yml).
    # Tanpa routing, send_task mengirim ke antrean bawaan "celery" yang tidak pernah diambil.
    task_routes={
        "reference_document.ingest": {"queue": "ingestion"},
        "reference_table.extract": {"queue": "ingestion"},
        "review_request.run": {"queue": "review"},
    },
    timezone="Asia/Jakarta",
    enable_utc=True,
)
