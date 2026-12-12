"""Unit kerja dan satuan kerja yang dikelola ROCAN, ke PostgreSQL sungguhan."""
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.rbac import get_current_user
from app.main import app
from app.models.master_ro import MasterRORow
from app.models.user import User, UserRole
from tests.paths import API

pytestmark = pytest.mark.integration

URL = f"{API}/units"


def ro_row(year, e1, e1_name, e2, e2_name, active, ro):
    return MasterRORow(
        fiscal_year=year, is_active=active, program_code="P", program_name="P", activity_code="A", activity_name="A",
        kro_code="K", kro_name="K", ro_code=ro, ro_name="R", unit_eselon1_code=e1, unit_eselon1_name=e1_name,
        unit_eselon2_code=e2, unit_eselon2_name=e2_name,
    )

@pytest.fixture
def client(db_session):
    rocan = User(username=f"R{uuid4().hex[:12]}", hashed_password="x", role=UserRole.ROCAN)
    db_session.add(rocan)
    db_session.commit()
    state = {"user": rocan}
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_user] = lambda: state["user"]
    http = TestClient(app)

    def as_(role=None):
        state["user"] = rocan if role is None else SimpleNamespace(id=uuid4(), role=role)
        return http

    try:
        yield as_
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)


def add_e1(client, code, name):
    response = client().post(f"{URL}/eselon1", json={"code": code, "name": name})
    assert response.status_code == 201, response.text
    return response.json()


def add_e2(client, parent, code, name):
    response = client().post(f"{URL}/eselon2", json={"eselon1_id": parent["id"], "code": code, "name": name})
    assert response.status_code == 201, response.text
    return response.json()


def test_list_nests_satuan_kerja_under_unit_kerja_sorted_by_code(client):
    ekodig = add_e1(client, "11", "Ditjen Ekosistem Digital")
    setjen = add_e1(client, " 01 ", " Sekretariat Jenderal ")
    add_e2(client, setjen, "13", "Biro Umum")
    add_e2(client, setjen, "12", "Sekretariat Dewan Pers")
    add_e2(client, ekodig, "12", "Direktorat Pos dan Penyiaran")  # kode sama, unit kerja lain

    units = client(UserRole.SUPER_ADMIN).get(URL).json()

    assert [(u["code"], u["name"], [e2["code"] for e2 in u["eselon2"]]) for u in units] == [
        ("01", "Sekretariat Jenderal", ["12", "13"]),
        ("11", "Ditjen Ekosistem Digital", ["12"]),
    ]


def test_duplicate_codes_are_409(client):
    setjen = add_e1(client, "01", "Sekretariat Jenderal")
    add_e2(client, setjen, "12", "Sekretariat Dewan Pers")

    assert client().post(f"{URL}/eselon1", json={"code": "01", "name": "Lain"}).status_code == 409
    duplicate = client().post(f"{URL}/eselon2", json={"eselon1_id": setjen["id"], "code": "12", "name": "Lain"})
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == "Kode satuan kerja ini sudah dipakai di unit kerja tersebut"


def test_unit_codes_keep_leading_zeroes_and_reject_invalid_formats(client):
    assert client().post(f"{URL}/eselon1", json={"code": "A1", "name": "Unit uji"}).status_code == 422
    e1 = add_e1(client, "01", "Sekretariat Jenderal")
    assert e1["code"] == "01"
    assert add_e2(client, e1, "01.02", "Satuan kerja uji")["code"] == "01.02"
    assert client().post(f"{URL}/eselon2", json={"eselon1_id": e1["id"], "code": "01-03", "name": "Unit uji"}).status_code == 422


def test_unknown_unit_or_parent_is_404(client):
    setjen = add_e1(client, "01", "Sekretariat Jenderal")

    assert client().put(f"{URL}/eselon1/{uuid4()}", json={"code": "02", "name": "X"}).status_code == 404
    assert client().post(f"{URL}/eselon2", json={"eselon1_id": str(uuid4()), "code": "12", "name": "X"}).status_code == 404
    assert client().put(f"{URL}/eselon2/{uuid4()}", json={"eselon1_id": setjen["id"], "code": "12", "name": "X"}).status_code == 404


def _satker(db_session, e1, e1_name, e2, e2_name):
    user = User(username=f"S{uuid4().hex[:12]}", hashed_password="x", role=UserRole.SATKER,
                unit_eselon1_code=e1, unit_eselon1_name=e1_name, unit_eselon2_code=e2, unit_eselon2_name=e2_name)
    db_session.add(user)
    db_session.commit()
    return user


def _units(obj):
    return (obj.unit_eselon1_code, obj.unit_eselon1_name, obj.unit_eselon2_code, obj.unit_eselon2_name)


