"""Verifikasi tanpa AI untuk pengajuan yang review AI-nya gagal, ke PostgreSQL sungguhan."""
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.rbac import get_current_user
from app.main import app
from app.models.checklist_version import ChecklistVersion
from app.models.review_request import ReviewRequestStatus
from app.models.review_run import PipelineStageEnum as Stage, PipelineStageStatus as St
from app.models.user import User, UserRole
from app.schemas.result import ERROR_STATUS
from app.services import review_orchestrator as orch
from app.services.review_trigger import ENQUEUE_FAILED_MESSAGE, ReviewScheduler, mark_enqueue_failed
from tests.integration.test_review_orchestrator import build_review_run, item, ok_stages
from tests.paths import API

pytestmark = pytest.mark.integration

SUBSTANCE = item("II.A.1", "substance", "llm_rag", "app")
ALIGNMENT = item("IV.A.1", "tor_rab_alignment", "llm", "app")
DISABLED = {**item("II.X.1", "substance", "llm", "app"), "enabled": False}


def not_implemented(db, ctx):
    raise NotImplementedError("ekstraksi Tim 1 belum ada")


@pytest.fixture
def client(db_session):
    state = {"user": User(id=uuid4(), username=f"R{uuid4().hex[:17]}", hashed_password="x", role=UserRole.ROCAN)}
    db_session.add(state["user"])
    db_session.flush()
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_user] = lambda: state["user"]
    try:
        yield TestClient(app), state
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)


def failed_review(db):
    """Pengajuan ``gagal`` karena tahap ekstraksi belum tersedia, lewat orkestrator asli."""
    request, run = build_review_run(db, [SUBSTANCE, ALIGNMENT, DISABLED])
    orch.run_review(db, run.id, ok_stages(**{Stage.EXTRACTION: not_implemented}))
    db.refresh(request)
    assert request.status == ReviewRequestStatus.GAGAL
    return request, run


def start(http, request):
    return http.post(f"{API}/review-requests/{request.id}/verification-without-ai")


def test_failed_review_becomes_ready_with_every_item_left_for_rocan(client, db_session):
    http, state = client
    request, run = failed_review(db_session)

    response = start(http, request)

    assert response.status_code == 201, response.text
    body = response.json()
    db_session.refresh(request)
    assert request.status == ReviewRequestStatus.SIAP_DIVERIFIKASI
    assert request.verified_without_ai is True
    # Label "Tanpa AI" di daftar dan detail pengajuan.
    assert http.get(f"{API}/review-requests/{request.id}").json()["verified_without_ai"] is True
    assert body["run_id"] == str(run.id)
    reason = "Review AI gagal pada tahap ekstraksi dokumen (Tahap ini belum tersedia); item dinilai ROCAN tanpa AI."
    items = body["hasil_ai"]["items"]
    assert [i["display_code"] for i in items] == ["II.A.1", "IV.A.1"]  # item nonaktif tidak ikut
    assert {(i["status"], i["error_reason"]) for i in items} == {(ERROR_STATUS, reason)}
    assert body["hasil_ai"]["screening_2"]["status"] == ERROR_STATUS
    assert body["hasil_ai"]["screening_2"]["claimed_category"] == "K2"
    assert body["hasil_final"]["items"] == items
    assert body["hasil_final"]["revision"] == 0
    [entry] = http.get(f"{API}/review-requests/{request.id}/result/history").json()
    assert (entry["field"], entry["new"], entry["change_reason"], entry["changed_by"]) == (
        "without_ai", True, reason, str(state["user"].id))


def test_uses_the_checklist_of_the_failed_run_not_the_one_active_now(client, db_session):
    http, _ = client
    request, run = failed_review(db_session)
    db_session.execute(ChecklistVersion.__table__.update().values(is_active=False))
    db_session.add(ChecklistVersion(nama_versi="Baru", screening_1_items=[item("Z.1", "substance", "llm", "app")],
                                    screening_2_items=[], created_by=run.checklist_version.created_by, is_active=True))
    db_session.commit()

    items = start(http, request).json()["hasil_ai"]["items"]

    assert [i["display_code"] for i in items] == ["II.A.1", "IV.A.1"]


