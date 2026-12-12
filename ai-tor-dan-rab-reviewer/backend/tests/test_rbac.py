"""Tests for authentication and role guards."""
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.security import TokenData
from app.core import rbac
from app.models.user import UserRole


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


@pytest.fixture
def user():
    return SimpleNamespace(id=uuid4(), username="123", role=UserRole.ROCAN, is_active=True)


def client_with_guard(monkeypatch, user):
    app = FastAPI()
    app.dependency_overrides[get_db] = lambda: FakeDB(user)
    app.include_router(rbac_test_router())
    monkeypatch.setattr(
        rbac,
        "decode_token",
        lambda token, expected_type="access": TokenData(user_id=str(user.id), token_type="access", role="rocan"),
    )
    return TestClient(app)


def rbac_test_router():
    from fastapi import APIRouter

    router = APIRouter()

    @router.get("/rocan", dependencies=[Depends(rbac.require_role("rocan"))])
    def rocan_only():
        return {"ok": True}

    @router.get("/admin", dependencies=[Depends(rbac.require_role("super_admin"))])
    def admin_only():
        return {"ok": True}

    return router


def test_missing_bearer_token_returns_401(monkeypatch, user):
    client = client_with_guard(monkeypatch, user)
    response = client.get("/rocan")
    assert response.status_code == 401


def test_allowed_role_reaches_endpoint(monkeypatch, user):
    client = client_with_guard(monkeypatch, user)
    response = client.get("/rocan", headers={"Authorization": "Bearer valid"})
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_disallowed_role_returns_403_without_running_endpoint(monkeypatch, user):
    client = client_with_guard(monkeypatch, user)
    response = client.get("/admin", headers={"Authorization": "Bearer valid"})
    assert response.status_code == 403
    assert response.json() == {"detail": "Akses ditolak: peran tidak memiliki izin"}


def test_require_role_accepts_multiple_valid_roles():
    assert callable(rbac.require_role("rocan", "super_admin"))


@pytest.mark.parametrize("roles", [("rocn",), ("rocan", "admin"), ("ROCAN",)])
def test_require_role_rejects_unknown_role_names_at_definition(roles):
    with pytest.raises(ValueError, match="Peran tidak dikenal"):
        rbac.require_role(*roles)


def test_require_role_rejects_empty_role_list():
    with pytest.raises(ValueError, match="minimal satu peran"):
        rbac.require_role()


@pytest.mark.parametrize("bad_role", ["rocan", SimpleNamespace(value="rocan"), None])
def test_non_enum_role_raises_instead_of_returning_403(monkeypatch, bad_role):
    user = SimpleNamespace(id=uuid4(), username="123", role=bad_role, is_active=True)
    client = client_with_guard(monkeypatch, user)
    with pytest.raises(TypeError, match="seharusnya UserRole"):
        client.get("/rocan", headers={"Authorization": "Bearer valid"})


def test_non_enum_role_returns_500_to_client(monkeypatch):
    user = SimpleNamespace(id=uuid4(), username="123", role="rocan", is_active=True)
    app = FastAPI()
    app.dependency_overrides[get_db] = lambda: FakeDB(user)
    app.include_router(rbac_test_router())
    monkeypatch.setattr(
        rbac,
        "decode_token",
        lambda token, expected_type="access": TokenData(user_id=str(user.id), token_type="access", role="rocan"),
    )
    client = TestClient(app, raise_server_exceptions=False)
    response = client.get("/rocan", headers={"Authorization": "Bearer valid"})
    assert response.status_code == 500
    assert "UserRole" not in response.text
