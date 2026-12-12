"""GET /dashboard: ringkasan satu tahun anggaran, ke PostgreSQL sungguhan."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.rbac import get_current_user
from app.main import app
from app.models.category import Category
from app.models.master_ro import MasterRORow
from app.models.reference_document import ReferenceDocument, ReferenceDocumentStatus
from app.models.review_request import ProposalCategory, ReviewRequest, ReviewRequestStatus as S
from app.models.unit import UnitEselon1, UnitEselon2
from app.models.user import User, UserRole
from app.services import dashboard_service
from tests.paths import API

pytestmark = pytest.mark.integration

URL = f"{API}/dashboard"
WIB = timezone(timedelta(hours=7))
BASE_TIME = datetime(2026, 11, 10, 9, 0, tzinfo=WIB)
UNIT = ("E1", "Ditjen", "12", "Direktorat")


def ro_row(year, active):
    return MasterRORow(
        fiscal_year=year, is_active=active, program_code="P", program_name="P", activity_code="A",
        activity_name="A", kro_code="K", kro_name="K", ro_code=uuid4().hex[:6], ro_name="R", unit_eselon1_code="E1",
        unit_eselon1_name="Ditjen", unit_eselon2_code="12", unit_eselon2_name="Direktorat",
    )


@pytest.fixture
def world(db_session):
    def user(role):
        u = User(username=f"U{uuid4().hex[:12]}", hashed_password="x", role=role)
        db_session.add(u)
        return u

    rocan, satker, other_satker = user(UserRole.ROCAN), user(UserRole.SATKER), user(UserRole.SATKER)
    rows = [ro_row(2027, True), ro_row(2027, True), ro_row(2027, False), ro_row(2026, True)]
    db_session.add_all(rows)
    db_session.flush()

    def request(*, owner=satker, status=S.MENUNGGU_REVIEW, at=BASE_TIME, year=2027, parent=None, unit=UNIT):
        e1, e1_name, e2, e2_name = unit
        r = ReviewRequest(
            satker_id=owner.id, master_ro_row_id=rows[0].id, fiscal_year=year, title="TOR", description="d",
            proposal_category=ProposalCategory.K1, status=status, submitted_at=at,
            parent_request_id=parent.id if parent else None, version_number=parent.version_number + 1 if parent else 1,
            hierarchy_snapshot={"unit_eselon1_code": e1, "unit_eselon1_name": e1_name,
                                "unit_eselon2_code": e2, "unit_eselon2_name": e2_name},
            tor_storage_key="t", tor_sha256="a" * 64, tor_filename="t.pdf", tor_size_bytes=1,
            rab_storage_key="r", rab_sha256="b" * 64, rab_filename="r.pdf", rab_size_bytes=1,
        )
        db_session.add(r)
        db_session.flush()
        return r

    return SimpleNamespace(rocan=rocan, satker=satker, other_satker=other_satker, request=request)


@pytest.fixture
def client(db_session):
    state = {}
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_user] = lambda: state["user"]
    http = TestClient(app)

    def as_(user):
        state["user"] = user
        return http

    try:
        yield as_
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)


def dashboard(client, user, year=2027):
    response = client(user).get(URL, params={"fiscal_year": year})
    assert response.status_code == 200, response.text
    return response.json()


def test_counts_the_latest_version_of_each_proposal_by_final_status(world, client):
    first = world.request(status=S.SELESAI_REVISI)
    world.request(status=S.SELESAI_DISETUJUI, parent=first)
    world.request(status=S.SIAP_DIVERIFIKASI)
    world.request(status=S.SELESAI_REVISI)
    world.request(status=S.GAGAL)
    world.request(status=S.MENUNGGU_REVIEW, year=2026)

    body = dashboard(client, world.rocan)

    assert body["fiscal_year"] == 2027
    assert body["requests"] == {"total": 4, "menunggu_verifikasi": 1, "lolos": 1, "tidak_lolos": 1, "dalam_proses": 2}


def test_without_a_year_every_fiscal_year_is_counted(world, client):
    world.request(status=S.SIAP_DIVERIFIKASI)
    world.request(status=S.MENUNGGU_REVIEW, year=2026)

    response = client(world.rocan).get(URL)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["fiscal_year"] is None
    assert body["requests"]["total"] == 2 and sum(day["count"] for day in body["daily"]) == 2


def test_units_group_by_snapshot_pair_and_show_the_current_name(world, client, db_session):
    parent = UnitEselon1(code="E1", name="Ditjen")
    db_session.add_all([parent, UnitEselon2(eselon1=parent, code="12", name="Direktorat Baru")])
    db_session.flush()
    world.request(unit=("E1", "Ditjen Lama", "12", "Direktorat Lama"), status=S.SELESAI_DISETUJUI)
    world.request(unit=("E1", "Ditjen Lama", "12", "Direktorat Lama"), status=S.SIAP_DIVERIFIKASI)
    world.request(unit=("E3", "Itjen", "12", "Inspektorat"), status=S.SELESAI_REVISI)  # kode Eselon II sama, Eselon I lain

    units = dashboard(client, world.rocan)["units"]

    assert [(u["unit_eselon1_code"], u["unit_eselon1_name"], u["unit_eselon2_code"], u["unit_eselon2_name"], u["total"])
            for u in units] == [("E1", "Ditjen", "12", "Direktorat Baru", 2), ("E3", "Itjen", "12", "Inspektorat", 1)]
    assert (units[0]["lolos"], units[0]["tidak_lolos"], units[0]["dalam_proses"]) == (1, 0, 1)
    assert (units[1]["lolos"], units[1]["tidak_lolos"], units[1]["dalam_proses"]) == (0, 1, 0)


def test_daily_counts_new_proposals_per_wib_day(world, client):
    first = world.request(at=datetime(2026, 11, 18, 23, 30, tzinfo=WIB), status=S.SELESAI_REVISI)
    world.request(at=datetime(2026, 11, 19, 0, 30, tzinfo=WIB))  # masih 18 Nov menurut UTC
    world.request(at=datetime(2026, 11, 20, 9, 0, tzinfo=WIB), parent=first)  # resubmisi: bukan pengajuan baru

    daily = dashboard(client, world.rocan)["daily"]

    assert daily == [{"date": "2026-11-18", "count": 1}, {"date": "2026-11-19", "count": 1}]


def test_master_data_counts(world, client, db_session, monkeypatch):
    db_session.get(Category, "K1").is_active = False
    for status in (ReferenceDocumentStatus.ACTIVE, ReferenceDocumentStatus.INACTIVE, ReferenceDocumentStatus.FAILED):
        db_session.add(ReferenceDocument(
            title="Dok", doc_type="pmk", filename="d.pdf", sha256=uuid4().hex * 2, storage_key="k",
            status=status, uploaded_by=world.rocan.id,
        ))
    db_session.flush()
    monkeypatch.setattr(dashboard_service, "items_view", lambda db: {"items": [{"enabled": True}, {}, {"enabled": False}]})

    body = dashboard(client, world.rocan)["master_data"]

    assert body == {
        "checklist": {"total": 3, "active": 2, "inactive": 1},
        "reference_documents": {"total": 3, "active": 1, "inactive": 1},
        "categories": {"total": 4, "active": 3, "inactive": 1},
        "master_ro": {"total": 3, "active": 2, "inactive": 1},
    }


def test_a_year_without_proposals_returns_zeros(world, client):
    body = dashboard(client, world.rocan, year=2030)

    assert body["requests"] == {"total": 0, "menunggu_verifikasi": 0, "lolos": 0, "tidak_lolos": 0, "dalam_proses": 0}
    assert body["units"] == [] and body["daily"] == []


def test_satker_sees_only_own_proposals_without_master_data_or_units(world, client):
    world.request(status=S.SELESAI_DISETUJUI)
    world.request(status=S.SIAP_DIVERIFIKASI, at=datetime(2026, 11, 12, 9, 0, tzinfo=WIB))
    world.request(owner=world.other_satker, status=S.SELESAI_REVISI)

    body = dashboard(client, world.satker)

    assert body["requests"] == {"total": 2, "menunggu_verifikasi": 1, "lolos": 1, "tidak_lolos": 0, "dalam_proses": 1}
    assert body["daily"] == [{"date": "2026-11-10", "count": 1}, {"date": "2026-11-12", "count": 1}]
    assert body["master_data"] is None and body["units"] is None


def test_only_rocan_and_satker_read_the_dashboard(world, client):
    admin = SimpleNamespace(id=uuid4(), role=UserRole.SUPER_ADMIN)

    assert client(admin).get(URL, params={"fiscal_year": 2027}).status_code == 403
    assert client(world.rocan).get(URL, params={"fiscal_year": 1999}).status_code == 422
