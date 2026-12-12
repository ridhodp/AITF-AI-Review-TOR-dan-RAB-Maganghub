"""Authentication endpoint and token lifecycle tests (tasks.md 3.4)."""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jose import JWTError

from app.api import auth
from app.core.database import get_db
from app.core.security import create_access_token, create_refresh_token, decode_token, hash_password
from app.api.auth import router
from tests.fake_redis import FakeRedis
from tests.paths import API


class FakeQuery:
    def __init__(self, user):
        self.user = user

    def filter(self, *args):
        return self

    def first(self):
        return self.user


class FakeDB:
    def __init__(self, user):
        self.user = user

    def query(self, model):
        return FakeQuery(self.user)

    def commit(self):
        self.committed = True


def make_user(password="correct-password"):
    return SimpleNamespace(
        id=uuid4(),
        username="198001012000011001",
        nama="Tester",
        hashed_password=hash_password(password),
        role=SimpleNamespace(value="rocan"),
        email="tester@example.test",
        is_active=True,
    )


@pytest.fixture
def setup_auth(monkeypatch):
    user = make_user()
    redis = FakeRedis()
    app = FastAPI()
    app.include_router(router, prefix=API)
    app.dependency_overrides[get_db] = lambda: FakeDB(user)
    monkeypatch.setattr(auth, "_get_redis", lambda: redis)
    return TestClient(app), user, redis


def test_login_with_valid_credentials_returns_tokens_and_stores_session(setup_auth):
    client, user, redis = setup_auth
    response = client.post(f"{API}/auth/login", json={"username": user.username, "password": "correct-password"})

    assert response.status_code == 200
    body = response.json()
    assert body["access_token"]
    assert body["refresh_token"]
    assert body["token_type"] == "bearer"
    assert len(redis.values) == 1


def test_login_with_invalid_password_returns_generic_401(setup_auth):
    client, user, _ = setup_auth
    response = client.post(f"{API}/auth/login", json={"username": user.username, "password": "wrong-password"})

    assert response.status_code == 401
    assert response.json()["detail"] == "Username atau kata sandi tidak valid"


def test_login_with_unknown_username_returns_same_generic_401(setup_auth):
    client, _, _ = setup_auth
    response = client.post(f"{API}/auth/login", json={"username": "missing", "password": "wrong-password"})

    assert response.status_code == 401
    assert response.json()["detail"] == "Username atau kata sandi tidak valid"


def test_decode_rejects_expired_access_token():
    expired = create_access_token("user-1", "123", "rocan", expire_minutes=-1)

    with pytest.raises(JWTError):
        decode_token(expired)


def test_logout_invalidates_refresh_session(setup_auth):
    client, user, redis = setup_auth
    login = client.post(f"{API}/auth/login", json={"username": user.username, "password": "correct-password"})
    refresh_token = login.json()["refresh_token"]
    assert len(redis.values) == 1

    response = client.post(f"{API}/auth/logout", json={"refresh_token": refresh_token})

    assert response.status_code == 200
    assert response.json()["message"] == "Berhasil logout. Sesi telah dihapus."
    assert redis.values == {}


def test_refresh_rotates_old_session_token(setup_auth):
    client, user, redis = setup_auth
    login = client.post(f"{API}/auth/login", json={"username": user.username, "password": "correct-password"})
    old_token = login.json()["refresh_token"]

    response = client.post(f"{API}/auth/refresh", json={"refresh_token": old_token})

    assert response.status_code == 200
    new_token = response.json()["refresh_token"]
    assert new_token != old_token
    assert len(redis.values) == 1
    assert auth._redis_refresh_key(str(user.id), old_token) not in redis.values
    assert auth._redis_refresh_key(str(user.id), new_token) in redis.values


# --- GET /auth/me ------------------------------------------------------------

from datetime import datetime, timezone  # noqa: E402

from app.models.user import UserRole  # noqa: E402


