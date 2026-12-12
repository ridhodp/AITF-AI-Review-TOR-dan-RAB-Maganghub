"""Tests for manual ROCAN checklist API and validation."""
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import checklists
from app.core import rbac
from app.core.database import get_db
from app.models.checklist_builtin_item import ChecklistBuiltinItem
from app.models.user import UserRole
from app.services import checklist_service
from tests.paths import API


class Query:
    def __init__(self, rows):
        self.rows = list(rows)

    def filter(self, *expressions):
        for expression in expressions:
            text = str(expression)
            if "checklist_versions.id" in text:
                value = expression.right.value
                self.rows = [row for row in self.rows if str(row.id) == str(value)]
            elif "checklist_versions.is_active" in text:
                self.rows = [row for row in self.rows if row.is_active]
        return self

    def order_by(self, *args):
        return self

    def with_for_update(self):
        return self

    def populate_existing(self):
        return self

    def count(self):
        return len(self.rows)

    def limit(self, n):
        self._limit = n
        return self

    def offset(self, k):
        self._offset = k
        return self

    def first(self):
        return self.rows[0] if self.rows else None

    def all(self):
        start = getattr(self, "_offset", 0) or 0
        stop = None if getattr(self, "_limit", None) is None else start + self._limit
        return self.rows[start:stop]


class FakeDB:
    def __init__(self):
        self.rows = []
        self.builtins = []  # baris checklist_builtin_items yang aktif
        self.commits = 0
        self.used_by_review_run = None

    def query(self, model):
        return Query(self.builtins if model is ChecklistBuiltinItem else self.rows)

    def add(self, obj):
        if obj not in self.rows:
            self.rows.append(obj)

    def execute(self, statement):
        if "pg_advisory_xact_lock" not in str(statement):
            for row in self.rows:
                row.is_active = False

    def flush(self):
        for row in self.rows:
            if row.id is None:
                row.id = uuid4()
            if row.created_at is None:
                row.created_at = datetime.now(timezone.utc)

    def commit(self):
        self.commits += 1

    def scalar(self, statement):
        # Hanya dipakai untuk mengecek apakah versi sudah dipakai review run.
        return self.used_by_review_run

    def scalars(self, statement):
        # versions_in_use: bila ada review run, anggap semua versi sudah dipakai.
        return [row.id for row in self.rows] if self.used_by_review_run else []

    def delete(self, obj):
        self.rows.remove(obj)

    def refresh(self, obj):
        if obj.id is None:
            obj.id = uuid4()
        if obj.created_at is None:
            obj.created_at = datetime.now(timezone.utc)


def _actor(role="rocan"):
    return SimpleNamespace(id=uuid4(), role=UserRole(role), is_active=True)


@pytest.fixture
def api():
    user, db = _actor(), FakeDB()
    app = FastAPI()
    app.include_router(checklists.router, prefix=API)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[rbac.get_current_user] = lambda: user
    return TestClient(app), db, user


PLANNING = {"section": "Bagian I - Kelengkapan", "method": "llm_rag", "executor": "app"}


def _items(code="II.B.1"):
    """Body ``PUT /items`` lengkap: kedua screening terisi."""
    item = {"display_code": code, "inspection_type": "format_completeness", "criterion": "Ada tujuan", **PLANNING}
    category = {"display_code": "S2.1", "inspection_type": "categorization", "criterion": "Kategori 1-4",
                "section": "Kategorisasi", "method": "llm_rag", "executor": "app"}
    return {"screening_1_items": [item], "screening_2_items": [category]}


def _payload(name="Checklist v1", code="II.B.1", activate=True):
    """Body ``POST`` seperti yang dikirim frontend: lengkap dan langsung diaktifkan."""
    return {"nama_versi": name, "activate": activate, **_items(code)}


def test_rocan_can_create_manual_checklist_and_receives_stable_item_ids(api):
    client, db, user = api

    response = client.post(f"{API}/checklists", json=_payload())

    assert response.status_code == 201
    body = response.json()
    assert body["created_by"] == str(user.id)
    assert body["is_active"] is True
    item = body["screening_1_items"][0]
    assert item["display_code"] == "II.B.1"
    assert item["item_id"]
    assert len(db.rows) == 1


