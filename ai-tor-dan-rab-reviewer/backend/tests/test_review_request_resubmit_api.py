"""Tests for bounded, monotonically-versioned Satker resubmission (PRD v2 schema)."""
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.review_requests import router
from app.core.database import get_db
from app.core.rbac import get_current_user
from app.models.review_request import ProposalCategory, ReviewRequestStatus
from app.models.user import UserRole
from app.services.file_storage import get_file_storage_service
from app.services.review_trigger import get_review_scheduler
from app.services import category_service
from tests.paths import API
from tests.review_fakes import FakeScheduler


@pytest.fixture(autouse=True)
def _no_category_catalog(monkeypatch):
    """DB tiruan di sini tidak punya tabel kategori; nomor+nama kategori dibekukan diuji di tes integrasi."""
    monkeypatch.setattr(category_service, "request_snapshot", lambda db: {})


class FakeDB:
    def __init__(self, *initial_objects):
        self.objects = {obj.id: obj for obj in initial_objects}
        self.added = []
        self.commits = 0

    def get(self, model_class, pk, **options):
        self.get_options = options
        return self.objects.get(pk)

    def add(self, value):
        self.added.append(value)
        # Meniru relationship ReviewRequest.resubmissions di DB sungguhan.
        parent = self.objects.get(getattr(value, "parent_request_id", None))
        if parent is not None:
            parent.resubmissions.append(value)

    def commit(self):
        self.commits += 1

    def refresh(self, value):
        if getattr(value, 'id', None) is None:
            value.id = uuid4()
        if getattr(value, 'submitted_at', None) is None:
            value.submitted_at = datetime.now(timezone.utc)
        if getattr(value, 'updated_at', None) is None:
            value.updated_at = datetime.now(timezone.utc)
        self.objects[value.id] = value

    def rollback(self):
        pass


class FakeStorage:
    def __init__(self):
        self.saved = []

    def save_file(self, file, subdirectory):
        key = f"{subdirectory}/{file.filename}"
        self.saved.append(key)
        return key

    def delete_file(self, path):
        pass


def _make_root(uid, status=ReviewRequestStatus.SELESAI_REVISI):
    return SimpleNamespace(
        id=uuid4(), satker_id=uid,
        master_ro_row_id=uuid4(), fiscal_year=2026,
        title="Program uji", description="Deskripsi",
        proposal_category=ProposalCategory.K1,
        hierarchy_snapshot={"ro_code": "001", "ro_name": "RO Test"},
        tor_storage_key="tor_rab/old-tor.pdf", tor_sha256="abc123",
        tor_filename="old-tor.pdf", tor_size_bytes=1024,
        rab_storage_key="tor_rab/old-rab.pdf", rab_sha256="def456",
        rab_filename="old-rab.pdf", rab_size_bytes=1024,
        status=status, version_number=1,
        parent_request_id=None, resubmission_count=0,
        extraction_path=None, verified_without_ai=False, resubmissions=[], revision_draft=None,
    )



@pytest.fixture
def setup_resubmission():
    uid = uuid4()
    root = _make_root(uid)
    db, storage, scheduler = FakeDB(root), FakeStorage(), FakeScheduler()
    user = SimpleNamespace(id=uid, role=UserRole.SATKER)
    app = FastAPI()
    app.include_router(router, prefix=API)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_file_storage_service] = lambda: storage
    app.dependency_overrides[get_review_scheduler] = lambda: scheduler
    return TestClient(app), db, root


VALID_FILES = {
    'tor_file': ('new-tor.pdf', b'%PDF-tor', 'application/pdf'),
    'rab_file': ('new-rab.pdf', b'%PDF-rab', 'application/pdf'),
}


def test_resubmit_creates_child_and_increments_version(setup_resubmission):
    client, db, root = setup_resubmission
    response = client.post(f'{API}/review-requests/{root.id}/resubmit', files=VALID_FILES)
    assert response.status_code == 201, response.text
    child = db.added[0]
    assert child.parent_request_id == root.id
    assert child.version_number == 2
    assert child.status == ReviewRequestStatus.MENUNGGU_REVIEW
    assert root.resubmission_count == 1


def test_resubmit_rejects_wrong_status(setup_resubmission):
    client, db, root = setup_resubmission
    root.status = ReviewRequestStatus.MENUNGGU_REVIEW
    response = client.post(f'{API}/review-requests/{root.id}/resubmit', files=VALID_FILES)
    assert response.status_code == 409
    assert not db.added


def test_resubmit_has_no_limit_on_the_number_of_revisions(setup_resubmission):
    """Satker boleh merevisi tanpa batas jumlah (permintaan ROCAN, PRD K-35); hitungannya tetap dicatat."""
    client, db, root = setup_resubmission
    root.resubmission_count = 50
    response = client.post(f'{API}/review-requests/{root.id}/resubmit', files=VALID_FILES)
    assert response.status_code == 201, response.text
    assert root.resubmission_count == 51
    assert len(db.added) == 1


def test_resubmit_locks_the_version_row(setup_resubmission):
    client, db, root = setup_resubmission
    client.post(f'{API}/review-requests/{root.id}/resubmit', files=VALID_FILES)
    assert db.get_options == {"with_for_update": True}


def test_resubmitting_the_same_version_twice_is_rejected(setup_resubmission):
    client, db, root = setup_resubmission
    first = client.post(f'{API}/review-requests/{root.id}/resubmit', files=VALID_FILES)
    second = client.post(f'{API}/review-requests/{root.id}/resubmit', files=VALID_FILES)

    assert first.status_code == 201
    assert second.status_code == 409
    assert "versi terbaru" in second.json()["detail"]
    assert len(db.added) == 1
    assert root.resubmission_count == 1


def test_rejected_duplicate_resubmit_saves_no_files(setup_resubmission):
    client, db, root = setup_resubmission
    root.resubmissions.append(SimpleNamespace(id=uuid4()))
    storage = client.app.dependency_overrides[get_file_storage_service]()

    response = client.post(f'{API}/review-requests/{root.id}/resubmit', files=VALID_FILES)

    assert response.status_code == 409
    assert storage.saved == []
