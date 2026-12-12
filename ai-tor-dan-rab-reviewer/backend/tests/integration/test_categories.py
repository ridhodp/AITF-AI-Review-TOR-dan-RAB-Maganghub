"""Halaman Kategori ke PostgreSQL sungguhan: K1–K4 tetap, ROCAN mengubah isi dan status."""
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.services.review import llm_config
from app.core.rbac import get_current_user
from app.main import app
from app.models.category import Category
from app.models.user import User, UserRole
from tests.integration.test_results_flow import build_chain
from tests.paths import API

pytestmark = pytest.mark.integration

URL = f"{API}/categories"


@pytest.fixture
def http(db_session):
    state = {"user": User(username=f"R{uuid4().hex[:12]}", hashed_password="x", role=UserRole.ROCAN)}
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_user] = lambda: state["user"]
    try:
        yield TestClient(app), state
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)


def as_role(state, role):
    state["user"] = User(username=f"U{uuid4().hex[:12]}", hashed_password="x", role=role)


EDIT = {"name": "  RO Wajib Nasional ", "description": " RO wajib dan mengikat. ",
        "traits": [" pemeliharaan rutin ", "layanan inti PNBP", "pemeliharaan rutin"], "example": "  "}


def test_the_four_categories_start_active_with_their_prd_names(http):
    client, _ = http

    rows = client.get(URL).json()

    assert [(r["code"], r["name"], r["is_active"]) for r in rows] == [
        ("K1", "RO Wajib", True), ("K2", "RO Prioritas Strategis", True),
        ("K3", "RO Strategis/Diskresioner", True), ("K4", "RO Non-Strategis", True)]


def test_rocan_edits_name_description_traits_and_example(http):
    client, _ = http

    response = client.put(f"{URL}/K1", json=EDIT)

    assert response.status_code == 200, response.text
    body = client.get(f"{URL}/K1").json()
    assert (body["name"], body["description"]) == ("RO Wajib Nasional", "RO wajib dan mengikat.")
    assert (body["traits"], body["example"]) == (["pemeliharaan rutin", "layanan inti PNBP"], "")


def test_k1_to_k3_start_with_the_tim_b_reference_types_and_no_old_fields(http):
    client, _ = http

    rows = {row["code"]: row for row in client.get(URL).json()}

    assert (rows["K1"]["reference_types"], rows["K2"]["reference_types"], rows["K3"]["reference_types"]) == (
        ["pkpn"], ["direktif_presiden", "perpres"], ["renstra"])
    rest = llm_config.S2_CATEGORIES["K4"]  # migration 0021: ciri dan contoh kategori cadangan dari llm_config
    assert (rows["K4"]["traits"], rows["K4"]["example"], rows["K4"]["reference_types"]) == ([rest["trait"]], rest["example"], [])
    assert "criteria" not in rows["K1"] and "question" not in rows["K1"] and "tor_sections" not in rows["K1"]


def test_rocan_sets_the_example_and_reference_types_the_ai_uses(http):
    client, _ = http
    change = {**EDIT, "example": " pemeliharaan server ", "reference_types": ["pkpn", "pkpn"]}

    assert client.put(f"{URL}/K1", json=change).status_code == 200
    body = client.get(f"{URL}/K1").json()

    assert (body["example"], body["reference_types"]) == ("pemeliharaan server", ["pkpn"])


@pytest.mark.parametrize("change", [
    {"name": "  "}, {"traits": [" "]}, {"traits": [{"question": "Q"}]}, {"code": "K5"},
    {"question": "Apakah?"}, {"tor_sections": ["latar_belakang"]}, {"criteria": []}, {"reference_types": ["majalah"]},
])
def test_an_invalid_edit_is_rejected(http, change):
    client, _ = http

    assert client.put(f"{URL}/K1", json={**EDIT, **change}).status_code == 422


def test_malformed_codes_are_422_and_unknown_codes_are_404(http, db_session):
    client, _ = http
    db_session.delete(db_session.get(Category, "K3"))
    db_session.commit()

    assert client.get(f"{URL}/K0").status_code == 422
    assert client.get(f"{URL}/K5").status_code == 404
    assert client.put(f"{URL}/K3", json=EDIT).status_code == 404
    assert client.patch(f"{URL}/K3/status", json={"is_active": False}).status_code == 404


def test_a_category_is_switched_off_and_on_but_k4_stays_active(http):
    client, _ = http

    off = client.patch(f"{URL}/K3/status", json={"is_active": False})
    k4 = client.patch(f"{URL}/K4/status", json={"is_active": False})
    on = client.patch(f"{URL}/K3/status", json={"is_active": True})

    assert off.status_code == 200 and off.json()["is_active"] is False
    assert k4.status_code == 409 and "kategori cadangan" in k4.json()["detail"].lower()
    assert on.status_code == 200 and on.json()["is_active"] is True
    assert client.get(f"{URL}/K4").json()["is_active"] is True