def test_screening_two_must_contain_exactly_one_categorization_check(api):
    client, db, _ = api
    payload = _payload()
    payload["screening_2_items"].append(payload["screening_2_items"][0].copy())

    response = client.post(f"{API}/checklists", json=payload)

    assert response.status_code == 422
    assert db.rows == []


def test_manual_checklist_rejects_the_same_code_twice(api):
    client, db, _ = api
    payload = _payload()
    payload["screening_1_items"].append({**payload["screening_1_items"][0], "display_code": " ii.b.1 ", "criterion": "Lain"})

    response = client.post(f"{API}/checklists", json=payload)

    assert response.status_code == 422
    assert "kode ii.b.1 dipakai lebih dari sekali" in response.text
    assert db.rows == []


def test_manual_checklist_rejects_unknown_inspection_type(api):
    client, db, _ = api
    payload = _payload()
    payload["screening_1_items"][0]["inspection_type"] = "invalid"

    response = client.post(f"{API}/checklists", json=payload)

    assert response.status_code == 422
    assert db.rows == []


def test_non_rocan_cannot_create_checklist(api):
    client, db, user = api
    user.role = UserRole.SATKER

    response = client.post(f"{API}/checklists", json=_payload())

    assert response.status_code == 403
    assert db.rows == []


def test_create_inactive_version_does_not_replace_active_checklist(api):
    client, db, _ = api
    first = client.post(f"{API}/checklists", json=_payload("v1"))
    second_payload = _payload("v2", activate=False)

    second = client.post(f"{API}/checklists", json=second_payload)
    active = client.get(f"{API}/checklists/active")

    assert first.status_code == second.status_code == 201
    assert second.json()["is_active"] is False
    assert active.json()["nama_versi"] == "v1"
    assert len(db.rows) == 2


def test_activate_checklist_switches_active_version(api):
    client, _, _ = api
    client.post(f"{API}/checklists", json=_payload("v1"))
    second = client.post(f"{API}/checklists", json=_payload("v2", activate=False))

    response = client.post(f"{API}/checklists/{second.json()['id']}/activate")

    assert response.status_code == 200
    assert response.json()["is_active"] is True
    assert client.get(f"{API}/checklists/active").json()["id"] == second.json()["id"]


def test_checklist_endpoints_require_authentication():
    app = FastAPI()
    app.include_router(checklists.router, prefix=API)
    app.dependency_overrides[get_db] = lambda: FakeDB()
    client = TestClient(app)

    response = client.post(f"{API}/checklists", json=_payload())

    assert response.status_code == 401



# --- task 11.5: section, method, executor -----------------------------------------

def test_items_store_section_method_executor_and_string_item_ids(api):
    client, db, _ = api

    response = client.post(f"{API}/checklists", json=_payload())

    assert response.status_code == 201, response.text
    item = response.json()["screening_1_items"][0]
    assert (item["section"], item["method"], item["executor"]) == ("Bagian I - Kelengkapan", "llm_rag", "app")
    assert (item["builtin"], item["enabled"]) == (False, True)
    assert isinstance(db.rows[0].screening_1_items[0]["item_id"], str)


def test_missing_fields_are_reported_for_every_item_in_one_readable_message(api):
    client, db, _ = api
    payload = _payload()
    payload["screening_1_items"] = [
        {"display_code": "I.F.1", "inspection_type": "format_completeness", "criterion": "Ada latar belakang"},
        {"inspection_type": "substance", "criterion": "Sesuai Renstra", "section": "   ", "method": "llm_rag", "executor": "app"},
    ]

    response = client.post(f"{API}/checklists", json=payload)

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert isinstance(detail, str)  # frontend menampilkan detail teks apa adanya
    assert "I.F.1 belum diisi: section, method" in detail
    assert "Screening 1 item ke-2 belum diisi: section" in detail
    assert db.rows == []


@pytest.mark.parametrize("change, message", [
    ({"method": "rule"}, "II.B.1: cara memeriksa hanya AI (llm) atau AI dengan dokumen acuan (llm_rag)"),
    ({"method": "lookup"}, "II.B.1: cara memeriksa hanya AI (llm)"),
    ({"method": "manual"}, "II.B.1: cara memeriksa hanya AI (llm)"),
    ({"executor": "team1_lapis_a"}, "pemeriksa team1_lapis_a hanya untuk pemeriksaan bawaan"),
    ({"inspection_type": "reference_table"}, "jenis tabel acuan hanya untuk pemeriksaan bawaan"),
])
def test_rule_violations_return_422(api, change, message):
    client, db, _ = api
    payload = _payload()
    payload["screening_1_items"][0].update(change)

    response = client.post(f"{API}/checklists", json=payload)

    assert response.status_code == 422
    assert message in response.json()["detail"]
    assert db.rows == []


