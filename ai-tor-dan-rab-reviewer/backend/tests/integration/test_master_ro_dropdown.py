"""Dropdown Master RO ke PostgreSQL sungguhan (kontrak §3.3.2).

Data uji meniru temuan RENJA 2026: kode Eselon II "12" dipakai dua unit berbeda
(Sekretariat Dewan Pers di Eselon I "01", Direktorat Pos dan Penyiaran di "11"),
dan kode KRO yang sama muncul di dua kegiatan berbeda.
"""
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.rbac import get_current_user
from app.main import app
from app.models.master_ro import MasterRORow
from app.models.user import UserRole
from tests.paths import API

pytestmark = pytest.mark.integration

URL = f"{API}/master-data"
DEWAN_PERS = ("01", "Sekretariat Jenderal", "12", "Sekretariat Dewan Pers")
POS_PENYIARAN = ("11", "Ditjen Ekosistem Digital", "12", "Direktorat Pos dan Penyiaran")


def row(year, unit, program, activity, kro, ro, active=True):
    e1, e1_name, e2, e2_name = unit
    return MasterRORow(
        fiscal_year=year, is_active=active,
        program_code=program, program_name=f"Program {program}",
        activity_code=activity, activity_name=f"Kegiatan {activity}",
        kro_code=kro, kro_name=f"KRO {kro} di {activity}",
        ro_code=ro, ro_name=f"RO {ro}",
        unit_eselon1_code=e1, unit_eselon1_name=e1_name,
        unit_eselon2_code=e2, unit_eselon2_name=e2_name,
    )


@pytest.fixture
def data(db_session):
    db_session.add_all([
        row(2026, DEWAN_PERS, "059.GH", "4511", "PBM", "002"),
        row(2026, DEWAN_PERS, "059.GH", "4511", "PBM", "001"),
        row(2026, POS_PENYIARAN, "059.GH", "4520", "PBM", "001"),  # KRO sama, kegiatan lain
        row(2026, POS_PENYIARAN, "060.AB", "4600", "QDC", "001"),
        row(2026, DEWAN_PERS, "099.ZZ", "4999", "XYZ", "001", active=False),  # tersembunyi
        row(2027, DEWAN_PERS, "888.NEW", "1", "A", "001", active=False),        # tahun belum diterbitkan
    ])
    db_session.flush()
    return SimpleNamespace()


@pytest.fixture
def client(db_session):
    state = {}
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_user] = lambda: state["user"]

    def as_(role, unit=None, **overrides):
        e1, _, e2, _ = unit or (None, None, None, None)
        state["user"] = SimpleNamespace(id=uuid4(), role=role, unit_eselon1_code=e1, unit_eselon2_code=e2)
        vars(state["user"]).update(overrides)
        return http

    http = TestClient(app)
    try:
        yield as_
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)


def codes(response):
    assert response.status_code == 200, response.text
    return [item["code"] for item in response.json()]


# --- fiscal-years ---------------------------------------------------------------

@pytest.mark.parametrize("role", [UserRole.SATKER, UserRole.ROCAN, UserRole.SUPER_ADMIN])
def test_fiscal_years_lists_only_years_with_active_rows(client, data, role):
    body = client(role, DEWAN_PERS).get(f"{URL}/fiscal-years").json()

    assert [(item["fiscal_year"], item["active_row_count"]) for item in body] == [(2026, 4)]


# --- 404 / 422 / 403 ------------------------------------------------------------

def test_year_without_active_rows_returns_indonesian_404(client, data):
    response = client(UserRole.ROCAN).get(f"{URL}/programs", params={"fiscal_year": 2027})

    assert response.status_code == 404
    assert response.json()["detail"] == "Tahun anggaran ini belum memiliki Master RO aktif"


@pytest.mark.parametrize("missing", ["unit_eselon1_code", "unit_eselon2_code"])
def test_satker_without_unit_gets_422(client, data, missing):
    response = client(UserRole.SATKER, DEWAN_PERS, **{missing: None}).get(f"{URL}/programs", params={"fiscal_year": 2026})

    assert response.status_code == 422
    assert "Unit Eselon I/II" in response.json()["detail"]


