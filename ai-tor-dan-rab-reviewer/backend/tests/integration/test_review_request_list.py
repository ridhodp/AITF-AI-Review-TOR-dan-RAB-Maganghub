"""GET /review-requests: filter, paginasi, dan X-Total-Count ke PostgreSQL sungguhan."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.rbac import get_current_user
from app.main import app
from app.models.master_ro import MasterRORow
from app.models.review_request import ProposalCategory, ReviewRequest, ReviewRequestStatus
from app.models.user import User, UserRole
from tests.paths import API

pytestmark = pytest.mark.integration

URL = f"{API}/review-requests"
WIB = timezone(timedelta(hours=7))
BASE_TIME = datetime(2026, 11, 10, 9, 0, tzinfo=WIB)


@pytest.fixture
def world(db_session):
    def user(role):
        u = User(username=f"U{uuid4().hex[:12]}", hashed_password="x", role=role)
        db_session.add(u)
        return u

    rocan, satker_a, satker_b = user(UserRole.ROCAN), user(UserRole.SATKER), user(UserRole.SATKER)
    db_session.flush()
    ro_row = MasterRORow(
        fiscal_year=2026, is_active=True, program_code="P", program_name="P", activity_code="A",
        activity_name="A", kro_code="K", kro_name="K", ro_code="R", ro_name="R", unit_eselon1_code="E1",
        unit_eselon1_name="E1", unit_eselon2_code="E2", unit_eselon2_name="E2",
    )
    db_session.add(ro_row)
    db_session.flush()

    def request(owner, *, at=BASE_TIME, program="059.GH", activity="4511", kro="PBM", ro="001",
                category=ProposalCategory.K1, status=ReviewRequestStatus.MENUNGGU_REVIEW, year=2026, title="TOR", names=None):
        r = ReviewRequest(
            satker_id=owner.id, master_ro_row_id=ro_row.id, fiscal_year=year, title=title, description="d",
            proposal_category=category, status=status, submitted_at=at,
            hierarchy_snapshot={"program_code": program, "activity_code": activity, "kro_code": kro, "ro_code": ro, **(names or {})},
            tor_storage_key="t", tor_sha256="a" * 64, tor_filename="t.pdf", tor_size_bytes=1,
            rab_storage_key="r", rab_sha256="b" * 64, rab_filename="r.pdf", rab_size_bytes=1,
        )
        db_session.add(r)
        db_session.flush()
        return r

    return SimpleNamespace(rocan=rocan, a=satker_a, b=satker_b, request=request)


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


def ids(response):
    assert response.status_code == 200, response.text
    return [item["id"] for item in response.json()]


# --- akses -----------------------------------------------------------------------

def test_satker_sees_only_own_requests_and_total_counts_only_those(client, world):
    mine = world.request(world.a)
    world.request(world.b)

    response = client(world.a).get(URL)

    assert ids(response) == [str(mine.id)]
    assert response.headers["X-Total-Count"] == "1"


def test_rocan_sees_all_and_other_roles_get_403(client, world):
    world.request(world.a)
    world.request(world.b)

    assert client(world.rocan).get(URL).headers["X-Total-Count"] == "2"
    admin = SimpleNamespace(id=uuid4(), role=UserRole.SUPER_ADMIN)
    assert client(admin).get(URL).status_code == 403


# --- paginasi --------------------------------------------------------------------

def test_default_limit_is_50_and_total_reports_everything(client, world):
    for i in range(55):
        world.request(world.a, at=BASE_TIME + timedelta(minutes=i))

    response = client(world.rocan).get(URL)

    assert len(response.json()) == 50
    assert response.headers["X-Total-Count"] == "55"
    assert response.json()[0]["submitted_at"] > response.json()[-1]["submitted_at"]  # terbaru dulu


def test_paging_with_identical_timestamps_neither_repeats_nor_skips_rows(client, world):
    created = {str(world.request(world.a, at=BASE_TIME).id) for _ in range(7)}

    seen = []
    for offset in range(0, 8, 3):
        page = client(world.rocan).get(URL, params={"limit": 3, "offset": offset})
        assert page.headers["X-Total-Count"] == "7"
        seen += ids(page)

    assert len(seen) == len(set(seen)) == 7
    assert set(seen) == created


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 201}, {"offset": -1}])
def test_invalid_pagination_returns_422(client, world, params):
    assert client(world.rocan).get(URL, params=params).status_code == 422


def test_offset_past_the_end_returns_empty_page_with_total(client, world):
    world.request(world.a)

    response = client(world.rocan).get(URL, params={"offset": 10})

    assert response.json() == []
    assert response.headers["X-Total-Count"] == "1"


# --- filter ----------------------------------------------------------------------

def test_hierarchy_filters_use_the_snapshot_and_combine(client, world):
    match = world.request(world.a, program="059.GH", activity="4511", kro="PBM", ro="002")
    world.request(world.a, program="059.GH", activity="4520", kro="PBM", ro="002")  # kegiatan lain
    world.request(world.a, program="060.AB", activity="4511", kro="PBM", ro="002")  # program lain

    response = client(world.rocan).get(URL, params={"program_code": "059.GH", "activity_code": "4511", "kro_code": "PBM", "ro_code": "002"})

    assert ids(response) == [str(match.id)]
    assert response.headers["X-Total-Count"] == "1"


@pytest.mark.parametrize("q", ["literasi", "LITERASI digital", "layanan humas", "Kehumasan", "002", "dewan  pers"])
def test_search_finds_the_title_ro_code_or_name_and_unit_name(client, world, q):
    names = {"ro_name": "Layanan Humas", "unit_eselon1_name": "Sekretariat Jenderal", "unit_eselon2_name": "Sekretariat Dewan Pers"}
    match = world.request(world.a, title="Literasi Digital Kehumasan", ro="002", names=names)
    world.request(world.a, title="Pengadaan BMN", ro="001", names={"ro_name": "Layanan BMN", "unit_eselon2_name": "Biro Umum"})

    response = client(world.rocan).get(URL, params={"q": q})

    assert ids(response) == [str(match.id)] and response.headers["X-Total-Count"] == "1"


def test_search_reads_percent_and_underscore_literally_and_combines_with_other_filters(client, world):
    literal = world.request(world.a, title="Capaian 100% target_kinerja", year=2027)
    world.request(world.a, title="Capaian 1000 target_kinerja", year=2027)  # "%" bukan pola
    world.request(world.a, title="Capaian 100% target kinerja", year=2027)  # "_" bukan pola
    world.request(world.a, title="Capaian 100% target_kinerja", year=2026)

    response = client(world.rocan).get(URL, params={"q": "100% target_", "fiscal_year": 2027})

    assert ids(response) == [str(literal.id)]
    assert len(ids(client(world.rocan).get(URL, params={"q": "   "}))) == 4  # hanya spasi = tanpa pencarian


def test_category_status_and_year_filters(client, world):
    target = world.request(world.a, category=ProposalCategory.K3, status=ReviewRequestStatus.SIAP_DIVERIFIKASI, year=2027)
    world.request(world.a, category=ProposalCategory.K3, status=ReviewRequestStatus.SIAP_DIVERIFIKASI, year=2026)
    world.request(world.a, category=ProposalCategory.K1, status=ReviewRequestStatus.SIAP_DIVERIFIKASI, year=2027)
    world.request(world.a, category=ProposalCategory.K3, status=ReviewRequestStatus.GAGAL, year=2027)

    response = client(world.rocan).get(URL, params={"proposal_category": "K3", "status": "siap_diverifikasi", "fiscal_year": 2027})

    assert ids(response) == [str(target.id)]


def test_date_range_is_inclusive_whole_days_in_wib(client, world):
    late_30th = world.request(world.a, at=datetime(2026, 11, 30, 23, 30, tzinfo=WIB))   # 16:30 UTC tgl 30
    early_1st = world.request(world.a, at=datetime(2026, 12, 1, 0, 30, tzinfo=WIB))     # 17:30 UTC tgl 30
    first_29th = world.request(world.a, at=datetime(2026, 11, 29, 0, 0, tzinfo=WIB))

    november = client(world.rocan).get(URL, params={"submitted_from": "2026-11-30", "submitted_to": "2026-11-30"})
    december = client(world.rocan).get(URL, params={"submitted_from": "2026-12-01"})
    until_29 = client(world.rocan).get(URL, params={"submitted_to": "2026-11-29"})

    assert ids(november) == [str(late_30th.id)]
    assert ids(december) == [str(early_1st.id)]
    assert ids(until_29) == [str(first_29th.id)]


def test_from_after_to_returns_422(client, world):
    response = client(world.rocan).get(URL, params={"submitted_from": "2026-12-02", "submitted_to": "2026-12-01"})

    assert response.status_code == 422
    assert "submitted_from" in response.json()["detail"]


def test_unknown_category_returns_422(client, world):
    assert client(world.rocan).get(URL, params={"proposal_category": "K9"}).status_code == 422


# --- versi -----------------------------------------------------------------------
def test_only_the_newest_version_of_each_proposal_is_listed(client, world):
    first = world.request(world.a, at=BASE_TIME, status=ReviewRequestStatus.SELESAI_REVISI)
    second = world.request(world.a, at=BASE_TIME + timedelta(days=1), status=ReviewRequestStatus.SELESAI_REVISI)
    second.parent_request_id, second.version_number = first.id, 2
    newest = world.request(world.a, at=BASE_TIME + timedelta(days=2), status=ReviewRequestStatus.MENUNGGU_REVIEW)
    newest.parent_request_id, newest.version_number = second.id, 3
    other = world.request(world.a, at=BASE_TIME)

    response = client(world.a).get(URL)
    assert ids(response) == [str(newest.id), str(other.id)]
    assert response.headers["X-Total-Count"] == "2"
    # Filter berlaku pada versi terbaru: versi lama yang berstatus "perlu revisi" tidak ikut muncul.
    assert ids(client(world.rocan).get(URL, params={"status": "selesai_revisi"})) == []
