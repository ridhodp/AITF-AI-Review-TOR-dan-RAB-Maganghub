"""Kelola checklist per item ke PostgreSQL sungguhan: salin saat diubah, aktif otomatis, tanpa hapus."""
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.rbac import get_current_user
from app.main import app
from app.models.checklist_builtin_item import ChecklistBuiltinItem
from app.models.checklist_version import ChecklistVersion
from app.models.user import User, UserRole
from app.services import checklist_service as service
from tests.integration.test_results_flow import build_chain
from tests.paths import API

pytestmark = pytest.mark.integration

ITEMS = f"{API}/checklist/items"


def body(code="II.A.1", **extra):
    return {"display_code": code, "section": "II. Kualitas program",
            "method": "llm_rag", "applies_to": "tor", "criterion": f"Kriteria {code}", "pass_criteria": "Ada.", "tor_sections": ["biaya"], **extra}


CATEGORY = body("S2", inspection_type="categorization", section="Kategorisasi")  # kini dikelola di /categories


@pytest.fixture
def http(db_session):
    rocan = User(username=f"R{uuid4().hex[:12]}", hashed_password="x", role=UserRole.ROCAN)
    db_session.add(rocan)
    db_session.commit()
    state = {"user": rocan}
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_user] = lambda: state["user"]
    try:
        yield TestClient(app), state
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)


def codes(view):
    return [item["display_code"] for item in view["items"]]


def by_code(view, code):
    return next(item for item in view["items"] if item["display_code"] == code)


def versions(db):
    db.expire_all()
    return db.query(ChecklistVersion).order_by(ChecklistVersion.created_at).all()


def test_an_empty_system_says_what_is_missing(http):
    client, _ = http

    view = client.get(ITEMS).json()

    assert view == {"checklist_id": None, "is_active": False, "items": [],
                    "missing": ["belum ada item checklist yang aktif"]}


def test_the_first_item_builds_a_checklist_that_is_active_at_once(http, db_session):
    client, _ = http
    db_session.add(ChecklistBuiltinItem(display_code="I.A.1", section="I. Format TOR", inspection_type="format_completeness",
                                        method="rule", applies_to="tor", criterion="Ada K/L", position=1))
    db_session.commit()

    first = client.post(ITEMS, json=body())

    assert first.status_code == 201, first.text
    done = first.json()
    # Kategorisasi tidak lagi syarat: kriterianya ada di halaman Kategori, dan K4 selalu aktif.
    assert (done["is_active"], done["missing"]) == (True, [])
    assert codes(done) == ["I.A.1", "II.A.1"]  # pemeriksaan bawaan ikut checklist pertama
    assert [i["screening"] for i in done["items"]] == [1, 1]
    item = by_code(done, "II.A.1")
    assert (item["applies_to"], item["method"], item["executor"], item["enabled"], item["builtin"]) == (
        "tor", "llm_rag", "app", True, False)
    assert len(versions(db_session)) == 1  # belum dipakai review: diubah di tempat


def test_categorization_is_no_longer_a_checklist_item(http):
    client, _ = http
    item_id = by_code(client.post(ITEMS, json=body()).json(), "II.A.1")["item_id"]

    assert client.post(ITEMS, json=CATEGORY).status_code == 422
    assert client.put(f"{ITEMS}/{item_id}", json=CATEGORY).status_code == 422


def test_an_old_categorization_item_is_hidden_and_kept_when_the_checklist_changes(http, db_session):
    client, state = http
    old = {"item_id": str(uuid4()), "display_code": "S2", "section": "Kategorisasi", "inspection_type": "categorization",
           "method": "llm_rag", "executor": "app", "applies_to": "tor", "criterion": "Kategori sesuai?", "enabled": True}
    version = ChecklistVersion(nama_versi="Lama", created_by=state["user"].id, is_active=True,
                               screening_1_items=[{**old, "item_id": str(uuid4()), "display_code": "II.A.1",
                                                   "inspection_type": "substance"}],
                               screening_2_items=[old])
    db_session.add(version)
    db_session.commit()

    view = client.post(ITEMS, json=body("II.B.1")).json()

    assert codes(view) == ["II.A.1", "II.B.1"]
    db_session.refresh(version)
    assert [item["display_code"] for item in version.screening_2_items] == ["S2"]