def test_the_database_also_keeps_k4_active(db_session):
    from sqlalchemy.exc import IntegrityError

    db_session.get(Category, "K4").is_active = False
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


@pytest.mark.parametrize("role", [UserRole.SATKER, UserRole.SUPER_ADMIN])
def test_everyone_reads_but_only_rocan_changes(http, role):
    client, state = http
    as_role(state, role)

    assert client.get(URL).status_code == 200
    assert client.put(f"{URL}/K1", json=EDIT).status_code == 403
    assert client.patch(f"{URL}/K3/status", json={"is_active": False}).status_code == 403
    assert client.post(URL, json=EDIT).status_code == 403


def test_categories_can_grow_and_fallback_keeps_its_stored_identity(http):
    client, _ = http
    for number in range(4, 11):
        response = client.post(URL, json={"name": f"RO tambahan {number}"})
        assert response.status_code == 201, response.text
        assert response.json()["display_code"] == f"K{number}"
    rows = client.get(URL).json()
    assert [row["display_code"] for row in rows] == [f"K{i}" for i in range(1, 12)]
    assert rows[-1]["code"] == "K4"
    assert rows[-1]["name"] == "RO Non-Strategis"
    assert rows[-1]["is_active"] and rows[-1]["is_fallback"]
    assert client.put(f"{URL}/K4", json=EDIT).status_code == 409


def test_an_unused_category_is_deleted_but_the_fallback_and_used_ones_are_kept(http, db_session):
    client, _ = http
    created = client.post(URL, json=EDIT).json()["code"]

    deleted = client.delete(f"{URL}/{created}")
    fallback = client.delete(f"{URL}/K4")
    _, _, request, _ = build_chain(db_session)  # pengajuan ini memakai K2
    used = client.delete(f"{URL}/{request.proposal_category}")

    assert deleted.status_code == 204
    assert [row["code"] for row in client.get(URL).json()] == ["K1", "K2", "K3", "K4"]
    assert fallback.status_code == 409 and "cadangan" in fallback.json()["detail"]
    assert used.status_code == 409 and "sudah dipakai" in used.json()["detail"]
    assert client.get(f"{URL}/K2").status_code == 200


def test_deleting_an_unknown_category_is_404_and_only_rocan_may_delete(http):
    client, state = http

    assert client.delete(f"{URL}/K99").status_code == 404
    as_role(state, UserRole.SATKER)
    assert client.delete(f"{URL}/K1").status_code == 403

# --- urutan kategori --------------------------------------------------------------

def test_rocan_reorders_the_contents_while_numbers_stay_k1_to_k4(http):
    client, _ = http

    response = client.put(f"{URL}/order", json={"codes": ["K3", "K1", "K2"]})

    assert response.status_code == 200, response.text
    rows = client.get(URL).json()
    assert [(row["display_code"], row["code"], row["name"]) for row in rows] == [
        ("K1", "K3", "RO Strategis/Diskresioner"), ("K2", "K1", "RO Wajib"),
        ("K3", "K2", "RO Prioritas Strategis"), ("K4", "K4", "RO Non-Strategis")]
    assert response.json() == rows


@pytest.mark.parametrize("codes", [["K1", "K2"], ["K1", "K2", "K3", "K4"], ["K1", "K1", "K2", "K3"], ["K1", "K2", "K9"]])
def test_an_order_must_hold_every_category_but_the_fallback_exactly_once(http, codes):
    client, _ = http
    response = client.put(f"{URL}/order", json={"codes": codes})
    assert response.status_code == 422
    assert [row["code"] for row in client.get(URL).json()] == ["K1", "K2", "K3", "K4"]


def test_only_rocan_reorders(http):
    client, state = http
    as_role(state, UserRole.SATKER)
    assert client.put(f"{URL}/order", json={"codes": ["K3", "K2", "K1"]}).status_code == 403


def test_a_new_category_goes_last_before_the_fallback_after_a_reorder(http):
    client, _ = http
    client.put(f"{URL}/order", json={"codes": ["K3", "K1", "K2"]})

    created = client.post(URL, json={"name": "RO Layanan Lain"}).json()

    assert created["display_code"] == "K4"
    assert [row["code"] for row in client.get(URL).json()] == ["K3", "K1", "K2", created["code"], "K4"]


def test_the_order_decides_the_review_snapshot(http, db_session):
    from app.services import category_service

    client, _ = http
    client.put(f"{URL}/order", json={"codes": ["K2", "K1", "K3"]})

    snapshot = category_service.snapshot(db_session)
    assert [(row["code"], row["display_code"]) for row in snapshot] == [("K2", "K1"), ("K1", "K2"), ("K3", "K3"), ("K4", "K4")]
