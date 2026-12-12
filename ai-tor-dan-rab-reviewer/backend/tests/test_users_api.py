"""Tests for Super Admin user management API."""

from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.api import users
from app.core.database import get_db
from app.core import rbac
from app.models.user import UserRole
from tests.paths import API


class Query:
    def __init__(self, rows):
        self.rows = rows
        self.filters = []

    def filter(self, *expressions):
        self.filters.extend(expressions)
        for expression in expressions:
            value = getattr(expression.right, "value", None)
            text = str(expression)
            if "lower(users.username)" in text:  # tidak membedakan huruf besar/kecil
                self.rows = [row for row in self.rows if row.username.lower() == value]
            elif "users.username" in text:
                self.rows = [row for row in self.rows if row.username == value]
            elif "users.role" in text:
                self.rows = [row for row in self.rows if row.role == value]
            elif "users.id" in text:
                if "!= " in text:
                    self.rows = [row for row in self.rows if str(row.id) != str(value)]
                else:
                    self.rows = [row for row in self.rows if str(row.id) == str(value)]
        return self

    def all(self):
        start = getattr(self, "_offset", 0) or 0
        stop = None if getattr(self, "_limit", None) is None else start + self._limit
        return self.rows[start:stop]

    def order_by(self, *args):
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


class FakeDB:
    def __init__(self, rows=None):
        self.rows = rows or []
        self.added = []
        self.deleted = []

    def query(self, model):
        return Query(self.rows)

    def add(self, obj):
        self.added.append(obj)
        self.rows.append(obj)

    def commit(self):
        pass

    def refresh(self, obj):
        if getattr(obj, "id", None) is None:
            obj.id = uuid4()
        if getattr(obj, "created_at", None) is None:
            obj.created_at = datetime.now(timezone.utc)
        if getattr(obj, "updated_at", None) is None:
            obj.updated_at = datetime.now(timezone.utc)


UNITS = {
    "unit_eselon1_code": "E1", "unit_eselon1_name": "Ditjen Uji",
    "unit_eselon2_code": "E2", "unit_eselon2_name": "Direktorat Uji",
}
NO_UNITS = {field: None for field in UNITS}


def make_user(role="super_admin"):
    """Meniru model User: kolom unit selalu ada; terisi hanya untuk satker."""
    return SimpleNamespace(
        id=uuid4(), username="111", hashed_password="hashed", role=UserRole(role),
        is_active=True, created_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc),
        **(UNITS if role == "satker" else NO_UNITS),
    )


UNIT_LIST = {("E1", "E2"): ("Ditjen Uji", "Direktorat Uji")}


@pytest.fixture
def api(monkeypatch):
    # Daftar satuan kerja palsu: hanya pasangan E1/E2 yang ada. Kueri sungguhannya diuji di
    # tests/integration/test_satker_units.py.
    monkeypatch.setattr(users.unit_service, "unit_names", lambda db, e1, e2: UNIT_LIST.get((e1, e2)))
    admin = make_user("super_admin")
    db = FakeDB()
    app = FastAPI()
    app.include_router(users.router, prefix=API)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[rbac.get_current_user] = lambda: admin
    monkeypatch.setattr(users, "_get_redis", lambda: SimpleNamespace(scan_iter=lambda pattern: [], delete=lambda *keys: 0))
    return TestClient(app), db, admin


def test_create_user_hashes_password_and_never_exposes_it(api):
    client, db, _ = api
    response = client.post(f"{API}/users", json={"username": "222", "password": "safe-password", "role": "rocan"})
    assert response.status_code == 201
    assert response.json()["username"] == "222"
    assert "password" not in response.json() and "hashed_password" not in response.json()
    assert db.added[0].hashed_password != "safe-password"


def test_create_user_rejects_duplicate_username(api):
    client, db, _ = api
    existing = make_user("rocan")
    existing.username = "222"
    db.rows.append(existing)
    response = client.post(f"{API}/users", json={"username": "222", "password": "safe-password", "role": "rocan"})
    assert response.status_code == 409


def test_user_list_accepts_role_filter(api):
    client, db, _ = api
    rocan = make_user("rocan")
    rocan.username = "333"
    satker = make_user("satker")
    satker.username = "444"
    db.rows.extend([rocan, satker])
    response = client.get(f"{API}/users?role=rocan")
    assert response.status_code == 200
    assert [user["username"] for user in response.json()] == ["333"]