def test_rocan_items_use_either_ai_method_and_are_always_checked_by_the_app(api):
    client, _, _ = api
    payload = _payload()
    payload["screening_1_items"] = [
        {"display_code": "I.F.1", "inspection_type": "format_completeness", "criterion": "Ada latar belakang",
         "section": "Bagian I", "method": "llm"},  # tanpa executor
        {"display_code": "II.S.2", "inspection_type": "substance", "criterion": "Selaras Renstra",
         "section": "Bagian II", "method": "llm_rag", "executor": "app"},
    ]

    response = client.post(f"{API}/checklists", json=payload)

    assert response.status_code == 201, response.text
    assert [(i["method"], i["executor"]) for i in response.json()["screening_1_items"]] == [("llm", "app"), ("llm_rag", "app")]


def test_duplicate_item_id_returns_422(api):
    client, _, _ = api
    shared = str(uuid4())
    payload = _payload()
    payload["screening_1_items"][0]["item_id"] = shared
    payload["screening_2_items"][0]["item_id"] = shared

    response = client.post(f"{API}/checklists", json=payload)

    assert response.status_code == 422
    assert "dipakai lebih dari sekali" in response.json()["detail"]


@pytest.mark.parametrize("field, value", [
    ("method", "ai"), ("executor", "tim3"), ("inspection_type", "lainnya"), ("item_id", "bukan-uuid"),
])
def test_invalid_values_return_422(api, field, value):
    client, _, _ = api
    payload = _payload()
    payload["screening_1_items"][0][field] = value

    assert client.post(f"{API}/checklists", json=payload).status_code == 422


def test_put_items_is_validated_the_same_way(api):
    client, _, _ = api
    version_id = client.post(f"{API}/checklists", json=_payload()).json()["id"]
    body = _items()
    body["screening_1_items"][0].pop("method")

    response = client.put(f"{API}/checklists/{version_id}/items", json=body)

    assert response.status_code == 422
    assert "II.B.1 belum diisi: method" in response.json()["detail"]


def test_put_items_on_version_used_by_a_review_returns_409(api):
    client, db, _ = api
    version_id = client.post(f"{API}/checklists", json=_payload()).json()["id"]
    original = db.rows[0].screening_1_items
    db.used_by_review_run = uuid4()
    body = _items()
    body["screening_1_items"][0]["criterion"] = "Kriteria diubah"

    response = client.put(f"{API}/checklists/{version_id}/items", json=body)

    assert response.status_code == 409
    assert "buat versi baru" in response.json()["detail"]
    assert db.rows[0].screening_1_items == original


def test_put_items_on_unused_version_succeeds(api):
    client, _, _ = api
    version_id = client.post(f"{API}/checklists", json=_payload()).json()["id"]
    body = _items()
    body["screening_1_items"][0]["criterion"] = "Kriteria diubah"

    response = client.put(f"{API}/checklists/{version_id}/items", json=body)

    assert response.status_code == 200
    assert response.json()["screening_1_items"][0]["criterion"] == "Kriteria diubah"


def test_checklist_list_is_paginated_with_total_count(api):
    client, _, _ = api
    for i in range(3):
        client.post(f"{API}/checklists", json=_payload(f"v{i}", activate=False))

    response = client.get(f"{API}/checklists", params={"limit": 2})

    assert response.headers["X-Total-Count"] == "3"
    assert len(response.json()) == 2


def test_get_checklist_by_id_and_404(api):
    client, _, _ = api
    version_id = client.post(f"{API}/checklists", json=_payload()).json()["id"]

    found = client.get(f"{API}/checklists/{version_id}")
    missing = client.get(f"{API}/checklists/{uuid4()}")
    active = client.get(f"{API}/checklists/active")  # rute /active tetap dikenali

    assert found.status_code == 200 and found.json()["id"] == version_id
    assert missing.status_code == 404 and missing.json()["detail"] == "Versi checklist tidak ditemukan"
    assert active.status_code == 200


