"""Alur verifikasi ROCAN ke PostgreSQL sungguhan (task 18).

Menangkap hal yang tidak terlihat oleh test berbasis fake: perubahan di dalam
JSONB ``hasil_final`` benar-benar tersimpan, ``hasil_ai`` tidak ikut berubah,
dan riwayat edit tertulis ke tabelnya.
"""
import copy
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.rbac import get_current_user
from app.main import app
from app.models.checklist_version import ChecklistVersion
from app.models.hasil_review import HasilFinalEdit, HasilReview
from app.models.master_ro import MasterRORow
from app.models.review_request import ProposalCategory, ReviewRequest, ReviewRequestStatus
from app.models.review_run import ReviewRun
from app.models.user import User, UserRole
from tests.paths import API

pytestmark = pytest.mark.integration

ITEM = str(uuid4())
HASIL_AI = {"items": [{"item_id": ITEM, "display_code": "I.F.1", "status": "Sesuai",
                       "explanation": "Ada latar belakang", "evidence": [], "error_reason": None}]}


def build_chain(db, status=ReviewRequestStatus.SIAP_DIVERIFIKASI):
    """User → Master RO → pengajuan → checklist → review run → hasil review."""
    units = {"unit_eselon1_code": "E1", "unit_eselon1_name": "Eselon I",
             "unit_eselon2_code": "E2", "unit_eselon2_name": "Eselon II"}
    rocan = User(username=f"R{uuid4().hex[:17]}", hashed_password="x", role=UserRole.ROCAN)
    satker = User(username=f"S{uuid4().hex[:17]}", hashed_password="x", role=UserRole.SATKER, **units)
    db.add_all([rocan, satker])
    db.flush()

    # Kode RO unik per panggilan: kombinasi Master RO tidak boleh kembar dalam satu tahun.
    row = MasterRORow(fiscal_year=2027, is_active=True, program_code="P", program_name="Program",
                      activity_code="A", activity_name="Kegiatan", kro_code="K", kro_name="KRO",
                      ro_code=uuid4().hex[:8], ro_name="RO", **units)
    checklist = ChecklistVersion(nama_versi="Uji", screening_1_items=[], screening_2_items=[], created_by=rocan.id)
    db.add_all([row, checklist])
    db.flush()

    request = ReviewRequest(
        satker_id=satker.id, master_ro_row_id=row.id, fiscal_year=2027, title="TOR Uji", description="d",
        proposal_category=ProposalCategory.K2, hierarchy_snapshot={}, status=status,
        tor_storage_key="tor_rab/t.pdf", tor_sha256="a" * 64, tor_filename="t.pdf", tor_size_bytes=1,
        rab_storage_key="tor_rab/r.pdf", rab_sha256="b" * 64, rab_filename="r.pdf", rab_size_bytes=1,
    )
    db.add(request)
    db.flush()
    run = ReviewRun(review_request_id=request.id, checklist_version_id=checklist.id, extraction_path="team1")
    db.add(run)
    db.flush()
    hasil = HasilReview(review_request_id=request.id, run_id=run.id,
                        hasil_ai=copy.deepcopy(HASIL_AI), hasil_final=copy.deepcopy(HASIL_AI))
    db.add(hasil)
    db.commit()
    return rocan, satker, request, hasil


@pytest.fixture
def client(db_session):
    state = {}
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_user] = lambda: state["user"]
    try:
        yield TestClient(app), state
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)


def test_edit_persists_to_postgres_and_ai_result_is_untouched(client, db_session):
    http, state = client
    rocan, _, request, hasil = build_chain(db_session)
    state["user"] = rocan

    response = http.patch(f"{API}/review-requests/{request.id}/result/final", json={
        "expected_revision": 0,
        "items": [{"item_id": ITEM, "status": "Tidak Sesuai atau perlu revisi", "rocan_note": "Kurang dasar hukum"}],
    })
    assert response.status_code == 200, response.text

    db_session.expire_all()  # baca ulang dari database, bukan dari objek di memori
    stored = db_session.get(HasilReview, hasil.id)
    item = stored.hasil_final["items"][0]
    assert (item["status"], item["checked"], item["rocan_note"]) == ("Tidak Sesuai atau perlu revisi", True, "Kurang dasar hukum")
    assert stored.hasil_ai == HASIL_AI
    assert stored.final_revision == 1
    edits = db_session.query(HasilFinalEdit).filter_by(hasil_review_id=hasil.id).all()
    assert {(e.field, e.old_value, e.new_value, e.changed_by) for e in edits} == {
        ("status", "Sesuai", "Tidak Sesuai atau perlu revisi", rocan.id),
        ("checked", None, True, rocan.id),
        ("rocan_note", None, "Kurang dasar hukum", rocan.id),
    }


def test_second_editor_with_stale_revision_gets_409(client, db_session):
    http, state = client
    rocan, _, request, hasil = build_chain(db_session)
    state["user"] = rocan
    url = f"{API}/review-requests/{request.id}/result/final"

    first = http.patch(url, json={"expected_revision": 0, "items": [{"item_id": ITEM, "rocan_note": "Bu Rina"}]})
    second = http.patch(url, json={"expected_revision": 0, "items": [{"item_id": ITEM, "rocan_note": "Pak Budi"}]})

    assert first.status_code == 200
    assert second.status_code == 409
    db_session.expire_all()
    assert db_session.get(HasilReview, hasil.id).hasil_final["items"][0]["rocan_note"] == "Bu Rina"


def test_history_endpoint_reads_from_database(client, db_session):
    http, state = client
    rocan, _, request, _ = build_chain(db_session)
    state["user"] = rocan
    url = f"{API}/review-requests/{request.id}/result"
    http.patch(f"{url}/final", json={"expected_revision": 0, "final_category": "K3"})

    db_session.expire_all()
    history = http.get(f"{url}/history").json()

    assert [(h["revision"], h["field"], h["old"], h["new"]) for h in history] == [(1, "final_category", None, "K3")]


def test_finalize_persists_status_decision_and_satker_can_read(client, db_session):
    http, state = client
    rocan, satker, request, hasil = build_chain(db_session)
    state["user"] = rocan
    url = f"{API}/review-requests/{request.id}"

    response = http.post(f"{url}/finalize", json={"decision": "selesai_revisi", "final_category": "K2", "note": "Revisi RAB"})
    assert response.status_code == 200, response.text

    db_session.expire_all()
    assert db_session.get(ReviewRequest, request.id).status == ReviewRequestStatus.SELESAI_REVISI
    stored = db_session.get(HasilReview, hasil.id)
    assert (stored.decision.value, stored.final_category, stored.finalized_by) == ("selesai_revisi", "K2", rocan.id)
    [entry] = db_session.query(HasilFinalEdit).filter_by(hasil_review_id=hasil.id).all()
    assert (entry.field, entry.change_reason) == ("finalization", "Revisi RAB")

    state["user"] = satker
    view = http.get(f"{url}/result")
    assert view.status_code == 200
    assert "hasil_ai" not in view.json()
    assert view.json()["finalization_note"] == "Revisi RAB"
    state["user"] = rocan
    assert http.get(f"{url}/result").json()["finalization_note"] == "Revisi RAB"
