"""PUT /users ke PostgreSQL sungguhan: null pada kolom wajib dan username kembar."""
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.api.users import UNIQUE_VIOLATION
from app.core import rbac
from app.core.database import get_db
from app.main import app
from app.models.user import User, UserRole
from tests.paths import API

pytestmark = pytest.mark.integration


def make(db, role=UserRole.ROCAN, username=None):
    user = User(username=username or f"N{uuid4().hex[:12]}", hashed_password="x", role=role)
    db.add(user)
    db.flush()
    return user


@pytest.fixture
def client(db_session):
    admin = make(db_session, UserRole.SUPER_ADMIN)
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[rbac.get_current_user] = lambda: admin
    try:
        yield TestClient(app, raise_server_exceptions=False)
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(rbac.get_current_user, None)


@pytest.mark.parametrize("field", ["username", "password", "role", "is_active"])
def test_null_for_required_field_is_422_not_misleading_409_or_500(client, db_session, field):
    target = make(db_session)
    db_session.commit()

    response = client.put(f"{API}/users/{target.id}", json={field: None})

    assert response.status_code == 422
    db_session.refresh(target)
    assert target.role == UserRole.ROCAN and target.is_active


def test_changing_username_to_an_existing_one_is_409(client, db_session):
    make(db_session, username="199001010001")
    target = make(db_session)
    db_session.commit()

    response = client.put(f"{API}/users/{target.id}", json={"username": "199001010001"})

    assert response.status_code == 409
    assert response.json()["detail"] == "Username sudah dipakai"


def test_postgres_reports_duplicate_username_with_the_expected_error_code(db_session):
    # Deteksi username kembar di users.py bergantung pada kode ini dari driver PostgreSQL.
    make(db_session, username="199001010002")
    with pytest.raises(IntegrityError) as caught:
        with db_session.begin_nested():
            make(db_session, username="199001010002")

    assert caught.value.orig.pgcode == UNIQUE_VIOLATION


def test_permanent_delete_removes_an_unused_account_only(client, db_session, monkeypatch):
    from app.api import users
    from tests.integration.test_results_flow import build_chain

    monkeypatch.setattr(users, "_revoke_user_sessions", lambda user_id: None)
    admin = app.dependency_overrides[rbac.get_current_user]()
    unused = make(db_session)
    _, satker, _, _ = build_chain(db_session)  # punya pengajuan
    db_session.commit()

    removed = client.delete(f"{API}/users/{unused.id}", params={"permanent": True})
    has_requests = client.delete(f"{API}/users/{satker.id}", params={"permanent": True})
    itself = client.delete(f"{API}/users/{admin.id}", params={"permanent": True})
    soft = client.delete(f"{API}/users/{satker.id}")

    assert removed.status_code == 204 and db_session.get(User, unused.id) is None
    assert has_requests.status_code == 409 and "nonaktifkan saja" in has_requests.json()["detail"]
    assert itself.status_code == 409 and db_session.get(User, admin.id) is not None
    assert soft.status_code == 204 and db_session.get(User, satker.id).is_active is False