# --- simpan sebagian: screening null = belum diisi (POST) / tidak diubah (PUT) -----

def test_post_with_only_a_name_creates_an_empty_inactive_draft(api):
    client, db, _ = api

    response = client.post(f"{API}/checklists", json={"nama_versi": "Draf"})

    assert response.status_code == 201, response.text
    body = response.json()
    assert (body["screening_1_items"], body["screening_2_items"], body["is_active"]) == ([], [], False)
    assert len(db.rows) == 1


def test_post_may_fill_only_one_screening(api):
    client, _, _ = api

    response = client.post(f"{API}/checklists", json={"nama_versi": "Draf", **_items(), "screening_2_items": None})

    assert response.status_code == 201, response.text
    assert response.json()["screening_1_items"][0]["display_code"] == "II.B.1"
    assert response.json()["screening_2_items"] == []


def test_activating_on_create_without_screening_1_returns_422_and_saves_nothing(api):
    client, db, _ = api
    client.post(f"{API}/checklists", json=_payload("v1"))
    payload = _payload("v2")
    payload["screening_1_items"] = None

    response = client.post(f"{API}/checklists", json=payload)

    assert response.status_code == 422
    assert "masih kosong" in response.json()["detail"]
    assert len(db.rows) == 1
    assert client.get(f"{API}/checklists/active").json()["nama_versi"] == "v1"


def test_screening_2_is_not_needed_to_activate(api):
    """Kriteria kategorisasi dikelola di halaman Kategori, bukan di versi checklist."""
    client, _, _ = api

    response = client.post(f"{API}/checklists", json={**_payload("v1"), "screening_2_items": None})

    assert response.status_code == 201, response.text
    assert response.json()["is_active"] is True and response.json()["is_complete"] is True


@pytest.mark.parametrize("field", ["screening_1_items", "screening_2_items"])
def test_empty_list_is_rejected_use_null_instead(api, field):
    client, db, _ = api

    created = client.post(f"{API}/checklists", json={"nama_versi": "Draf", field: []})
    version_id = client.post(f"{API}/checklists", json=_payload()).json()["id"]
    updated = client.put(f"{API}/checklists/{version_id}/items", json={field: []})

    assert created.status_code == updated.status_code == 422
    assert db.rows[0].screening_1_items and db.rows[0].screening_2_items


def test_put_with_nothing_to_change_returns_422(api):
    client, _, _ = api
    version_id = client.post(f"{API}/checklists", json=_payload()).json()["id"]

    response = client.put(f"{API}/checklists/{version_id}/items",
                          json={"screening_1_items": None, "screening_2_items": None})

    assert response.status_code == 422


def test_unknown_body_field_is_rejected(api):
    client, db, _ = api

    response = client.post(f"{API}/checklists", json=_payload() | {"screening_1": []})

    assert response.status_code == 422
    assert db.rows == []


@pytest.mark.parametrize("sent, kept", [("screening_1_items", "screening_2_items"),
                                        ("screening_2_items", "screening_1_items")])
def test_put_changes_only_the_screening_that_was_sent(api, sent, kept):
    client, db, _ = api
    version_id = client.post(f"{API}/checklists", json=_payload()).json()["id"]
    before = db.rows[0].__dict__[kept]
    body = {sent: _items()[sent]}
    body[sent][0]["criterion"] = "Kriteria diubah"

    response = client.put(f"{API}/checklists/{version_id}/items", json=body)

    assert response.status_code == 200, response.text
    assert response.json()[sent][0]["criterion"] == "Kriteria diubah"
    assert response.json()[kept] == before


def test_item_id_must_be_unique_against_the_stored_screening_that_was_not_sent(api):
    client, db, _ = api
    version_id = client.post(f"{API}/checklists", json=_payload()).json()["id"]
    stored_id = db.rows[0].screening_2_items[0]["item_id"]
    body = {"screening_1_items": _items()["screening_1_items"]}
    body["screening_1_items"][0]["item_id"] = stored_id

    response = client.put(f"{API}/checklists/{version_id}/items", json=body)

    assert response.status_code == 422
    assert "dipakai lebih dari sekali" in response.json()["detail"]


