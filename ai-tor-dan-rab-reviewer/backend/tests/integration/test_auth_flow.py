"""Alur login → /auth/me ke PostgreSQL sungguhan, untuk setiap peran.

Redis diganti tiruan kecil di memori karena yang diuji di sini adalah lapisan
database: enum role tersimpan, terbaca, dan lolos validasi respons.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api import auth as auth_api
from app.core.database import get_db
from app.core.security import hash_password
from app.main import app
from app.models.user import User, UserRole
from tests.fake_redis import FakeRedis
from tests.paths import API

pytestmark = pytest.mark.integration

PASSWORD = "Rahasia-Integrasi-123"


# Nama lama dipertahankan: test lain mengimpornya dari sini.
MemoryRedis = FakeRedis


@pytest.fixture
def client(db_session, monkeypatch):
    redis = MemoryRedis()
    monkeypatch.setattr(auth_api, "_get_redis", lambda: redis)
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)


def _units(role):
    if role is not UserRole.SATKER:
        return {}
    return {
        "unit_eselon1_code": "E1", "unit_eselon1_name": "Eselon I",
        "unit_eselon2_code": "E2", "unit_eselon2_name": "Eselon II",
    }


@pytest.mark.parametrize("role", list(UserRole), ids=lambda r: r.value)
def test_login_then_me_round_trips_role_through_postgres(client, db_session, role):
    username = f"1990{list(UserRole).index(role):014d}"
    db_session.add(User(username=username, hashed_password=hash_password(PASSWORD), role=role, **_units(role)))
    db_session.commit()

    stored = db_session.execute(text("SELECT role::text FROM users WHERE username = :username"), {"username": username}).scalar_one()
    assert stored == role.value  # label di database adalah VALUE, bukan NAME

    login = client.post(f"{API}/auth/login", json={"username": username, "password": PASSWORD})
    assert login.status_code == 200, login.text

    me = client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {login.json()['access_token']}"})
    assert me.status_code == 200, me.text
    assert me.json()["username"] == username
    assert me.json()["role"] == role.value
    assert "hashed_password" not in me.json()


def test_wrong_password_is_rejected(client, db_session):
    db_session.add(User(username="199000000000000099", hashed_password=hash_password(PASSWORD), role=UserRole.ROCAN))
    db_session.commit()

    response = client.post(f"{API}/auth/login", json={"username": "199000000000000099", "password": "salah-sekali-123"})

    assert response.status_code == 401


def test_unknown_and_known_usernames_are_held_back_the_same_way(client, db_session):
    """Username yang tidak terdaftar ikut dihitung, agar respons tidak membocorkan akun mana yang ada."""
    db_session.add(User(username="rocanada01", hashed_password=hash_password(PASSWORD), role=UserRole.ROCAN))
    db_session.commit()

    answers = {}
    for username in ("rocanada01", "tidakada01"):
        codes = [client.post(f"{API}/auth/login", json={"username": username, "password": "salah"}).status_code
                 for _ in range(6)]
        answers[username] = codes

    assert answers["rocanada01"] == answers["tidakada01"] == [401] * 5 + [429]
