"""Unit akun Satker divalidasi ke daftar satuan kerja, ke PostgreSQL sungguhan (kontrak §3.2)."""
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api import users as users_api
from app.core import rbac
from app.core.database import get_db
from app.main import app
from app.models.unit import UnitEselon1, UnitEselon2
from app.models.user import User, UserRole
from tests.paths import API

pytestmark = pytest.mark.integration


@pytest.fixture
def client(db_session, monkeypatch):
    admin = User(username=f"sa{uuid4().hex[:10]}", hashed_password="x", role=UserRole.SUPER_ADMIN)
    setjen = UnitEselon1(code="01", name="Sekretariat Jenderal")
    ekodig = UnitEselon1(code="11", name="Ditjen Ekosistem Digital")
    db_session.add_all([
        admin, setjen, ekodig,
        UnitEselon2(eselon1=setjen, code="12", name="Sekretariat Dewan Pers"),
        UnitEselon2(eselon1=ekodig, code="12", name="Direktorat Pos dan Penyiaran"),
    ])
    db_session.commit()
    monkeypatch.setattr(users_api, "_get_redis", lambda: None)
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[rbac.get_current_user] = lambda: admin
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(rbac.get_current_user, None)


def create_satker(client, e1, e2, **extra):
    return client.post(f"{API}/users", json={
        "username": f"satker{uuid4().hex[:8]}", "password": "safe-password", "role": "satker",
        "unit_eselon1_code": e1, "unit_eselon2_code": e2, **extra,
    })


@pytest.mark.parametrize("e1, e2, names", [
    ("01", "12", ("Sekretariat Jenderal", "Sekretariat Dewan Pers")),
    ("11", "12", ("Ditjen Ekosistem Digital", "Direktorat Pos dan Penyiaran")),  # kode Eselon II sama, unit lain
])
def test_unit_pair_from_the_list_is_accepted_with_names_from_the_list(client, e1, e2, names):
    response = create_satker(client, e1, e2, unit_eselon2_name="nama ketikan diabaikan")

    assert response.status_code == 201, response.text
    assert (response.json()["unit_eselon1_name"], response.json()["unit_eselon2_name"]) == names


@pytest.mark.parametrize("e1, e2", [("01", "30"), ("99", "12")])
def test_unit_pair_not_in_the_list_is_rejected(client, e1, e2):
    response = create_satker(client, e1, e2)

    assert response.status_code == 422
    assert "tidak ditemukan di daftar satuan kerja" in response.json()["detail"]