def test_draft_can_be_filled_step_by_step_and_then_activated(api):
    client, _, _ = api
    version_id = client.post(f"{API}/checklists", json={"nama_versi": "Draf"}).json()["id"]

    too_early = client.post(f"{API}/checklists/{version_id}/activate")
    client.put(f"{API}/checklists/{version_id}/items", json={"screening_2_items": _items()["screening_2_items"]})
    still_early = client.post(f"{API}/checklists/{version_id}/activate")
    client.put(f"{API}/checklists/{version_id}/items", json={"screening_1_items": _items()["screening_1_items"]})
    activated = client.post(f"{API}/checklists/{version_id}/activate")

    assert too_early.status_code == still_early.status_code == 422
    assert "Screening 1 masih kosong" in too_early.json()["detail"]
    assert "Screening 1 masih kosong" in still_early.json()["detail"]
    assert activated.status_code == 200 and activated.json()["is_active"] is True


def test_put_on_used_version_returns_409_even_for_one_screening(api):
    client, db, _ = api
    version_id = client.post(f"{API}/checklists", json=_payload()).json()["id"]
    db.used_by_review_run = uuid4()

    response = client.put(f"{API}/checklists/{version_id}/items",
                          json={"screening_2_items": _items()["screening_2_items"]})

    assert response.status_code == 409


# --- status versi (is_complete, in_use) dan hapus draf ---------------------------

def test_responses_report_completeness_and_use(api):
    client, db, _ = api
    draft = client.post(f"{API}/checklists", json={"nama_versi": "Draf"}).json()
    full = client.post(f"{API}/checklists", json=_payload("Lengkap")).json()

    assert (draft["is_complete"], draft["in_use"]) == (False, False)
    assert (full["is_complete"], full["in_use"]) == (True, False)

    db.used_by_review_run = uuid4()
    listed = client.get(f"{API}/checklists").json()
    one = client.get(f"{API}/checklists/{full['id']}").json()
    active = client.get(f"{API}/checklists/active").json()

    assert all(version["in_use"] for version in listed)
    assert one["in_use"] is True and active["in_use"] is True


def test_unused_inactive_draft_can_be_deleted(api):
    client, db, _ = api
    client.post(f"{API}/checklists", json=_payload("Aktif"))
    draft_id = client.post(f"{API}/checklists", json={"nama_versi": "Batal"}).json()["id"]

    response = client.delete(f"{API}/checklists/{draft_id}")

    assert response.status_code == 204 and response.content == b""
    assert [row.nama_versi for row in db.rows] == ["Aktif"]
    assert client.get(f"{API}/checklists/{draft_id}").status_code == 404


def test_active_version_cannot_be_deleted(api):
    client, db, _ = api
    active_id = client.post(f"{API}/checklists", json=_payload()).json()["id"]

    response = client.delete(f"{API}/checklists/{active_id}")

    assert response.status_code == 409
    assert "sedang aktif" in response.json()["detail"]
    assert len(db.rows) == 1


def test_version_used_by_a_review_cannot_be_deleted(api):
    client, db, _ = api
    old_id = client.post(f"{API}/checklists", json=_payload("Lama", activate=False)).json()["id"]
    db.used_by_review_run = uuid4()

    response = client.delete(f"{API}/checklists/{old_id}")

    assert response.status_code == 409
    assert "sudah dipakai untuk review" in response.json()["detail"]
    assert len(db.rows) == 1


def test_delete_missing_version_returns_404_and_requires_rocan(api):
    client, _, user = api

    missing = client.delete(f"{API}/checklists/{uuid4()}")
    user.role = UserRole.SATKER
    forbidden = client.delete(f"{API}/checklists/{uuid4()}")

    assert missing.status_code == 404
    assert forbidden.status_code == 403


# --- item bawaan Tim 1: disalin ke versi baru, ROCAN hanya mengaktifkan/menonaktifkan ----

def _builtin(code, inspection_type="format_completeness", method="rule", position=1):
    return SimpleNamespace(
        id=uuid4(), display_code=code, section="I. Format TOR", inspection_type=inspection_type, method=method, applies_to="tor",
        criterion=f"Kriteria {code}", instructions=None, pass_criteria=None, source="Tim 1",
        evidence_requirements={}, position=position, is_active=True,
    )


@pytest.fixture
def with_builtins(api):
    client, db, user = api
    db.builtins = [_builtin("I.F.1"), _builtin("IV.T.1", "reference_table", "lookup", position=2)]
    return client, db


