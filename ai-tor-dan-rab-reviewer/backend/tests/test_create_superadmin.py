"""Tests for scripts/create_superadmin.py (bootstrap super admin)."""

import importlib.util
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.core.security import verify_password
from app.models.user import UserRole

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "create_superadmin.py"
_spec = importlib.util.spec_from_file_location("create_superadmin", _SCRIPT)
script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(script)


class FakeQuery:
    """Supports ``.filter(User.<col> == value)`` and ``.filter(func.lower(User.<col>) == value)``."""

    def __init__(self, rows):
        self.rows = rows

    def filter(self, *expressions):
        rows = self.rows
        for expr in expressions:
            left, value = expr.left, expr.right.value
            if getattr(left, "name", None) == "lower":  # func.lower(kolom): bandingkan huruf kecil
                column = next(iter(left.clauses)).key
                rows = [row for row in rows if getattr(row, column).lower() == value]
            else:
                rows = [row for row in rows if getattr(row, left.key) == value]
        return FakeQuery(rows)

    def first(self):
        return self.rows[0] if self.rows else None


class FakeDB:
    def __init__(self, rows=None):
        self.rows = list(rows or [])
        self.commits = 0
        self.closed = False

    def query(self, model):
        return FakeQuery(self.rows)

    def add(self, obj):
        self.rows.append(obj)

    def commit(self):
        self.commits += 1

    def rollback(self):
        pass

    def refresh(self, obj):
        if obj.id is None:
            obj.id = uuid4()

    def close(self):
        self.closed = True


def existing(role=UserRole.SATKER, username="999"):
    return SimpleNamespace(id=uuid4(), username=username, role=role)


def test_creates_active_super_admin_with_hashed_password():
    db = FakeDB()

    user = script.create_superadmin(db, username="123", password="rahasia-kuat")

    assert user.role == UserRole.SUPER_ADMIN
    assert user.is_active is True
    assert user.hashed_password != "rahasia-kuat"
    assert verify_password("rahasia-kuat", user.hashed_password)
    assert db.commits == 1


def test_refuses_when_super_admin_already_exists():
    db = FakeDB([existing(UserRole.SUPER_ADMIN, username="1")])

    with pytest.raises(script.SuperAdminError, match="Sudah ada super admin"):
        script.create_superadmin(db, username="123", password="rahasia-kuat")
    assert db.commits == 0


def test_allow_additional_creates_another_super_admin():
    db = FakeDB([existing(UserRole.SUPER_ADMIN, username="1")])

    user = script.create_superadmin(db, username="123", password="rahasia-kuat", allow_additional=True)

    assert user.username == "123"


def test_rejects_duplicate_username():
    db = FakeDB([existing(UserRole.SATKER, username="123")])

    with pytest.raises(script.SuperAdminError, match="sudah dipakai"):
        script.create_superadmin(db, username="123", password="rahasia-kuat")


def test_rejects_short_password_like_the_api():
    with pytest.raises(ValidationError):
        script.create_superadmin(FakeDB(), username="123", password="pendek")


def test_main_never_prints_password_on_validation_error(monkeypatch, capsys):
    db = FakeDB()
    monkeypatch.setattr(script, "SessionLocal", lambda: db)
    monkeypatch.setenv(script.PASSWORD_ENV, "pendek")

    code = script.main(["--username", "123"])

    err = capsys.readouterr().err
    assert code == 1
    assert "password" in err
    assert "pendek" not in err
    assert db.closed


def test_main_creates_user_from_env_password(monkeypatch, capsys):
    db = FakeDB()
    monkeypatch.setattr(script, "SessionLocal", lambda: db)
    monkeypatch.setenv(script.PASSWORD_ENV, "rahasia-kuat")

    code = script.main(["--username", "123"])

    captured = capsys.readouterr()  # sekali saja: panggilan kedua selalu kosong
    assert code == 0
    assert "Super admin dibuat: username=123" in captured.out
    assert "rahasia-kuat" not in captured.out + captured.err
