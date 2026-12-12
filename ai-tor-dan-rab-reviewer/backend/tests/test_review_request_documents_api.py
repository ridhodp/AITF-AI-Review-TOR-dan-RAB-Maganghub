"""GET /review-requests/{id}, /documents/{kind}, /versions (task 8.7, kontrak §3.4.2)."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import review_requests as review_api
from app.core.database import get_db
from app.core.rbac import get_current_user
from app.models.review_request import ProposalCategory, ReviewRequestStatus
from app.models.user import UserRole
from app.services.file_storage import get_file_storage_service
from tests.paths import API

T0 = datetime(2026, 11, 1, tzinfo=timezone.utc)


def make_request(satker_id, version=1, parent=None, minutes=0, tor_filename="tor.pdf"):
    rid = uuid4()
    record = SimpleNamespace(
        id=rid, satker_id=satker_id, master_ro_row_id=uuid4(), fiscal_year=2026,
        title=f"Versi {version}", description="d", proposal_category=ProposalCategory.K1,
        hierarchy_snapshot={}, status=ReviewRequestStatus.MENUNGGU_REVIEW,
        tor_filename=tor_filename, tor_size_bytes=10, tor_sha256="a" * 64, tor_storage_key=f"tor_rab/{rid}_tor.pdf",
        rab_filename="rab.pdf", rab_size_bytes=10, rab_sha256="b" * 64, rab_storage_key=f"tor_rab/{rid}_rab.pdf",
        version_number=version, extraction_path=None, verified_without_ai=False, resubmission_count=0,
        parent_request_id=parent.id if parent else None, resubmissions=[],
        submitted_at=T0 + timedelta(minutes=minutes), updated_at=T0,
    )
    if parent:
        parent.resubmissions.append(record)
    return record


class FakeDB:
    def __init__(self, *records):
        self.records = {r.id: r for r in records}

    def get(self, model, key):
        return self.records.get(key)


class FakeStorage:
    def __init__(self, files):
        self.files = files
        self.requested = []

    def get_file(self, key):
        self.requested.append(key)
        if key not in self.files:
            raise FileNotFoundError(key)
        return self.files[key]


OWNER_ID = uuid4()


@pytest.fixture
def setup():
    v1 = make_request(OWNER_ID, 1)
    v2 = make_request(OWNER_ID, 2, parent=v1, minutes=10)
    v3 = make_request(OWNER_ID, 3, parent=v2, minutes=20)
    db = FakeDB(v1, v2, v3)
    storage = FakeStorage({
        v2.tor_storage_key: b"%PDF-TOR-v2",
        v2.rab_storage_key: b"%PDF-RAB-v2",
    })
    state = {"user": SimpleNamespace(id=OWNER_ID, role=UserRole.SATKER)}
    app = FastAPI()
    app.include_router(review_api.router, prefix=API)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: state["user"]
    app.dependency_overrides[get_file_storage_service] = lambda: storage

    def login_as(role, user_id=None):
        state["user"] = SimpleNamespace(id=user_id or uuid4(), role=role)

    return TestClient(app), (v1, v2, v3), storage, login_as


# --- documents ---------------------------------------------------------------

@pytest.mark.parametrize("kind, body", [("tor", b"%PDF-TOR-v2"), ("rab", b"%PDF-RAB-v2")])
def test_owner_downloads_pdf_without_storage_path(setup, kind, body):
    client, (_, v2, _), _, _ = setup

    response = client.get(f"{API}/review-requests/{v2.id}/documents/{kind}")

    assert response.status_code == 200
    assert response.content == body
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert f"{kind}.pdf" in response.headers["content-disposition"]
    assert "tor_rab/" not in response.headers["content-disposition"]


def test_rocan_can_download_any_request(setup):
    client, (_, v2, _), _, login_as = setup
    login_as(UserRole.ROCAN)

    assert client.get(f"{API}/review-requests/{v2.id}/documents/tor").status_code == 200


def test_other_satker_gets_404_and_storage_is_not_touched(setup):
    client, (_, v2, _), storage, login_as = setup
    login_as(UserRole.SATKER)

    response = client.get(f"{API}/review-requests/{v2.id}/documents/tor")

    assert response.status_code == 404
    assert storage.requested == []


def test_super_admin_gets_403_whether_or_not_the_id_exists(setup):
    client, (_, v2, _), _, login_as = setup
    login_as(UserRole.SUPER_ADMIN)

    assert client.get(f"{API}/review-requests/{v2.id}/documents/tor").status_code == 403
    assert client.get(f"{API}/review-requests/{uuid4()}/documents/tor").status_code == 403


def test_unknown_kind_returns_422(setup):
    client, (_, v2, _), storage, _ = setup

    response = client.get(f"{API}/review-requests/{v2.id}/documents/lampiran")

    assert response.status_code == 422
    assert storage.requested == []


def test_missing_file_in_storage_returns_404(setup):
    client, (v1, _, _), _, _ = setup  # v1 tidak punya file di FakeStorage

    response = client.get(f"{API}/review-requests/{v1.id}/documents/tor")

    assert response.status_code == 404
    assert response.json()["detail"] == "File dokumen tidak tersedia"


def test_non_ascii_and_quoted_filename_is_encoded_safely():
    header = review_api._content_disposition('TOR "Final" Komunikasi – 2026.pdf')

    assert header.startswith('inline; filename="TOR _Final_ Komunikasi _ 2026.pdf"')
    assert "filename*=UTF-8''TOR%20%22Final%22%20Komunikasi%20%E2%80%93%202026.pdf" in header
    assert "\n" not in header and "\r" not in header


# --- versions ----------------------------------------------------------------

@pytest.mark.parametrize("start", [0, 1, 2])
def test_versions_returns_whole_chain_from_any_version(setup, start):
    client, versions, _, _ = setup

    response = client.get(f"{API}/review-requests/{versions[start].id}/versions")

    assert response.status_code == 200
    assert [v["version_number"] for v in response.json()] == [1, 2, 3]
    assert all("storage_key" not in key for v in response.json() for key in v)


def test_versions_includes_branches_when_a_version_was_resubmitted_twice(setup):
    client, (v1, v2, v3), _, _ = setup
    duplicate_v3 = make_request(OWNER_ID, 3, parent=v2, minutes=25)
    client.app.dependency_overrides[get_db] = lambda: FakeDB(v1, v2, v3, duplicate_v3)

    response = client.get(f"{API}/review-requests/{v1.id}/versions")

    ids = [v["id"] for v in response.json()]
    assert ids == [str(v1.id), str(v2.id), str(v3.id), str(duplicate_v3.id)]


def test_versions_of_other_satker_returns_404(setup):
    client, (v1, _, _), _, login_as = setup
    login_as(UserRole.SATKER)

    assert client.get(f"{API}/review-requests/{v1.id}/versions").status_code == 404


# --- GET /{id} tetap memakai aturan yang sama ----------------------------------

def test_get_detail_rules_unchanged_for_owner_rocan_and_other_satker(setup):
    client, (v1, _, _), _, login_as = setup
    assert client.get(f"{API}/review-requests/{v1.id}").status_code == 200
    login_as(UserRole.ROCAN)
    assert client.get(f"{API}/review-requests/{v1.id}").status_code == 200
    login_as(UserRole.SATKER)
    assert client.get(f"{API}/review-requests/{v1.id}").status_code == 404
