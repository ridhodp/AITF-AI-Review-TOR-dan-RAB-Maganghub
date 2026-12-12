"""Property-based checks for role guards (tasks.md Property 8)."""

from types import SimpleNamespace
from uuid import uuid4

from fastapi import APIRouter, Depends, FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings, strategies as st

from app.core import rbac
from app.core.database import get_db
from app.core.security import TokenData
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


def build_client(user):
    app = FastAPI()
    app.dependency_overrides[get_db] = lambda: FakeDB(user)
    router = APIRouter()
    business_calls = []

    @router.get("/rocan", dependencies=[Depends(rbac.require_role("rocan"))])
    def rocan_action():
        business_calls.append(True)
        return {"ok": True}

    app.include_router(router)
    return TestClient(app), business_calls


@settings(max_examples=30, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(role=st.sampled_from([r for r in UserRole if r is not UserRole.ROCAN]))
def test_disallowed_role_is_forbidden_before_business_logic(role, monkeypatch):
    # Roles come from a PostgreSQL enum column, so only real UserRole members
    # can reach the guard; non-enum values are covered in test_rbac.py.
    user = SimpleNamespace(
        id=uuid4(),
        username="123",
        role=role,
        is_active=True,
    )
    client, business_calls = build_client(user)
    monkeypatch.setattr(
        rbac,
        "decode_token",
        lambda token, expected_type="access": TokenData(
            user_id=str(user.id), token_type="access", role=role.value
        ),
    )
    response = client.get("/rocan", headers={"Authorization": "Bearer valid"})
    assert response.status_code == 403
    assert business_calls == []


@settings(max_examples=30, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(roles=st.sets(st.sampled_from([r.value for r in UserRole]), min_size=1))
def test_only_listed_roles_pass_the_guard(roles, monkeypatch):
    for role in UserRole:
        user = SimpleNamespace(id=uuid4(), username="123", role=role, is_active=True)
        app = FastAPI()
        app.dependency_overrides[get_db] = lambda u=user: FakeDB(u)

        @app.get("/guarded", dependencies=[Depends(rbac.require_role(*roles))])
        def guarded():
            return {"ok": True}

        monkeypatch.setattr(
            rbac,
            "decode_token",
            lambda token, expected_type="access", u=user: TokenData(
                user_id=str(u.id), token_type="access", role=u.role.value
            ),
        )
        response = TestClient(app).get("/guarded", headers={"Authorization": "Bearer valid"})
        assert response.status_code == (200 if role.value in roles else 403)
