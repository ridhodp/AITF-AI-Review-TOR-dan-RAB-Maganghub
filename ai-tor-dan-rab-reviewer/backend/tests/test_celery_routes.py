"""Setiap task harus masuk ke antrean yang didengarkan worker (``-Q`` di docker-compose.yml)."""
import re
from pathlib import Path

import pytest

from app.services.review_trigger import REVIEW_TASK_NAME
from app.tasks.celery_app import celery_app

# Salinan argumen -Q worker; test terakhir memastikan keduanya tetap sama.
WORKER_QUEUES = {"ingestion", "review"}
COMPOSE_FILE = Path(__file__).resolve().parents[2] / "docker-compose.yml"


@pytest.mark.parametrize("task_name, queue", [
    ("reference_document.ingest", "ingestion"),
    ("reference_table.extract", "ingestion"),
    (REVIEW_TASK_NAME, "review"),
])
def test_task_is_routed_to_a_queue_the_worker_consumes(task_name, queue):
    route = celery_app.amqp.router.route({}, task_name)
    assert route["queue"].name == queue
    assert queue in WORKER_QUEUES


def test_worker_queues_match_docker_compose():
    if not COMPOSE_FILE.exists():
        pytest.skip("docker-compose.yml tidak terlihat dari lingkungan test ini")
    match = re.search(r"- -Q\s*\n\s*- ([\w,]+)", COMPOSE_FILE.read_text())
    assert match, "argumen -Q worker tidak ditemukan di docker-compose.yml"
    assert set(match.group(1).split(",")) == WORKER_QUEUES