@pytest.mark.parametrize("path", ["programs", "activities", "kros", "ros"])
def test_super_admin_cannot_use_submission_dropdowns(client, data, path):
    params = {"fiscal_year": 2026, "program_code": "059.GH", "activity_code": "4511", "kro_code": "PBM"}

    assert client(UserRole.SUPER_ADMIN).get(f"{URL}/{path}", params=params).status_code == 403


def test_missing_parent_code_is_422(client, data):
    assert client(UserRole.ROCAN).get(f"{URL}/activities", params={"fiscal_year": 2026}).status_code == 422


# --- cascading untuk Satker: unit = pasangan Eselon I + II ---------------------

def test_satker_only_sees_own_unit_even_when_eselon2_code_is_shared(client, data):
    dewan = client(UserRole.SATKER, DEWAN_PERS)
    assert codes(dewan.get(f"{URL}/programs", params={"fiscal_year": 2026})) == ["059.GH"]
    assert codes(dewan.get(f"{URL}/activities", params={"fiscal_year": 2026, "program_code": "059.GH"})) == ["4511"]

    pos = client(UserRole.SATKER, POS_PENYIARAN)
    assert codes(pos.get(f"{URL}/programs", params={"fiscal_year": 2026})) == ["059.GH", "060.AB"]
    assert codes(pos.get(f"{URL}/activities", params={"fiscal_year": 2026, "program_code": "059.GH"})) == ["4520"]


def test_satker_query_unit_filter_cannot_widen_access(client, data):
    response = client(UserRole.SATKER, DEWAN_PERS).get(
        f"{URL}/programs", params={"fiscal_year": 2026, "unit_eselon1_code": "11", "unit_eselon2_code": "12"},
    )

    assert codes(response) == ["059.GH"]


def test_ros_return_full_rows_in_code_order(client, data):
    params = {"fiscal_year": 2026, "program_code": "059.GH", "activity_code": "4511", "kro_code": "PBM"}

    body = client(UserRole.SATKER, DEWAN_PERS).get(f"{URL}/ros", params=params).json()

    assert [r["ro"]["code"] for r in body] == ["001", "002"]
    first = body[0]
    assert first["fiscal_year"] == 2026 and "dataset_id" not in first
    assert first["unit_eselon1"] == {"code": "01", "name": "Sekretariat Jenderal"}
    assert first["kro"] == {"code": "PBM", "name": "KRO PBM di 4511"}


# --- cascading untuk ROCAN ------------------------------------------------------

def test_rocan_sees_all_units_and_inactive_rows_are_hidden(client, data):
    assert codes(client(UserRole.ROCAN).get(f"{URL}/programs", params={"fiscal_year": 2026})) == ["059.GH", "060.AB"]


def test_kro_code_is_scoped_by_its_parents(client, data):
    rocan = client(UserRole.ROCAN)
    a = rocan.get(f"{URL}/kros", params={"fiscal_year": 2026, "program_code": "059.GH", "activity_code": "4511"}).json()
    b = rocan.get(f"{URL}/kros", params={"fiscal_year": 2026, "program_code": "059.GH", "activity_code": "4520"}).json()

    assert a == [{"code": "PBM", "name": "KRO PBM di 4511"}]
    assert b == [{"code": "PBM", "name": "KRO PBM di 4520"}]


def test_rocan_can_filter_by_unit_pair(client, data):
    response = client(UserRole.ROCAN).get(
        f"{URL}/programs", params={"fiscal_year": 2026, "unit_eselon1_code": "01", "unit_eselon2_code": "12"},
    )

    assert codes(response) == ["059.GH"]


def test_unknown_parent_code_returns_empty_list(client, data):
    response = client(UserRole.ROCAN).get(f"{URL}/activities", params={"fiscal_year": 2026, "program_code": "TIDAK.ADA"})

    assert response.status_code == 200
    assert response.json() == []