def test_editing_keeps_the_id_status_and_position(http):
    client, _ = http
    client.post(ITEMS, json=body("II.A.1"))
    item_id = by_code(client.post(ITEMS, json=body("II.B.1")).json(), "II.B.1")["item_id"]

    edited = client.put(f"{ITEMS}/{item_id}", json=body("II.B.1", criterion="Kriteria baru", applies_to="tor_rab"))

    assert edited.status_code == 200, edited.text
    view = edited.json()
    assert codes(view) == ["II.A.1", "II.B.1"]
    item = by_code(view, "II.B.1")
    assert (item["item_id"], item["criterion"], item["applies_to"], item["enabled"]) == (item_id, "Kriteria baru", "tor_rab", True)
    assert item["inspection_type"] == "tor_rab_alignment"  # diturunkan dari dokumen yang diperiksa
    assert client.get(f"{ITEMS}/{item_id}").json()["criterion"] == "Kriteria baru"


@pytest.mark.parametrize("code", ["II.B.1", " ii.b.1 "])
def test_a_code_cannot_be_used_twice(http, code):
    client, _ = http
    client.post(ITEMS, json=body("II.B.1", criterion="Standar kualitas dokumen"))

    response = client.post(ITEMS, json=body(code, criterion="Kerangka logis"))

    assert response.status_code == 409
    assert response.json()["detail"] == "Kode II.B.1 sudah dipakai item lain; gunakan kode lain"
    assert codes(client.get(ITEMS).json()) == ["II.B.1"]


def test_an_item_cannot_be_renamed_to_a_code_in_use_but_keeps_its_own(http):
    client, _ = http
    client.post(ITEMS, json=body("II.A.1"))
    item_id = by_code(client.post(ITEMS, json=body("II.B.1")).json(), "II.B.1")["item_id"]

    taken = client.put(f"{ITEMS}/{item_id}", json=body("II.A.1"))
    own = client.put(f"{ITEMS}/{item_id}", json=body("ii.b.1", criterion="Kriteria baru"))

    assert taken.status_code == 409 and "Kode II.A.1 sudah dipakai item lain" in taken.json()["detail"]
    assert own.status_code == 200, own.text


def test_a_switched_off_item_still_holds_its_code(http):
    client, _ = http
    client.post(ITEMS, json=body("II.A.1"))
    item_id = by_code(client.post(ITEMS, json=body("II.B.1")).json(), "II.B.1")["item_id"]
    client.patch(f"{ITEMS}/{item_id}/status", json={"enabled": False})

    response = client.post(ITEMS, json=body("II.B.1"))

    assert response.status_code == 409
    assert response.json()["detail"] == "Kode II.B.1 sudah dipakai item lain (nonaktif); gunakan kode lain"


def test_a_builtin_check_holds_its_code(http, db_session):
    client, _ = http
    db_session.add(ChecklistBuiltinItem(display_code="I.A.1", section="I", inspection_type="format_completeness",
                                        method="rule", applies_to="tor", criterion="Ada K/L", position=1))
    db_session.commit()
    client.post(ITEMS, json=body("II.A.1"))

    response = client.post(ITEMS, json=body("I.A.1"))

    assert response.status_code == 409
    assert response.json()["detail"] == "Kode I.A.1 sudah dipakai pemeriksaan bawaan; gunakan kode lain"