def test_update_user_updates_fields_and_hashes_password(api):
    client, db, _ = api
    target = make_user("rocan")
    target.username = "555"
    db.rows.append(target)
    response = client.put(f"{API}/users/{target.id}", json={"password": "new-password", "role": "satker", **UNITS})
    assert response.status_code == 200
    assert target.hashed_password != "new-password"
    assert target.role == UserRole.SATKER


def test_delete_soft_deactivates_and_revokes_sessions(api):
    client, db, _ = api
    target = make_user("satker")
    target.username = "666"
    db.rows.append(target)
    revoked = []
    users._get_redis = lambda: SimpleNamespace(scan_iter=lambda pattern: ["refresh:test:1"], delete=lambda *keys: revoked.extend(keys))
    response = client.delete(f"{API}/users/{target.id}")
    assert response.status_code == 204
    assert target.is_active is False
    assert revoked == ["refresh:test:1"]


def test_create_user_rejects_password_shorter_than_eight_characters(api):
    client, _, _ = api
    response = client.post(f"{API}/users", json={"username": "777", "password": "short", "role": "rocan"})
    assert response.status_code == 422


def test_non_admin_cannot_create_users(monkeypatch):
    admin = make_user("satker")
    app = FastAPI()
    app.include_router(users.router, prefix=API)
    app.dependency_overrides[get_db] = lambda: FakeDB()
    app.dependency_overrides[rbac.get_current_user] = lambda: admin
    response = TestClient(app).post(f"{API}/users", json={"username": "888", "password": "safe-password", "role": "rocan"})
    assert response.status_code == 403


def test_user_not_found_on_update_returns_404(api):
    client, _, _ = api
    response = client.put(f"{API}/users/{uuid4()}", json={"role": "rocan"})
    assert response.status_code == 404


def test_user_not_found_on_delete_returns_404(api):
    client, _, _ = api
    response = client.delete(f"{API}/users/{uuid4()}")
    assert response.status_code == 404


def test_update_user_revokes_sessions_when_account_is_deactivated(api, monkeypatch):
    client, db, _ = api
    target = make_user("rocan")
    revoked = []
    db.rows.append(target)
    monkeypatch.setattr(users, "_revoke_user_sessions", lambda user_id: revoked.append(user_id))

    response = client.put(f"{API}/users/{target.id}", json={"is_active": False})

    assert response.status_code == 200
    assert target.is_active is False
    assert revoked == [str(target.id)]


def test_update_user_does_not_change_password_when_password_is_omitted(api):
    client, db, _ = api
    target = make_user("rocan")
    original_hash = target.hashed_password
    db.rows.append(target)

    response = client.put(f"{API}/users/{target.id}", json={"username": "Updated"})

    assert response.status_code == 200
    assert target.hashed_password == original_hash



@pytest.mark.parametrize("method", ["put", "delete"])
@pytest.mark.parametrize("bad_id", ["bukan-uuid", "123", "00000000-0000-0000-0000"])
def test_invalid_user_id_returns_422_without_touching_db(api, monkeypatch, method, bad_id):
    client, db, _ = api
    monkeypatch.setattr(db, "query", lambda model: pytest.fail("DB tidak boleh disentuh untuk ID tidak valid"))

    kwargs = {"json": {"role": "rocan"}} if method == "put" else {}
    response = getattr(client, method)(f"{API}/users/{bad_id}", **kwargs)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["path", "user_id"]


# --- Unit Eselon wajib untuk Satker (task 5.4, PRD K-05/K-06, kontrak §3.2) ----

NEW_SATKER = {"username": "333", "password": "safe-password", "role": "satker"}


def test_create_satker_with_units_succeeds_and_trims_values(api):
    client, db, _ = api
    padded = {field: f"  {value}  " for field, value in UNITS.items()}

    response = client.post(f"{API}/users", json=NEW_SATKER | padded)

    assert response.status_code == 201
    assert {field: response.json()[field] for field in UNITS} == UNITS


@pytest.mark.parametrize("missing", ["unit_eselon1_code", "unit_eselon2_code"])
def test_create_satker_without_a_unit_code_returns_422(api, missing):
    client, db, _ = api
    units = {field: value for field, value in UNITS.items() if field != missing}

    response = client.post(f"{API}/users", json=NEW_SATKER | units)

    assert response.status_code == 422
    assert response.json()["detail"] == "Akun Satker wajib memiliki kode Unit Eselon I dan II"
    assert db.added == []