def test_uses_the_latest_failed_run_after_a_retry(client, db_session):
    http, _ = client
    request, run = failed_review(db_session)
    db_session.execute(ChecklistVersion.__table__.update().values(is_active=False))
    db_session.add(ChecklistVersion(nama_versi="Baru", screening_1_items=[item("Z.1", "substance", "llm", "app")],
                                    screening_2_items=[], created_by=run.checklist_version.created_by, is_active=True))
    db_session.commit()
    retried = ReviewScheduler().create_run(db_session, request)  # "Coba ulang reviu" dengan checklist baru
    db_session.commit()
    orch.run_review(db_session, retried.id, ok_stages(**{Stage.EXTRACTION: not_implemented}))

    body = start(http, request).json()

    assert body["run_id"] == str(retried.id)
    assert [i["display_code"] for i in body["hasil_ai"]["items"]] == ["Z.1"]


def test_names_the_stage_that_failed_not_an_earlier_skipped_one(client, db_session):
    http, _ = client
    request, run = build_review_run(db_session, [SUBSTANCE])
    stages = {row.stage: row for row in run.stages}
    stages[Stage.EXTRACTION].status = St.SELESAI
    stages[Stage.FORMAT_CHECK].status, stages[Stage.FORMAT_CHECK].message = St.DILEWATI, orch.NO_ITEMS_MESSAGE
    stages[Stage.SUBSTANCE_ASSESSMENT].status = St.BERJALAN
    db_session.commit()
    orch.fail_interrupted_runs(db_session, orch.WORKER_LOST_MESSAGE, run_id=run.id)  # worker mati di tengah tahap

    reason = start(http, request).json()["hasil_ai"]["items"][0]["error_reason"]

    assert reason.startswith("Review AI gagal pada tahap penilaian substansi (Review terhenti karena proses worker")


def test_a_review_that_could_not_be_queued_explains_that(client, db_session):
    http, _ = client
    request, run = build_review_run(db_session, [SUBSTANCE])
    mark_enqueue_failed(db_session, run)

    items = start(http, request).json()["hasil_ai"]["items"]

    expected = f"Review AI gagal pada tahap ekstraksi dokumen ({ENQUEUE_FAILED_MESSAGE}); item dinilai ROCAN tanpa AI."
    assert items[0]["error_reason"] == expected


@pytest.mark.parametrize("status", [ReviewRequestStatus.DALAM_PROSES, ReviewRequestStatus.MENUNGGU_REVIEW])
def test_only_a_failed_request_can_be_verified_without_ai(client, db_session, status):
    http, _ = client
    request, _ = build_review_run(db_session, [SUBSTANCE])
    request.status = status
    db_session.commit()

    response = start(http, request)

    assert response.status_code == 409
    assert "gagal" in response.json()["detail"]
    db_session.refresh(request)
    assert request.status == status and request.hasil_review is None
    assert request.verified_without_ai is False


def test_cannot_be_started_twice(client, db_session):
    http, _ = client
    request, _ = failed_review(db_session)
    start(http, request)

    assert start(http, request).status_code == 409


def test_the_items_must_be_assessed_before_finalising(client, db_session):
    http, _ = client
    request, _ = failed_review(db_session)
    start(http, request)
    url = f"{API}/review-requests/{request.id}"

    refused = http.post(f"{url}/finalize", json={"decision": "selesai_revisi", "final_category": "K2"})
    assessed = http.patch(f"{url}/result/final", json={"expected_revision": 0, "items": [
        {"item_id": SUBSTANCE["item_id"], "status": "Sesuai"},
        {"item_id": ALIGNMENT["item_id"], "status": "Tidak Sesuai atau perlu revisi"},
    ]})
    finalised = http.post(f"{url}/finalize", json={"decision": "selesai_revisi", "final_category": "K2"})

    assert refused.status_code == 422
    assert assessed.status_code == 200, assessed.text  # catatan tidak wajib: AI tidak punya penilaian
    assert finalised.status_code == 200, finalised.text


@pytest.mark.parametrize("role", [UserRole.SATKER, UserRole.SUPER_ADMIN])
def test_only_rocan_can_start_it(client, db_session, role):
    http, state = client
    request, _ = failed_review(db_session)
    state["user"] = User(id=uuid4(), username=f"U{uuid4().hex[:17]}", hashed_password="x", role=role)

    assert start(http, request).status_code == 403
    db_session.refresh(request)
    assert request.status == ReviewRequestStatus.GAGAL
