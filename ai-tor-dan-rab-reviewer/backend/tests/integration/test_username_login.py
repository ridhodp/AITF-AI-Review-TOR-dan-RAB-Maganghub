"""Login dengan username ke PostgreSQL sungguhan (keputusan 14 Nov 2026).

Username: huruf dan angka, 3–30 karakter, unik dan dicocokkan tanpa membedakan
huruf besar/kecil, ditampilkan sesuai ketikan.
"""
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import text
from sqlalchemy.exc import DataError, IntegrityError

from app.api import auth as auth_api
from app.core import rbac
from app.core.database import get_db
from app.core.security import hash_password
from app.main import app
from app.models.user import User, UserRole
from tests.integration.test_auth_flow import MemoryRedis
from tests.paths import API

pytestmark = pytest.mark.integration

PASSWORD = "Rahasia Integrasi 123 "  # spasi di akhir sengaja: kata sandi tidak dipangkas


@pytest.fixture
def client(db_session, monkeypatch):
    monkeypatch.setattr(auth_api, "_get_redis", lambda: MemoryRedis())
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(rbac.get_current_user, None)


def add_user(db, username, role=UserRole.ROCAN):
    user = User(username=username, hashed_password=hash_password(PASSWORD), role=role)
    db.add(user)
    db.commit()
    return user


@pytest.mark.parametrize("typed", ["RocanDirjen01", "rocandirjen01", "ROCANDIRJEN01", "  rocanDirjen01  "])
def test_login_ignores_case_and_surrounding_spaces(client, db_session, typed):
    add_user(db_session, "RocanDirjen01")

    response = client.post(f"{API}/auth/login", json={"username": typed, "password": PASSWORD})

    assert response.status_code == 200, response.text
    claims = jwt.get_unverified_claims(response.json()["access_token"])
    assert claims["username"] == "RocanDirjen01"  # tampilan sesuai ketikan saat dibuat
    assert "nip" not in claims


def test_password_is_not_trimmed_on_login(client, db_session):
    add_user(db_session, "rocan02")

    response = client.post(f"{API}/auth/login", json={"username": "rocan02", "password": PASSWORD.strip()})

    assert response.status_code == 401


@pytest.mark.parametrize("typed", ["ro", "rocan dirjen", "rocan_01", "x" * 60])
def test_malformed_username_on_login_is_generic_401_not_422(client, db_session, typed):
    response = client.post(f"{API}/auth/login", json={"username": typed, "password": PASSWORD})

    assert response.status_code == 401
    assert response.json()["detail"] == "Username atau kata sandi tidak valid"


def test_api_rejects_username_differing_only_in_case(client, db_session):
    admin = add_user(db_session, "superadmin1", UserRole.SUPER_ADMIN)
    add_user(db_session, "Rocan03")
    app.dependency_overrides[rbac.get_current_user] = lambda: admin

    response = client.post(f"{API}/users", json={"username": "ROCAN03", "password": "safe-password", "role": "rocan"})

    assert response.status_code == 409
    assert response.json()["detail"] == "Username sudah dipakai"


def _insert(db, username):
    with db.begin_nested():
        db.execute(
            text("INSERT INTO users (id, username, hashed_password, role) VALUES (:id, :u, 'x', 'rocan')"),
            {"id": uuid4(), "u": username},
        )


def test_database_rejects_case_variant_duplicate_even_without_the_api(db_session):
    _insert(db_session, "Rocan04")
    with pytest.raises(IntegrityError) as caught:
        _insert(db_session, "rocan04")
    assert caught.value.orig.pgcode == "23505"  # unique_violation


@pytest.mark.parametrize("bad", ["ro", "rocan dirjen", "rocan_05", "a" * 31])
def test_database_check_rejects_malformed_username_even_without_the_api(db_session, bad):
    # Format salah → CHECK (23514); lebih dari 30 karakter ditolak kolom varchar(30) lebih dulu (22001).
    with pytest.raises((IntegrityError, DataError)) as caught:
        _insert(db_session, bad)
    assert caught.value.orig.pgcode in ("23514", "22001")