def test_satker_unit_names_come_from_the_unit_list_not_from_the_form(api):
    client, db, _ = api
    codes_only = {"unit_eselon1_code": "E1", "unit_eselon2_code": "E2", "unit_eselon2_name": "Salah Ketik"}

    response = client.post(f"{API}/users", json=NEW_SATKER | codes_only)

    assert response.status_code == 201
    body = response.json()
    assert (body["unit_eselon1_name"], body["unit_eselon2_name"]) == ("Ditjen Uji", "Direktorat Uji")


def test_satker_unit_not_in_the_unit_list_returns_422(api):
    client, db, _ = api

    response = client.post(f"{API}/users", json=NEW_SATKER | {"unit_eselon1_code": "E1", "unit_eselon2_code": "E9"})

    assert response.status_code == 422
    assert response.json()["detail"] == "Unit Eselon I E1 / Eselon II E9 tidak ditemukan di daftar satuan kerja"
    assert db.added == []


def test_editing_satker_username_does_not_recheck_an_unchanged_unit(api, monkeypatch):
    client, db, _ = api
    satker = make_user("satker")
    db.rows.append(satker)
    monkeypatch.setattr(users.unit_service, "unit_names", lambda db, e1, e2: pytest.fail("unit tidak berubah"))

    response = client.put(f"{API}/users/{satker.id}", json={"username": "NamaBaru"})

    assert response.status_code == 200
    assert satker.unit_eselon2_name == "Direktorat Uji"


def test_changing_satker_unit_is_checked_against_the_unit_list(api):
    client, db, _ = api
    satker = make_user("satker")
    db.rows.append(satker)

    response = client.put(f"{API}/users/{satker.id}", json={"unit_eselon2_code": "E9"})

    assert response.status_code == 422
    assert satker.unit_eselon2_code == "E2"


def test_create_satker_with_blank_unit_returns_422(api):
    client, db, _ = api

    response = client.post(f"{API}/users", json=NEW_SATKER | UNITS | {"unit_eselon2_code": "   "})

    assert response.status_code == 422
    assert db.added == []


@pytest.mark.parametrize("role", ["rocan", "super_admin"])
def test_create_non_satker_with_units_returns_422(api, role):
    client, db, _ = api

    response = client.post(f"{API}/users", json=NEW_SATKER | {"role": role} | UNITS)

    assert response.status_code == 422
    assert "hanya untuk peran satker" in response.json()["detail"]
    assert db.added == []


def test_update_role_to_satker_without_units_returns_422(api):
    client, db, _ = api
    target = make_user("rocan")
    db.rows.append(target)

    response = client.put(f"{API}/users/{target.id}", json={"role": "satker"})

    assert response.status_code == 422
    assert target.role == UserRole.ROCAN  # tidak ada yang berubah


def test_update_removing_unit_from_satker_returns_422(api):
    client, db, _ = api
    target = make_user("satker")
    db.rows.append(target)

    response = client.put(f"{API}/users/{target.id}", json={"unit_eselon2_code": None})

    assert response.status_code == 422
    assert target.unit_eselon2_code == "E2"


def test_update_satker_to_rocan_requires_clearing_units(api):
    client, db, _ = api
    target = make_user("satker")
    db.rows.append(target)

    rejected = client.put(f"{API}/users/{target.id}", json={"role": "rocan"})
    accepted = client.put(f"{API}/users/{target.id}", json={"role": "rocan"} | NO_UNITS)

    assert rejected.status_code == 422
    assert accepted.status_code == 200
    assert target.role == UserRole.ROCAN
    assert all(getattr(target, field) is None for field in UNITS)


def test_update_satker_username_only_keeps_existing_units(api):
    client, db, _ = api
    target = make_user("satker")
    db.rows.append(target)

    response = client.put(f"{API}/users/{target.id}", json={"username": "NamaBaru"})

    assert response.status_code == 200
    assert response.json()["unit_eselon2_code"] == "E2"


# --- null eksplisit pada PUT dan pemetaan IntegrityError ---------------------