def test_editing_unit_kerja_updates_satker_accounts_and_master_ro_rows(client, db_session):
    setjen = add_e1(client, "01", "Sekretariat Jenderal")
    add_e2(client, setjen, "12", "Sekretariat Dewan Pers")
    ekodig = add_e1(client, "11", "Ditjen Ekosistem Digital")
    add_e2(client, ekodig, "12", "Direktorat Pos dan Penyiaran")
    satker = _satker(db_session, "01", "Sekretariat Jenderal", "12", "Sekretariat Dewan Pers")
    other = _satker(db_session, "11", "Ditjen Ekosistem Digital", "12", "Direktorat Pos dan Penyiaran")
    row = ro_row(2027, "01", "Sekretariat Jenderal", "12", "Sekretariat Dewan Pers", True, "001")
    db_session.add(row)
    db_session.commit()

    response = client().put(f"{URL}/eselon1/{setjen['id']}", json={"code": "02", "name": "Setjen"})

    assert response.status_code == 200, response.text
    db_session.expire_all()
    assert _units(satker) == _units(row) == ("02", "Setjen", "12", "Sekretariat Dewan Pers")
    assert _units(other) == ("11", "Ditjen Ekosistem Digital", "12", "Direktorat Pos dan Penyiaran")


def test_editing_satuan_kerja_updates_only_that_pair_even_when_moved_to_another_unit_kerja(client, db_session):
    setjen = add_e1(client, "01", "Sekretariat Jenderal")
    pers = add_e2(client, setjen, "12", "Sekretariat Dewan Pers")
    ekodig = add_e1(client, "11", "Ditjen Ekosistem Digital")
    add_e2(client, ekodig, "12", "Direktorat Pos dan Penyiaran")
    satker = _satker(db_session, "01", "Sekretariat Jenderal", "12", "Sekretariat Dewan Pers")
    other = _satker(db_session, "11", "Ditjen Ekosistem Digital", "12", "Direktorat Pos dan Penyiaran")
    row = ro_row(2027, "01", "Sekretariat Jenderal", "12", "Sekretariat Dewan Pers", True, "001")
    db_session.add(row)
    db_session.commit()

    response = client().put(f"{URL}/eselon2/{pers['id']}", json={"eselon1_id": ekodig["id"], "code": "20", "name": "Dewan Pers"})

    assert response.status_code == 200, response.text
    assert response.json()["eselon1_id"] == ekodig["id"]
    db_session.expire_all()
    assert _units(satker) == _units(row) == ("11", "Ditjen Ekosistem Digital", "20", "Dewan Pers")
    assert _units(other) == ("11", "Ditjen Ekosistem Digital", "12", "Direktorat Pos dan Penyiaran")


def test_only_rocan_writes_and_satker_cannot_read(client):
    setjen = add_e1(client, "01", "Sekretariat Jenderal")
    admin = client(UserRole.SUPER_ADMIN)

    assert admin.post(f"{URL}/eselon1", json={"code": "02", "name": "X"}).status_code == 403
    assert admin.put(f"{URL}/eselon1/{setjen['id']}", json={"code": "02", "name": "X"}).status_code == 403
    assert admin.post(f"{URL}/eselon2", json={"eselon1_id": setjen["id"], "code": "12", "name": "X"}).status_code == 403
    assert client(UserRole.SATKER).get(URL).status_code == 403


def test_unused_units_are_deleted_but_a_unit_kerja_with_satuan_kerja_is_kept(client):
    setjen = add_e1(client, "01", "Sekretariat Jenderal")
    pers = add_e2(client, setjen, "12", "Sekretariat Dewan Pers")

    blocked = client().delete(f"{URL}/eselon1/{setjen['id']}")
    child = client().delete(f"{URL}/eselon2/{pers['id']}")
    parent = client().delete(f"{URL}/eselon1/{setjen['id']}")

    assert blocked.status_code == 409 and "masih punya satuan kerja" in blocked.json()["detail"]
    assert child.status_code == 204 and parent.status_code == 204
    assert client(UserRole.SUPER_ADMIN).get(URL).json() == []


def test_units_used_by_accounts_or_master_ro_cannot_be_deleted(client, db_session):
    setjen = add_e1(client, "01", "Sekretariat Jenderal")
    pers = add_e2(client, setjen, "12", "Sekretariat Dewan Pers")
    empty = add_e1(client, "02", "Tanpa satuan kerja")
    _satker(db_session, "01", "Sekretariat Jenderal", "12", "Sekretariat Dewan Pers")
    db_session.add(ro_row(2027, "02", "Tanpa satuan kerja", "99", "Lama", True, "001"))
    db_session.commit()

    by_account = client().delete(f"{URL}/eselon2/{pers['id']}")
    by_master_ro = client().delete(f"{URL}/eselon1/{empty['id']}")

    assert by_account.status_code == by_master_ro.status_code == 409
    assert "dipakai" in by_account.json()["detail"] and "dipakai" in by_master_ro.json()["detail"]
    assert len(client(UserRole.SUPER_ADMIN).get(URL).json()) == 2


def test_deleting_an_unknown_unit_is_404_and_only_rocan_may_delete(client):
    setjen = add_e1(client, "01", "Sekretariat Jenderal")

    assert client().delete(f"{URL}/eselon1/{uuid4()}").status_code == 404
    assert client().delete(f"{URL}/eselon2/{uuid4()}").status_code == 404
    assert client(UserRole.SUPER_ADMIN).delete(f"{URL}/eselon1/{setjen['id']}").status_code == 403
    assert client(UserRole.SATKER).delete(f"{URL}/eselon2/{uuid4()}").status_code == 403