def test_builtin_checks_can_only_be_switched(http, db_session):
    client, _ = http
    db_session.add(ChecklistBuiltinItem(display_code="I.A.1", section="I", inspection_type="format_completeness",
                                        method="rule", applies_to="tor", criterion="Ada K/L", position=1))
    db_session.commit()
    view = client.post(ITEMS, json=body("II.A.1")).json()  # agar tetap ada item aktif setelah I.A.1 dimatikan
    builtin = by_code(view, "I.A.1")

    locked = client.put(f"{ITEMS}/{builtin['item_id']}", json=body("I.A.1"))
    toggled = client.patch(f"{ITEMS}/{builtin['item_id']}/status", json={"enabled": False})

    assert locked.status_code == 409 and "Pemeriksaan bawaan tidak bisa diubah" in locked.json()["detail"]
    assert toggled.status_code == 200 and by_code(toggled.json(), "I.A.1")["enabled"] is False


def test_items_are_switched_off_not_deleted_and_the_active_checklist_must_stay_complete(http, db_session):
    client, _ = http
    first = by_code(client.post(ITEMS, json=body("II.A.1")).json(), "II.A.1")["item_id"]
    second = by_code(client.post(ITEMS, json=body("II.B.1")).json(), "II.B.1")["item_id"]

    off = client.patch(f"{ITEMS}/{first}/status", json={"enabled": False})
    last = client.patch(f"{ITEMS}/{second}/status", json={"enabled": False})

    assert off.status_code == 200 and by_code(off.json(), "II.A.1")["enabled"] is False
    assert last.status_code == 409 and "akan menjadi tidak lengkap" in last.json()["detail"]
    view = client.get(ITEMS).json()
    assert view["is_active"] is True and by_code(view, "II.B.1")["enabled"] is True  # tidak ada yang berubah
    assert codes(view) == ["II.A.1", "II.B.1"]  # item nonaktif tetap ada


def test_a_checklist_used_by_a_review_is_copied_before_it_changes(http, db_session):
    client, _ = http
    used_id = client.post(ITEMS, json=body("II.A.1")).json()["checklist_id"]
    _, _, request, _ = build_chain(db_session)
    request.review_runs[0].checklist_version_id = used_id  # review memakai checklist ini
    db_session.commit()

    view = client.post(ITEMS, json=body("II.C.1")).json()

    assert view["checklist_id"] != used_id and view["is_active"] is True
    assert codes(view) == ["II.A.1", "II.C.1"]
    old = db_session.get(ChecklistVersion, used_id)
    db_session.refresh(old)
    assert [i["display_code"] for i in old.screening_1_items] == ["II.A.1"]  # versi lama utuh
    assert old.is_active is False


def test_items_are_kept_in_code_order_and_the_reorder_endpoint_is_gone(http):
    client, _ = http
    for code in ("II.B.10", "IV.A.1", "I.Z.2", "II.B.2", "III.A.1", "i.b.1"):
        view = client.post(ITEMS, json=body(code)).json()

    assert codes(view) == ["i.b.1", "I.Z.2", "II.B.2", "II.B.10", "III.A.1", "IV.A.1"]
    assert client.put(f"{ITEMS}/order", json={"item_ids": [view["items"][0]["item_id"]]}).status_code in (404, 405, 422)


@pytest.mark.parametrize("change", [
    {"method": "rule"}, {"method": "manual"}, {"inspection_type": "reference_table"}, {"applies_to": "kak"},
    {"section": "  "}, {"executor": "team1_lapis_a"},
])
def test_rocan_items_follow_the_ai_only_rules(http, change):
    client, _ = http

    assert client.post(ITEMS, json={**body(), **change}).status_code == 422


def test_unknown_item_is_404_and_only_rocan_may_manage(http, db_session):
    client, state = http

    assert client.get(f"{ITEMS}/{uuid4()}").status_code == 404
    assert client.patch(f"{ITEMS}/{uuid4()}/status", json={"enabled": False}).status_code == 404
    state["user"] = User(username=f"S{uuid4().hex[:12]}", hashed_password="x", role=UserRole.SUPER_ADMIN)
    assert client.get(ITEMS).status_code == 403


