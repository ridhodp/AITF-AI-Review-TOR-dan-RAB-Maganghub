"""Checklist ke PostgreSQL: versi yang sudah dipakai review terkunci, dan isi bisa disimpan sebagian."""
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.rbac import get_current_user
from app.main import app
from app.models.checklist_builtin_item import ChecklistBuiltinItem
from app.models.checklist_version import ChecklistVersion
from app.models.user import User, UserRole
from tests.integration.test_results_flow import build_chain
from tests.paths import API

pytestmark = pytest.mark.integration

ITEMS = {
    "screening_1_items": [{"display_code": "I.F.1", "inspection_type": "format_completeness", "criterion": "Kriteria baru",
                           "section": "Bagian I", "method": "llm"}],
    "screening_2_items": [{"display_code": "S2.1", "inspection_type": "categorization", "criterion": "Kategori",
                           "section": "Kategorisasi", "method": "llm_rag", "executor": "app"}],
}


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


def test_version_used_by_a_review_run_cannot_be_edited(client, db_session):
    http, state = client
    rocan, _, request, _ = build_chain(db_session)  # membuat checklist + review_run yang memakainya
    state["user"] = rocan
    used = request.review_runs[0].checklist_version

    response = http.put(f"{API}/checklists/{used.id}/items", json=ITEMS)

    assert response.status_code == 409
    db_session.expire_all()
    assert db_session.get(ChecklistVersion, used.id).screening_1_items == []


def test_unused_version_can_still_be_edited(client, db_session):
    http, state = client
    rocan = User(username=f"R{uuid4().hex[:12]}", hashed_password="x", role=UserRole.ROCAN)
    db_session.add(rocan)
    db_session.flush()
    draft = ChecklistVersion(nama_versi="Draf", screening_1_items=[], screening_2_items=[], created_by=rocan.id)
    db_session.add(draft)
    db_session.commit()
    state["user"] = rocan

    response = http.put(f"{API}/checklists/{draft.id}/items", json=ITEMS)

    assert response.status_code == 200, response.text
    db_session.expire_all()
    stored = db_session.get(ChecklistVersion, draft.id).screening_1_items[0]
    assert (stored["executor"], stored["method"], stored["section"]) == ("app", "llm", "Bagian I")


def _rocan(db_session) -> User:
    rocan = User(username=f"R{uuid4().hex[:12]}", hashed_password="x", role=UserRole.ROCAN)
    db_session.add(rocan)
    db_session.flush()
    return rocan


def test_draft_is_filled_one_screening_at_a_time_then_activated(client, db_session):
    http, state = client
    state["user"] = _rocan(db_session)

    created = http.post(f"{API}/checklists", json={"nama_versi": "Draf bertahap"})
    version_id = created.json()["id"]
    first = http.put(f"{API}/checklists/{version_id}/items", json={"screening_2_items": ITEMS["screening_2_items"]})
    early = http.post(f"{API}/checklists/{version_id}/activate")  # Screening 1 masih kosong
    second = http.put(f"{API}/checklists/{version_id}/items", json={"screening_1_items": ITEMS["screening_1_items"]})
    activated = http.post(f"{API}/checklists/{version_id}/activate")

    assert created.status_code == 201 and created.json()["is_active"] is False
    assert first.status_code == second.status_code == 200
    assert early.status_code == 422
    assert activated.status_code == 200
    db_session.expire_all()
    stored = db_session.get(ChecklistVersion, version_id)
    # Penyimpanan Screening 1 tidak menghapus Screening 2 yang disimpan lebih dulu.
    assert [i["display_code"] for i in stored.screening_1_items] == ["I.F.1"]
    assert [i["display_code"] for i in stored.screening_2_items] == ["S2.1"]
    assert stored.is_active is True


def test_draft_is_deleted_but_a_version_used_by_a_review_is_kept(client, db_session):
    http, state = client
    rocan, _, request, _ = build_chain(db_session)
    state["user"] = rocan
    used = request.review_runs[0].checklist_version
    draft_id = http.post(f"{API}/checklists", json={"nama_versi": "Draf batal"}).json()["id"]

    listed = {row["id"]: row for row in http.get(f"{API}/checklists").json()}
    deleted = http.delete(f"{API}/checklists/{draft_id}")
    kept = http.delete(f"{API}/checklists/{used.id}")

    # in_use dihitung dari review_runs sungguhan dalam satu query untuk satu halaman.
    assert listed[str(used.id)]["in_use"] is True and listed[draft_id]["in_use"] is False
    assert listed[draft_id]["is_complete"] is False
    assert deleted.status_code == 204
    assert kept.status_code == 409 and "sudah dipakai untuk review" in kept.json()["detail"]
    db_session.expire_all()
    assert db_session.get(ChecklistVersion, draft_id) is None
    assert db_session.get(ChecklistVersion, used.id) is not None


def test_builtin_items_are_copied_into_a_new_version_and_can_only_be_toggled(client, db_session):
    http, state = client
    state["user"] = _rocan(db_session)
    db_session.add_all([
        ChecklistBuiltinItem(display_code=f"T1.{n}", section="I. Format", inspection_type="format_completeness",
                             method="rule", criterion=f"Aturan {n}", position=n)
        for n in (1, 2)
    ] + [ChecklistBuiltinItem(display_code="T1.9", section="I. Format", inspection_type="format_completeness",
                              method="rule", criterion="Ditarik Tim 1", position=9, is_active=False)])
    db_session.commit()

    version = http.post(f"{API}/checklists", json={"nama_versi": "Dengan bawaan", **ITEMS}).json()
    first = next(item for item in version["screening_1_items"] if item["display_code"] == "T1.1")
    toggled = http.put(f"{API}/checklists/{version['id']}/items",
                       json={"screening_1_items": [{**first, "enabled": False, "criterion": "Diubah"}]})

    assert [i["display_code"] for i in version["screening_1_items"]] == ["I.F.1", "T1.1", "T1.2"]  # urut kode; T1.9 nonaktif
    assert toggled.status_code == 200, toggled.text
    db_session.expire_all()
    stored = db_session.get(ChecklistVersion, version["id"]).screening_1_items
    # Item bawaan tetap ada walau tidak dikirim; item ROCAN yang tidak dikirim terhapus.
    assert [(i["display_code"], i["enabled"], i["criterion"]) for i in stored] == [
        ("T1.1", False, "Aturan 1"), ("T1.2", True, "Aturan 2")]
