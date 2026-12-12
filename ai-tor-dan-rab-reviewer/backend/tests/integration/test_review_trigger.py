"""Pemicu review otomatis, retry-review, dan progres ke PostgreSQL sungguhan (task 17.2, 17.5)."""
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.rbac import get_current_user
from app.main import app
from app.models.category import Category
from app.models.checklist_version import ChecklistVersion
from app.models.master_ro import MasterRORow
from app.models.review_request import ReviewRequest, ReviewRequestStatus
from app.models.review_run import PipelineStageEnum, PipelineStageStatus, ReviewRun
from app.models.user import User, UserRole
from app.services import review_trigger
from app.services.file_storage import get_file_storage_service
from tests.paths import API

pytestmark = pytest.mark.integration

UNITS = {"unit_eselon1_code": "E1", "unit_eselon1_name": "Eselon I",
         "unit_eselon2_code": "E2", "unit_eselon2_name": "Eselon II"}
PDF = {"tor_file": ("tor.pdf", b"%PDF-tor", "application/pdf"),
       "rab_file": ("rab.pdf", b"%PDF-rab", "application/pdf")}
STAGE_NAMES = [stage.value for stage in PipelineStageEnum]


class FakeStorage:
    def save_file(self, file, subdirectory):
        return f"{subdirectory}/{uuid4().hex}.pdf"

    def delete_file(self, path):
        pass


class Broker:
    """Pengganti ``celery_app.send_task``: mencatat tugas, atau gagal bila ``down``."""

    def __init__(self):
        self.sent, self.down = [], False

    def send_task(self, name, args):
        if self.down:
            raise ConnectionError("broker mati")
        self.sent.append((name, args))


@pytest.fixture
def env(db_session, monkeypatch):
    broker = Broker()
    monkeypatch.setattr(review_trigger.celery_app, "send_task", broker.send_task)
    state = {}
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_user] = lambda: state["user"]
    app.dependency_overrides[get_file_storage_service] = FakeStorage

    db = db_session
    rocan = User(username=f"R{uuid4().hex[:17]}", hashed_password="x", role=UserRole.ROCAN)
    satker = User(username=f"S{uuid4().hex[:17]}", hashed_password="x", role=UserRole.SATKER, **UNITS)
    other = User(username=f"O{uuid4().hex[:17]}", hashed_password="x", role=UserRole.SATKER, **UNITS)
    admin = User(username=f"A{uuid4().hex[:17]}", hashed_password="x", role=UserRole.SUPER_ADMIN)
    db.add_all([rocan, satker, other, admin])
    db.flush()
    row = MasterRORow(fiscal_year=2027, is_active=True, program_code="P", program_name="Program",
                      activity_code="A", activity_name="Kegiatan", kro_code="K", kro_name="KRO",
                      ro_code=uuid4().hex[:8], ro_name="RO", **UNITS)
    db.add(row)
    db.commit()
    users = {"rocan": rocan, "satker": satker, "other": other, "admin": admin}
    try:
        yield TestClient(app), state, db, users, row, broker
    finally:
        app.dependency_overrides.clear()


def activate_checklist(db, rocan):
    db.execute(ChecklistVersion.__table__.update().values(is_active=False))
    version = ChecklistVersion(nama_versi=f"Uji {uuid4().hex[:6]}", screening_1_items=[], screening_2_items=[],
                               created_by=rocan.id, is_active=True)
    db.add(version)
    db.commit()
    return version


def submit(http, state, users, row):
    state["user"] = users["satker"]
    form = {"master_ro_row_id": str(row.id), "fiscal_year": "2027", "title": "TOR", "description": "d",
            "proposal_category": "K2"}
    return http.post(f"{API}/review-requests", data=form, files=PDF)


def runs_of(db, request_id):
    return db.query(ReviewRun).filter(ReviewRun.review_request_id == request_id).all()


def test_submit_starts_review_with_eight_waiting_stages_and_enqueues_after_commit(env):
    http, state, db, users, row, broker = env
    checklist = activate_checklist(db, users["rocan"])

    response = submit(http, state, users, row)

    assert response.status_code == 201
    assert response.json()["status"] == "dalam_proses"
    [run] = runs_of(db, response.json()["id"])
    assert run.checklist_version_id == checklist.id
    assert run.started_by is None  # otomatis, bukan dipicu orang
    assert sorted(s.stage.value for s in run.stages) == sorted(STAGE_NAMES)
    assert all(s.status == PipelineStageStatus.MENUNGGU for s in run.stages)
    assert broker.sent == [(review_trigger.REVIEW_TASK_NAME, [str(run.id)])]