def test_a_new_builtin_check_is_not_added_over_an_item_with_its_code(http, db_session):
    client, state = http
    client.post(ITEMS, json=body("II.A.1"))
    client.post(ITEMS, json=body("I.A.1"))  # item buatan ROCAN, seperti checklist yang diisi skrip lama
    db_session.add(ChecklistBuiltinItem(display_code="i.a.1", section="I", inspection_type="format_completeness",
                                        method="rule", applies_to="tor", criterion="Ada K/L", position=1))
    db_session.commit()

    with pytest.raises(service.ChecklistItemConflict, match="Kode I.A.1 sudah dipakai item lain"):
        service.add_new_builtin_items(db_session, state["user"])

    assert codes(client.get(ITEMS).json()) == ["I.A.1", "II.A.1"]


@pytest.mark.parametrize("change", [
    {"pass_criteria": None}, {"instructions": "x"}, {"source": "PMK"},
    {"method": "llm_rag", "applies_to": "rab", "tor_sections": []},
])
def test_item_fields_that_would_mislead_the_review_are_refused(http, change):
    client, _ = http

    assert client.post(ITEMS, json={**body(), **change}).status_code == 422


def test_an_item_without_a_code_is_refused_but_an_old_one_without_a_code_stays_readable(http, db_session):
    client, state = http
    no_code = {key: value for key, value in body().items() if key != "display_code"}

    assert client.post(ITEMS, json=no_code).status_code == 422
    assert client.post(ITEMS, json={**body(), "display_code": "  "}).status_code == 422

    old = {"item_id": str(uuid4()), "display_code": None, "section": "II", "inspection_type": "substance", "method": "llm",
           "executor": "app", "applies_to": "rab", "criterion": "Item lama tanpa kode", "enabled": True, "builtin": False}
    db_session.add(ChecklistVersion(nama_versi="lama", created_by=state["user"].id, is_active=True, screening_1_items=[old], screening_2_items=[]))
    db_session.commit()

    assert client.get(f"{ITEMS}/{old['item_id']}").json()["display_code"] is None
    assert client.put(f"{ITEMS}/{old['item_id']}", json={**body("II.Z.1"), "applies_to": "rab", "method": "llm", "tor_sections": []}).status_code == 200


def test_a_code_used_by_team_a_is_refused_and_an_item_keeps_its_own_code_when_edited(http):
    client, _ = http

    assert client.post(ITEMS, json=body("I.M.1")).status_code == 409
    first = by_code(client.post(ITEMS, json=body("II.A.1")).json(), "II.A.1")["item_id"]
    second = by_code(client.post(ITEMS, json=body("II.B.1")).json(), "II.B.1")["item_id"]

    assert client.put(f"{ITEMS}/{first}", json=body("II.A.1", criterion="Diubah")).status_code == 200
    assert client.put(f"{ITEMS}/{second}", json=body("II.A.1")).status_code == 409
    renamed = client.put(f"{ITEMS}/{second}", json=body("i.m.1"))
    assert renamed.status_code == 409
    assert renamed.json()["detail"] == "Kode i.m.1 sudah dipakai pemeriksaan bawaan; gunakan kode lain"


def test_reference_types_count_only_the_active_documents(http, db_session):
    from app.models.reference_document import ReferenceDocument, ReferenceDocumentStatus

    client, state = http
    for number, (doc_type, status) in enumerate([("pmk", "active"), ("pmk", "active"), ("pmk", "failed"), ("renstra", "pending")]):
        db_session.add(ReferenceDocument(
            title=f"Dokumen {number}", doc_type=doc_type, filename=f"{number}.pdf", sha256=f"{number:064d}", storage_key=f"k{number}",
            status=ReferenceDocumentStatus(status), uploaded_by=state["user"].id))
    db_session.commit()

    types = {option["key"]: option["documents"] for option in client.get(f"{ITEMS}/reference-types").json()}

    assert types["pmk"] == 2 and types["renstra"] == 0


