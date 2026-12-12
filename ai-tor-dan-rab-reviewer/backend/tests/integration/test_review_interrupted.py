"""Review tidak boleh tertahan di `dalam_proses` saat proses worker mati (OOM, deploy)."""
import weakref
from datetime import timedelta
from types import SimpleNamespace

import pytest
from billiard.exceptions import WorkerLostError
from celery.signals import task_failure, worker_ready

from app.models.review_request import ReviewRequestStatus as R
from app.models.review_run import PipelineStage, PipelineStageEnum as Stage, PipelineStageStatus as St, ReviewRun
from app.services import review_orchestrator as orch
from app.services.review_trigger import ReviewScheduler
from app.tasks import review_task
from tests.integration.test_review_orchestrator import build_review_run

pytestmark = pytest.mark.integration


@pytest.fixture
def make_run(db_session):
    return lambda: build_review_run(db_session)


@pytest.fixture
def signals(db_session, monkeypatch):
    # Handler sinyal membuka dan menutup sesi sendiri; di tes diarahkan ke sesi yang di-rollback,
    # yang tidak boleh ditutup handler karena tes masih memakainya.
    monkeypatch.setattr(review_task, "SessionLocal", lambda: db_session)
    monkeypatch.setattr(db_session, "close", lambda: None)
    monkeypatch.setattr(review_task, "engine", SimpleNamespace(dispose=lambda: None))


def stage_rows(run):
    return {row.stage: row for row in run.stages}


def started(db, make_run, stage=Stage.FORMAT_CHECK):
    """Run yang sedang dikerjakan worker: tahap sebelum ``stage`` selesai, ``stage`` berjalan."""
    request, run = make_run()
    for row in run.stages:
        if row.stage == stage:
            row.status = St.BERJALAN
            break
        row.status = St.SELESAI
    db.commit()
    return request, run


def refreshed(db, *objects):
    db.expire_all()
    for obj in objects:
        db.refresh(obj)


def test_a_running_review_is_failed_and_points_at_the_stage_that_was_running(db_session, make_run):
    request, run = started(db_session, make_run)

    assert orch.fail_interrupted_runs(db_session, "worker hilang") == 1

    refreshed(db_session, request, run)
    rows = stage_rows(run)
    assert request.status == R.GAGAL
    assert run.finished_at is not None
    assert rows[Stage.EXTRACTION].status == St.SELESAI
    assert (rows[Stage.FORMAT_CHECK].status, rows[Stage.FORMAT_CHECK].message) == (St.GAGAL, "worker hilang")
    assert {rows[s].status for s in list(Stage)[2:]} == {St.DILEWATI}


def test_a_restarted_worker_leaves_queued_and_finished_reviews_alone(db_session, make_run):
    queued_request, queued = make_run()  # semua tahap menunggu: masih antre di Redis
    done_request, done = started(db_session, make_run)
    orch._abort_run(db_session, done)  # sudah selesai (gagal) sebelum worker mati

    assert orch.fail_interrupted_runs(db_session, "worker dimulai ulang") == 0

    refreshed(db_session, queued_request, queued, done_request)
    assert queued_request.status == R.DALAM_PROSES
    assert {row.status for row in queued.stages} == {St.MENUNGGU}
    assert done_request.status == R.GAGAL


def test_an_older_run_replaced_by_a_newer_one_is_not_touched(db_session, make_run):
    request, old = started(db_session, make_run)
    newer = ReviewRun(review_request=request, checklist_version_id=old.checklist_version_id,
                      started_at=old.started_at + timedelta(minutes=1),
                      stages=[PipelineStage(stage=stage) for stage in Stage])
    db_session.add(newer)
    db_session.commit()

    assert orch.fail_interrupted_runs(db_session, "worker dimulai ulang") == 0

    refreshed(db_session, request, old)
    assert request.status == R.DALAM_PROSES
    assert stage_rows(old)[Stage.FORMAT_CHECK].status == St.BERJALAN


def test_a_lost_task_fails_its_run_even_before_any_stage_started(db_session, make_run):
    request, run = make_run()

    assert orch.fail_interrupted_runs(db_session, "worker hilang", run.id) == 1

    refreshed(db_session, request, run)
    rows = stage_rows(run)
    assert request.status == R.GAGAL
    assert (rows[Stage.EXTRACTION].status, rows[Stage.EXTRACTION].message) == (St.DILEWATI, "worker hilang")


def test_a_killed_worker_process_fails_only_its_own_review(db_session, make_run, signals):
    lost_request, lost = started(db_session, make_run)
    other_request, other = started(db_session, make_run)

    task_failure.send(sender=review_task.review_task, task_id="t1", args=[str(lost.id)], kwargs={},
                      exception=WorkerLostError("Worker exited prematurely: signal 9 (SIGKILL) Job: 0."),
                      traceback=None, einfo=None)

    refreshed(db_session, lost_request, lost, other_request)
    assert lost_request.status == R.GAGAL
    assert "memori server habis" in stage_rows(lost)[Stage.FORMAT_CHECK].message
    assert other_request.status == R.DALAM_PROSES


def test_an_ordinary_task_error_is_left_to_the_orchestrator(db_session, make_run, signals):
    request, run = started(db_session, make_run)

    task_failure.send(sender=review_task.review_task, task_id="t2", args=[str(run.id)], kwargs={},
                      exception=ValueError("bukan kematian worker"), traceback=None, einfo=None)

    refreshed(db_session, request)
    assert request.status == R.DALAM_PROSES


def test_a_restarted_worker_fails_the_review_it_was_running(db_session, make_run, signals):
    request, run = started(db_session, make_run, Stage.EXTRACTION)

    review_task.fail_interrupted_reviews()

    refreshed(db_session, request, run)
    assert request.status == R.GAGAL
    assert "dimulai ulang" in stage_rows(run)[Stage.EXTRACTION].message


def test_rocan_can_retry_after_the_review_was_failed(db_session, make_run):
    request, run = started(db_session, make_run)
    orch.fail_interrupted_runs(db_session, "worker hilang")

    retry = ReviewScheduler().create_run(db_session, request, started_by=request.satker_id)
    db_session.commit()

    refreshed(db_session, request)
    assert retry is not None and retry.id != run.id
    assert request.status == R.DALAM_PROSES


def _receivers(signal):
    return [ref() if isinstance(ref, weakref.ReferenceType) else ref for _key, ref in signal.receivers]


def test_both_guards_are_connected_to_celery_signals():
    # Tes lain memanggil handler langsung; tanpa ini, dekorator yang hilang tidak ketahuan
    # dan Celery tidak pernah memanggil penjaganya.
    assert review_task.fail_interrupted_reviews in _receivers(worker_ready)
    assert review_task._fail_lost_review in _receivers(task_failure)
