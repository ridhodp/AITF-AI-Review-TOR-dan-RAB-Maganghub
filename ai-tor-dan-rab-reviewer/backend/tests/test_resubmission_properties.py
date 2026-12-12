"""Property tests for resubmission limits and version progression (PRD v2 schema)."""
import pytest
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

from hypothesis import given, strategies as st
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
    def __init__(self, root):
        self.objects = {root.id: root}
        self.added = []

    def get(self, model_class, pk, **options):
        return self.objects.get(pk)

    def add(self, item):
        self.added.append(item)
        # Meniru relationship ReviewRequest.resubmissions di DB sungguhan.
        parent = self.objects.get(getattr(item, "parent_request_id", None))
        if parent is not None:
            parent.resubmissions.append(item)

    def commit(self):
        pass

    def rollback(self):
        pass

    def refresh(self, item):
        if getattr(item, 'id', None) is None:
            item.id = uuid4()
        if getattr(item, 'submitted_at', None) is None:
            item.submitted_at = datetime.now(timezone.utc)
        if getattr(item, 'updated_at', None) is None:
            item.updated_at = datetime.now(timezone.utc)
        self.objects[item.id] = item


class FakeStorage:
    def save_file(self, file, subdirectory):
        return f"{subdirectory}/{file.filename}"

    def delete_file(self, path):
        pass


def make_client():
    uid = uuid4()
    root = SimpleNamespace(
        id=uuid4(), satker_id=uid,
        master_ro_row_id=uuid4(), fiscal_year=2026,
        title="P", description="D",
        proposal_category=ProposalCategory.K1,
        hierarchy_snapshot={"ro_code": "001"},
        tor_storage_key="tor_rab/old.pdf", tor_sha256="abc",
        tor_filename="old.pdf", tor_size_bytes=8,
        rab_storage_key="tor_rab/old.pdf", rab_sha256="def",
        rab_filename="old.pdf", rab_size_bytes=8,
        status=ReviewRequestStatus.SELESAI_REVISI, version_number=1,
        parent_request_id=None, resubmission_count=0,
        extraction_path=None, verified_without_ai=False, resubmissions=[], revision_draft=None,
    )
    db = FakeDB(root)
    user = SimpleNamespace(id=uid, role=UserRole.SATKER)
    app = FastAPI()
    app.include_router(router, prefix=API)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_file_storage_service] = lambda: FakeStorage()
    app.dependency_overrides[get_review_scheduler] = FakeScheduler
    return TestClient(app), db, root


def post_resubmit(client, request):
    return client.post(
        f"{API}/review-requests/{request.id}/resubmit",
        files={
            "tor_file": ("tor.pdf", b"%PDF-tor", "application/pdf"),
            "rab_file": ("rab.pdf", b"%PDF-rab", "application/pdf"),
        },
    )


@given(requested_count=st.integers(min_value=0, max_value=20))
def test_resubmission_count_is_recorded_and_never_limited(requested_count):
    """Tidak ada batas jumlah resubmisi (PRD K-35): tiap resubmit dari versi terbaru berhasil dan dihitung."""
    client, db, root = make_client()
    latest = root
    for _ in range(requested_count):
        latest.status = ReviewRequestStatus.SELESAI_REVISI
        response = post_resubmit(client, latest)
        assert response.status_code == 201, response.text
        latest = db.added[-1]
    assert root.resubmission_count == requested_count


@given(chain_length=st.integers(min_value=1, max_value=3))
def test_resubmission_versions_increase_monotonically(chain_length):
    client, db, root = make_client()
    versions = [root.version_number]
    latest = root
    for _ in range(chain_length):
        latest.status = ReviewRequestStatus.SELESAI_REVISI
        response = post_resubmit(client, latest)
        assert response.status_code == 201, response.text
        latest = db.added[-1]
        versions.append(latest.version_number)
    assert versions == list(range(1, chain_length + 2))
    assert all(a < b for a, b in zip(versions, versions[1:]))
