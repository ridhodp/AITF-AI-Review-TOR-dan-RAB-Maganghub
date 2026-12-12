"""Property-based coverage for uploaded TOR/RAB format validation (PRD v2 schema)."""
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
    def __init__(self):
        self.added = []
        self._row = SimpleNamespace(
            id=uuid4(), is_active=True, fiscal_year=2026, unit_eselon2_code="001",
            program_code="001", program_name="P",
            activity_code="001", activity_name="A",
            kro_code="KRO", kro_name="K",
            ro_code="001", ro_name="R",
            unit_eselon1_code="001", unit_eselon1_name="E1",
            unit_eselon2_name="E2",
        )

    def get(self, model_class, pk):
        return self._row

    def add(self, item):
        self.added.append(item)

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


class FakeStorage:
    def __init__(self):
        self.saved = []

    def save_file(self, file, subdirectory):
        self.saved.append(file.filename)
        return f"{subdirectory}/{file.filename}"

    def delete_file(self, path):
        pass


def make_harness():
    db, storage = FakeDB(), FakeStorage()
    user = SimpleNamespace(id=uuid4(), role=UserRole.SATKER, unit_eselon1_code="001", unit_eselon2_code="001")
    app = FastAPI()
    app.include_router(router, prefix=API)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_file_storage_service] = lambda: storage
    app.dependency_overrides[get_review_scheduler] = FakeScheduler
    return TestClient(app), db, storage


VALID_FORM = dict(
    master_ro_row_id=str(uuid4()),
    fiscal_year=2026,
    title="Property test",
    description="Desc",
    proposal_category="K1",
)

suffixes = st.sampled_from([".pdf", ".PDF", ".docx", ".doc", ".txt", ".exe", "", ".pdf.exe"])
mimes = st.sampled_from(["application/pdf", "application/octet-stream", "text/plain", "image/png", ""])


@given(tor_suffix=suffixes, tor_mime=mimes, rab_suffix=suffixes, rab_mime=mimes)
def test_upload_acceptance_requires_pdf_extension_and_mime(tor_suffix, tor_mime, rab_suffix, rab_mime):
    client, db, storage = make_harness()
    expected_accept = (
        tor_suffix.lower() == ".pdf" and tor_mime == "application/pdf"
        and rab_suffix.lower() == ".pdf" and rab_mime == "application/pdf"
    )
    response = client.post(
        f"{API}/review-requests",
        data=VALID_FORM,
        files={
            "tor_file": (f"tor{tor_suffix}", b"%PDF-valid", tor_mime),
            "rab_file": (f"rab{rab_suffix}", b"%PDF-valid", rab_mime),
        },
    )
    if expected_accept:
        assert response.status_code == 201
    else:
        assert response.status_code == 422
        assert storage.saved == []
        assert db.added == []