def test_new_version_has_every_builtin_item_enabled_and_all_items_in_code_order(with_builtins):
    client, db = with_builtins

    response = client.post(f"{API}/checklists", json=_payload(activate=False))

    items = response.json()["screening_1_items"]
    assert [(i["display_code"], i["builtin"], i["enabled"]) for i in items] == [
        ("I.F.1", True, True), ("II.B.1", False, True), ("IV.T.1", True, True)]
    # Pemeriksa diturunkan dari jenis: Lapis A untuk format, tahap T4 aplikasi untuk tabel acuan.
    assert [(i["method"], i["executor"]) for i in (items[0], items[2])] == [("rule", "team1_lapis_a"), ("lookup", "app")]
    assert items[0]["item_id"] == str(db.builtins[0].id)


def test_rocan_can_only_toggle_a_builtin_item_not_edit_or_delete_it(with_builtins):
    client, db = with_builtins
    version = client.post(f"{API}/checklists", json=_payload(activate=False)).json()
    by_code = {item["display_code"]: item for item in version["screening_1_items"]}
    first, own = by_code["I.F.1"], by_code["II.B.1"]
    # Item bawaan pertama dinonaktifkan dan isinya "diubah"; item bawaan kedua tidak dikirim.
    edited = {**first, "enabled": False, "criterion": "Diubah ROCAN", "method": "llm"}

    response = client.put(f"{API}/checklists/{version['id']}/items", json={"screening_1_items": [edited, own]})

    assert response.status_code == 200, response.text
    items = response.json()["screening_1_items"]
    assert [(i["display_code"], i["enabled"]) for i in items] == [("I.F.1", False), ("II.B.1", True), ("IV.T.1", True)]
    assert (items[0]["criterion"], items[0]["method"]) == ("Kriteria I.F.1", "rule")


def test_builtin_items_are_not_held_to_the_ai_only_rule(with_builtins):
    client, _ = with_builtins
    version = client.post(f"{API}/checklists", json=_payload(activate=False)).json()

    # Frontend mengirim balik semua item apa adanya, termasuk method rule/lookup milik item bawaan.
    response = client.put(f"{API}/checklists/{version['id']}/items",
                          json={"screening_1_items": version["screening_1_items"]})

    assert response.status_code == 200, response.text


def test_a_copied_builtin_item_that_tim1_withdrew_is_dropped_from_a_new_version(with_builtins):
    client, db = with_builtins
    old = client.post(f"{API}/checklists", json=_payload(activate=False)).json()
    db.builtins = db.builtins[1:]  # Tim 1 menarik I.F.1

    response = client.post(f"{API}/checklists", json={"nama_versi": "Baru", **{
        "screening_1_items": old["screening_1_items"], "screening_2_items": old["screening_2_items"]}})

    assert response.status_code == 201, response.text
    assert [i["display_code"] for i in response.json()["screening_1_items"]] == ["II.B.1", "IV.T.1"]


def test_a_version_needs_an_enabled_item_in_screening_one_before_activation(with_builtins):
    client, db = with_builtins
    version = client.post(f"{API}/checklists", json={"nama_versi": "Bawaan saja", "screening_2_items": _items()["screening_2_items"]}).json()
    assert version["is_complete"] is True  # item bawaan aktif sudah cukup
    all_off = [{**item, "enabled": False} for item in version["screening_1_items"]]

    switched_off = client.put(f"{API}/checklists/{version['id']}/items", json={"screening_1_items": all_off})
    refused = client.post(f"{API}/checklists/{version['id']}/activate")

    assert switched_off.json()["is_complete"] is False
    assert refused.status_code == 422 and "Screening 1 masih kosong" in refused.json()["detail"]

@pytest.mark.parametrize("inspection_type, method, executor", [
    ("format_completeness", "rule", "team1_lapis_a"),   # Lapis A Tim A
    ("format_completeness", "llm", "app"),              # I.M-I.R: LLM Tim A dipanggil aplikasi
    ("reference_table", "lookup", "app"),
    ("reference_table", "rule", "app"),
])
def test_builtin_executor_follows_the_kind_of_check(inspection_type, method, executor):
    db = MagicMock()
    db.query.return_value.filter.return_value.order_by.return_value.all.return_value = [_builtin("I.X.1", inspection_type, method)]

    assert checklist_service.builtin_snapshot(db)[0]["executor"] == executor