def test_submit_without_active_checklist_stays_waiting_and_creates_no_run(env):
    http, state, db, users, row, broker = env
    db.execute(ChecklistVersion.__table__.update().values(is_active=False))
    db.commit()

    response = submit(http, state, users, row)

    assert response.status_code == 201
    assert response.json()["status"] == "menunggu_review"
    assert runs_of(db, response.json()["id"]) == []
    assert broker.sent == []


def test_submit_when_queue_is_down_keeps_request_and_marks_it_failed(env):
    http, state, db, users, row, broker = env
    activate_checklist(db, users["rocan"])
    broker.down = True

    response = submit(http, state, users, row)

    assert response.status_code == 201
    assert response.json()["status"] == "gagal"
    [run] = runs_of(db, response.json()["id"])
    assert run.finished_at is not None
    assert all(s.status == PipelineStageStatus.DILEWATI for s in run.stages)
    assert review_trigger.ENQUEUE_FAILED_MESSAGE in [s.message for s in run.stages]


def test_resubmit_also_starts_review(env):
    http, state, db, users, row, broker = env
    activate_checklist(db, users["rocan"])
    first = submit(http, state, users, row).json()
    db.get(ReviewRequest, first["id"]).status = ReviewRequestStatus.SELESAI_REVISI
    db.commit()

    response = http.post(f"{API}/review-requests/{first['id']}/resubmit", files=PDF)

    assert response.status_code == 201
    assert response.json()["status"] == "dalam_proses"
    assert len(runs_of(db, response.json()["id"])) == 1
    assert len(broker.sent) == 2


def failed_request(env):
    http, state, db, users, row, broker = env
    activate_checklist(db, users["rocan"])
    broker.down = True
    request_id = submit(http, state, users, row).json()["id"]
    broker.down = False
    state["user"] = users["rocan"]
    return request_id


def test_rocan_retry_creates_a_new_run_and_keeps_the_old_one(env):
    http, state, db, users, _, broker = env
    request_id = failed_request(env)

    response = http.post(f"{API}/review-requests/{request_id}/retry-review")

    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "dalam_proses"
    runs = runs_of(db, request_id)
    assert len(runs) == 2
    new = next(r for r in runs if str(r.id) == body["run_id"])
    assert new.started_by == users["rocan"].id
    assert broker.sent == [(review_trigger.REVIEW_TASK_NAME, [body["run_id"]])]


def test_retry_is_rejected_unless_status_is_failed(env):
    http, state, db, users, row, _ = env
    activate_checklist(db, users["rocan"])
    request_id = submit(http, state, users, row).json()["id"]  # dalam_proses
    state["user"] = users["rocan"]

    response = http.post(f"{API}/review-requests/{request_id}/retry-review")

    assert response.status_code == 409
    assert "dalam_proses" in response.json()["detail"]
    assert len(runs_of(db, request_id)) == 1


def test_retry_without_active_checklist_is_409_and_request_stays_failed(env):
    http, _, db, _, _, _ = env
    request_id = failed_request(env)
    db.execute(ChecklistVersion.__table__.update().values(is_active=False))
    db.commit()

    response = http.post(f"{API}/review-requests/{request_id}/retry-review")

    assert response.status_code == 409
    assert db.get(ReviewRequest, request_id).status == ReviewRequestStatus.GAGAL


def test_retry_when_queue_is_down_is_503_and_request_returns_to_failed(env):
    http, _, db, _, _, broker = env
    request_id = failed_request(env)
    broker.down = True

    response = http.post(f"{API}/review-requests/{request_id}/retry-review")

    assert response.status_code == 503
    db.expire_all()
    assert db.get(ReviewRequest, request_id).status == ReviewRequestStatus.GAGAL


@pytest.mark.parametrize("role, code", [("satker", 403), ("admin", 403)])
def test_only_rocan_can_retry(env, role, code):
    http, state, _, users, _, _ = env
    request_id = failed_request(env)
    state["user"] = users[role]

    assert http.post(f"{API}/review-requests/{request_id}/retry-review").status_code == code