def make_profile(role=UserRole.SATKER, is_active=True):
    now = datetime.now(timezone.utc)
    return SimpleNamespace(
        id=uuid4(), username="198001012010011001", nama="Satker Uji", hashed_password=hash_password("x" * 8),
        role=role, email=None, is_active=is_active,
        unit_eselon1_code="E1", unit_eselon1_name="Ditjen Uji", unit_eselon2_code="E2", unit_eselon2_name="Dit Uji",
        created_at=now, updated_at=now,
    )


def me_client(user):
    app = FastAPI()
    app.include_router(router, prefix=API)
    app.dependency_overrides[get_db] = lambda: FakeDB(user)
    return TestClient(app)


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize("role", list(UserRole))
def test_me_returns_current_user_for_every_role(role):
    user = make_profile(role)
    token = create_access_token(str(user.id), user.username, role.value)

    response = me_client(user).get(f"{API}/auth/me", headers=bearer(token))

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == str(user.id)
    assert body["role"] == role.value
    assert body["unit_eselon2_code"] == "E2"
    assert "hashed_password" not in body and "password" not in body


def test_me_without_token_returns_401():
    response = me_client(make_profile()).get(f"{API}/auth/me")
    assert response.status_code == 401


def test_me_rejects_refresh_token_used_as_bearer():
    user = make_profile()
    refresh_token = create_refresh_token(str(user.id))

    response = me_client(user).get(f"{API}/auth/me", headers=bearer(refresh_token))

    assert response.status_code == 401


def test_me_rejects_deactivated_account():
    user = make_profile(is_active=False)
    token = create_access_token(str(user.id), user.username, user.role.value)

    response = me_client(user).get(f"{API}/auth/me", headers=bearer(token))

    assert response.status_code == 401


# --- POST /auth/change-password ---------------------------------------------

from app.core.security import verify_password  # noqa: E402


def change(client, user, current="correct-password", new="new-password-123"):
    token = create_access_token(str(user.id), user.username, user.role.value)
    return client.post(
        f"{API}/auth/change-password",
        json={"current_password": current, "new_password": new},
        headers=bearer(token),
    )


def test_change_password_saves_hash_revokes_sessions_and_returns_new_tokens(setup_auth):
    client, user, redis = setup_auth
    old = client.post(f"{API}/auth/login", json={"username": user.username, "password": "correct-password"})
    old_refresh = old.json()["refresh_token"]

    response = change(client, user)

    assert response.status_code == 200
    assert verify_password("new-password-123", user.hashed_password)
    new_refresh = response.json()["refresh_token"]
    assert list(redis.values) == [auth._redis_refresh_key(str(user.id), new_refresh)]
    assert client.post(f"{API}/auth/refresh", json={"refresh_token": old_refresh}).status_code == 401
    assert client.post(f"{API}/auth/refresh", json={"refresh_token": new_refresh}).status_code == 200


def test_change_password_with_wrong_current_password_returns_400_and_changes_nothing(setup_auth):
    client, user, redis = setup_auth
    before = user.hashed_password

    response = change(client, user, current="wrong-password")

    assert response.status_code == 400
    assert response.json()["detail"] == "Kata sandi saat ini salah"
    assert user.hashed_password == before
    assert redis.values == {}


@pytest.mark.parametrize("new", ["short", "x" * 129])
def test_change_password_rejects_new_password_outside_length_rule(setup_auth, new):
    client, user, _ = setup_auth
    assert change(client, user, new=new).status_code == 422


def test_change_password_rejects_reusing_current_password(setup_auth):
    client, user, _ = setup_auth
    response = change(client, user, new="correct-password")
    assert response.status_code == 422


def test_change_password_without_token_returns_401(setup_auth):
    client, _, _ = setup_auth
    response = client.post(
        f"{API}/auth/change-password", json={"current_password": "correct-password", "new_password": "new-password-123"}
    )
    assert response.status_code == 401