@pytest.mark.parametrize("field", ["username", "password", "role", "is_active"])
def test_update_with_null_for_required_field_returns_422_and_changes_nothing(api, field):
    # Dulu: null diterapkan ke kolom NOT NULL, database menolak, lalu dijawab 409
    # "Username sudah dipakai" yang menyesatkan (atau 500 untuk password).
    client, db, _ = api
    target = make_user("rocan")
    db.rows.append(target)
    before = dict(vars(target))

    response = client.put(f"{API}/users/{target.id}", json={field: None})

    assert response.status_code == 422
    assert "tidak boleh null" in response.text
    assert vars(target) == before


def _integrity_error(pgcode):
    return IntegrityError("UPDATE users ...", {}, SimpleNamespace(pgcode=pgcode))


def test_unique_violation_on_commit_is_reported_as_duplicate_username(api, monkeypatch):
    # Dua request bersamaan dengan username sama bisa lolos pengecekan awal; database yang menolak.
    client, db, _ = api
    target = make_user("rocan")
    db.rows.append(target)
    monkeypatch.setattr(db, "commit", lambda: (_ for _ in ()).throw(_integrity_error("23505")))
    monkeypatch.setattr(db, "rollback", lambda: None, raising=False)

    response = client.put(f"{API}/users/{target.id}", json={"username": "999"})

    assert response.status_code == 409
    assert response.json()["detail"] == "Username sudah dipakai"


@pytest.mark.parametrize("method", ["post", "put"])
def test_other_integrity_errors_are_not_disguised_as_duplicate_username(api, monkeypatch, method):
    client, db, _ = api
    target = make_user("rocan")
    db.rows.append(target)
    monkeypatch.setattr(db, "commit", lambda: (_ for _ in ()).throw(_integrity_error("23502")))  # not_null_violation
    monkeypatch.setattr(db, "rollback", lambda: None, raising=False)
    quiet = TestClient(client.app, raise_server_exceptions=False)

    if method == "post":
        response = quiet.post(f"{API}/users", json={"username": "777", "password": "safe-password", "role": "rocan"})
    else:
        response = quiet.put(f"{API}/users/{target.id}", json={"username": "Baru1"})

    assert response.status_code == 500
    assert "Username sudah dipakai" not in response.text



# --- username: huruf dan angka, 3–30, tanpa membedakan huruf besar/kecil -----------

def _create(client, username, **extra):
    return client.post(f"{API}/users", json={"username": username, "password": "safe-password", "role": "rocan", **extra})


@pytest.mark.parametrize("username", ["ab", "a" * 31, "rocan dirjen", "rocan_01", "rocan-01", "rócan01", "", "   "])
def test_invalid_username_returns_422_with_readable_message(api, username):
    client, db, _ = api

    response = _create(client, username)

    assert response.status_code == 422
    assert response.json()["detail"][0]["msg"] == "Username hanya boleh huruf dan angka (3–30 karakter)"
    assert db.added == []


@pytest.mark.parametrize("username", ["abc", "a" * 30, "Rocan01", "199001012020011001"])
def test_valid_usernames_are_accepted(api, username):
    client, _, _ = api

    assert _create(client, username).status_code == 201


def test_surrounding_spaces_are_trimmed_and_case_is_kept_for_display(api):
    client, db, _ = api

    response = _create(client, "  RocanDirjen01  ")

    assert response.status_code == 201
    assert response.json()["username"] == "RocanDirjen01"
    assert db.added[0].username == "RocanDirjen01"


def test_username_differing_only_in_case_is_a_duplicate(api):
    client, db, _ = api
    existing = make_user("rocan")
    existing.username = "Rocan01"
    db.rows.append(existing)

    response = _create(client, "ROCAN01")

    assert response.status_code == 409
    assert response.json()["detail"] == "Username sudah dipakai"


def test_password_spaces_are_not_trimmed(api):
    client, db, _ = api

    _create(client, "rocan01", password=" kata sandi ")

    from app.core.security import verify_password
    assert verify_password(" kata sandi ", db.added[0].hashed_password)
    assert not verify_password("kata sandi", db.added[0].hashed_password)


def test_user_list_is_paginated_with_total_count(api):
    client, db, _ = api
    for i in range(5):
        user = make_user("rocan")
        user.username = f"rocan{i}"
        db.rows.append(user)

    response = client.get(f"{API}/users", params={"limit": 2, "offset": 1})

    assert response.status_code == 200
    assert response.headers["X-Total-Count"] == "5"
    assert len(response.json()) == 2


def test_user_list_rejects_limit_above_200(api):
    client, _, _ = api

    assert client.get(f"{API}/users", params={"limit": 201}).status_code == 422