def test_retry_unknown_request_is_404(env):
    http, state, _, users, _, _ = env
    state["user"] = users["rocan"]

    assert http.post(f"{API}/review-requests/{uuid4()}/retry-review").status_code == 404


def test_progress_shows_the_latest_run_stages_in_pipeline_order(env):
    http, state, db, users, row, _ = env
    activate_checklist(db, users["rocan"])
    request_id = submit(http, state, users, row).json()["id"]
    [run] = runs_of(db, request_id)
    extraction = next(s for s in run.stages if s.stage == PipelineStageEnum.EXTRACTION)
    extraction.status = PipelineStageStatus.BERJALAN
    db.commit()

    response = http.get(f"{API}/review-requests/{request_id}/progress")

    assert response.status_code == 200
    body = response.json()
    assert body["run_id"] == str(run.id)
    assert body["request_status"] == "dalam_proses"
    assert [s["stage"] for s in body["stages"]] == STAGE_NAMES
    assert body["stages"][0]["status"] == "berjalan"
    assert all("items" not in s for s in body["stages"])


def test_progress_after_retry_shows_the_new_run(env):
    http, state, _, users, _, _ = env
    request_id = failed_request(env)
    new_run = http.post(f"{API}/review-requests/{request_id}/retry-review").json()["run_id"]

    body = http.get(f"{API}/review-requests/{request_id}/progress").json()

    assert body["run_id"] == new_run
    assert {s["status"] for s in body["stages"]} == {"menunggu"}


def test_progress_before_any_run_has_null_run_and_waiting_stages(env):
    http, state, db, users, row, _ = env
    db.execute(ChecklistVersion.__table__.update().values(is_active=False))
    db.commit()
    request_id = submit(http, state, users, row).json()["id"]

    body = http.get(f"{API}/review-requests/{request_id}/progress").json()

    assert body["run_id"] is None
    assert body["started_at"] is None
    assert [s["stage"] for s in body["stages"]] == STAGE_NAMES
    assert {s["status"] for s in body["stages"]} == {"menunggu"}


@pytest.mark.parametrize("role, code", [("rocan", 200), ("other", 404), ("admin", 403)])
def test_progress_access(env, role, code):
    http, state, db, users, row, _ = env
    activate_checklist(db, users["rocan"])
    request_id = submit(http, state, users, row).json()["id"]
    state["user"] = users[role]

    assert http.get(f"{API}/review-requests/{request_id}/progress").status_code == code


# --- kategori nonaktif (halaman Kategori) ----------------------------------------

def switch_off(db, code):
    db.get(Category, code).is_active = False
    db.commit()


def test_satker_cannot_claim_an_inactive_category(env):
    http, state, db, users, row, broker = env
    activate_checklist(db, users["rocan"])
    switch_off(db, "K2")

    response = submit(http, state, users, row)  # klaim K2

    assert response.status_code == 422
    assert "K2 sedang tidak dipakai" in response.json()["detail"]
    assert db.query(ReviewRequest).filter_by(satker_id=users["satker"].id).count() == 0


def test_a_revision_may_keep_its_old_category_but_not_switch_to_an_inactive_one(env):
    http, state, db, users, row, broker = env
    activate_checklist(db, users["rocan"])
    first = submit(http, state, users, row).json()
    db.get(ReviewRequest, first["id"]).status = ReviewRequestStatus.SELESAI_REVISI
    db.commit()
    switch_off(db, "K2")
    switch_off(db, "K3")

    to_inactive = http.post(f"{API}/review-requests/{first['id']}/resubmit", files=PDF, data={"proposal_category": "K3"})
    kept = http.post(f"{API}/review-requests/{first['id']}/resubmit", files=PDF)

    assert to_inactive.status_code == 422 and "K3 sedang tidak dipakai" in to_inactive.json()["detail"]
    assert kept.status_code == 201 and kept.json()["proposal_category"] == "K2"  # TOR lama tetap K2


def test_a_review_run_keeps_a_copy_of_the_categories_it_started_with(env):
    http, state, db, users, row, broker = env
    activate_checklist(db, users["rocan"])
    switch_off(db, "K3")

    request_id = submit(http, state, users, row).json()["id"]

    [run] = runs_of(db, request_id)
    copy = {c["code"]: c for c in run.provenance["categories"]}
    assert list(copy) == ["K1", "K2", "K3", "K4"]
    assert (copy["K3"]["is_active"], copy["K1"]["name"]) == (False, "RO Wajib")