def test_rocan_items_are_deleted_but_builtin_checks_are_kept(http, db_session):
    client, _ = http
    db_session.add(ChecklistBuiltinItem(display_code="I.A.1", section="I", inspection_type="format_completeness",
                                        method="rule", applies_to="tor", criterion="Ada K/L", position=1))
    db_session.commit()
    client.post(ITEMS, json=body("II.A.1"))
    view = client.post(ITEMS, json=body("II.B.1")).json()

    builtin = client.delete(f"{ITEMS}/{by_code(view, 'I.A.1')['item_id']}")
    own = client.delete(f"{ITEMS}/{by_code(view, 'II.B.1')['item_id']}")

    assert builtin.status_code == 409 and "nonaktifkan saja" in builtin.json()["detail"]
    assert own.status_code == 200 and codes(own.json()) == ["I.A.1", "II.A.1"]
    assert codes(client.get(ITEMS).json()) == ["I.A.1", "II.A.1"]


def test_deleting_from_a_checklist_used_by_a_review_keeps_the_old_version_intact(http, db_session):
    client, _ = http
    client.post(ITEMS, json=body("II.A.1"))
    view = client.post(ITEMS, json=body("II.B.1")).json()
    used_id = view["checklist_id"]
    _, _, request, _ = build_chain(db_session)
    request.review_runs[0].checklist_version_id = used_id
    db_session.commit()

    after = client.delete(f"{ITEMS}/{by_code(view, 'II.B.1')['item_id']}").json()

    assert after["checklist_id"] != used_id and codes(after) == ["II.A.1"]
    old = db_session.get(ChecklistVersion, used_id)
    db_session.refresh(old)
    assert [item["display_code"] for item in old.screening_1_items] == ["II.A.1", "II.B.1"]


def test_the_last_active_item_cannot_be_deleted_and_unknown_items_are_404(http):
    client, state = http
    only = by_code(client.post(ITEMS, json=body("II.A.1")).json(), "II.A.1")["item_id"]

    refused = client.delete(f"{ITEMS}/{only}")

    assert refused.status_code == 409 and "akan menjadi tidak lengkap" in refused.json()["detail"]
    assert client.delete(f"{ITEMS}/{uuid4()}").status_code == 404
    state["user"] = User(username=f"S{uuid4().hex[:12]}", hashed_password="x", role=UserRole.SATKER)
    assert client.delete(f"{ITEMS}/{only}").status_code == 403


def test_a_satker_sees_only_the_active_items_and_cannot_change_any(http, db_session):
    client, state = http
    on = by_code(client.post(ITEMS, json=body("II.A.1")).json(), "II.A.1")["item_id"]
    off = by_code(client.post(ITEMS, json=body("II.B.1")).json(), "II.B.1")["item_id"]
    client.patch(f"{ITEMS}/{off}/status", json={"enabled": False})
    before = client.get(ITEMS).json()
    state["user"] = User(username=f"S{uuid4().hex[:12]}", hashed_password="x", role=UserRole.SATKER)

    view = client.get(ITEMS)

    assert view.status_code == 200
    assert codes(view.json()) == ["II.A.1"]  # item nonaktif tidak ditampilkan
    assert all("executor" not in item and "parent_item_id" not in item for item in view.json()["items"])
    assert view.json()["checklist_id"] is None
    assert client.get(f"{ITEMS}/tor-sections").status_code == client.get(f"{ITEMS}/reference-types").status_code == 200
    attempts = [
        client.post(ITEMS, json=body("II.C.1")), client.put(f"{ITEMS}/{on}", json=body("II.A.1", criterion="Diubah")),
        client.delete(f"{ITEMS}/{on}"), client.patch(f"{ITEMS}/{on}/status", json={"enabled": False}),
        client.get(f"{ITEMS}/{on}"),
    ]
    assert [r.status_code for r in attempts] == [403] * len(attempts)

    rocan = User(username=f"R{uuid4().hex[:12]}", hashed_password="x", role=UserRole.ROCAN)
    db_session.add(rocan)
    db_session.commit()
    state["user"] = rocan
    assert client.get(ITEMS).json() == before  # tidak ada yang berubah