def test_change_password_keeps_old_password_when_redis_is_down(setup_auth, monkeypatch):
    client, user, _ = setup_auth
    before = user.hashed_password

    def down():
        raise ConnectionError("redis down")

    monkeypatch.setattr(auth, "_get_redis", down)
    response = change(client, user)

    assert response.status_code == 503
    assert user.hashed_password == before


# --- batas percobaan login -----------------------------------------------------------------

def login(client, username, password):
    return client.post(f"{API}/auth/login", json={"username": username, "password": password})


def fail(client, username, times):
    for _ in range(times):
        assert login(client, username, "salah-terus").status_code == 401


def test_too_many_failures_block_even_the_right_password_until_the_window_passes(setup_auth):
    client, user, redis = setup_auth
    fail(client, user.username, 5)

    blocked = login(client, user.username, "correct-password")

    assert blocked.status_code == 429
    assert blocked.headers["Retry-After"] == "900"
    assert blocked.json()["detail"] == "Terlalu banyak percobaan login yang gagal. Coba lagi dalam 15 menit."
    redis.advance(30)
    soon = login(client, user.username, "correct-password")  # 870 detik: dibulatkan ke atas, bukan 14 menit
    assert (soon.headers["Retry-After"], soon.json()["detail"][-9:]) == ("870", "15 menit.")
    redis.advance(570)
    later = login(client, user.username, "correct-password")
    assert (later.headers["Retry-After"], later.json()["detail"][-8:]) == ("300", "5 menit.")
    redis.advance(300)
    assert login(client, user.username, "correct-password").status_code == 200


def test_the_window_counts_from_the_first_failure_not_the_last(setup_auth):
    client, user, redis = setup_auth
    fail(client, user.username, 4)
    redis.advance(899)
    fail(client, user.username, 1)  # kegagalan ke-5, tepat sebelum jendela habis

    assert login(client, user.username, "correct-password").headers["Retry-After"] == "1"


def test_a_successful_login_clears_the_failures(setup_auth):
    client, user, _ = setup_auth
    fail(client, user.username, 4)
    assert login(client, user.username, "correct-password").status_code == 200

    fail(client, user.username, 4)  # tanpa pengosongan, kegagalan ke-5 sudah ditahan
    assert login(client, user.username, "salah-terus").status_code == 401


def test_failures_count_per_username_ignoring_case_and_spaces(setup_auth):
    client, user, _ = setup_auth
    for variant in ("ROCAN01", " rocan01 ", "Rocan01", "rocan01", "rOcAn01"):
        assert login(client, variant, "salah-terus").status_code == 401

    assert login(client, "rocan01", "salah-terus").status_code == 429
    assert login(client, "satker01", "salah-terus").status_code == 401  # username lain tidak ikut tertahan


def test_a_failure_count_without_expiry_does_not_block_forever(setup_auth):
    client, user, redis = setup_auth
    redis.values["login:gagal:" + user.username] = "5"  # expire gagal dipasang

    assert login(client, user.username, "correct-password").headers["Retry-After"] == "900"
    redis.advance(900)
    assert login(client, user.username, "correct-password").status_code == 200


def test_login_still_works_when_the_failure_count_cannot_be_read(setup_auth):
    client, user, redis = setup_auth

    def broken(key):
        raise ConnectionError("redis")
    redis.get = broken

    assert login(client, user.username, "correct-password").status_code == 200


def test_password_longer_than_128_characters_is_rejected_before_checking(setup_auth):
    client, user, redis = setup_auth

    assert login(client, user.username, "x" * 129).status_code == 422
    assert login(client, user.username, "x" * 128).status_code == 401
    assert redis.values == {"login:gagal:" + user.username: "1"}  # hanya yang sampai diperiksa yang dihitung


def test_validation_errors_do_not_return_the_submitted_password():
    from app.main import app as main_app

    response = TestClient(main_app).post("/api/v1/auth/login", json={"username": "tester", "password": {"text": "private"}})
    assert response.status_code == 422
    assert "private" not in response.text
    assert any(error["loc"][-1] == "password" for error in response.json()["detail"])
