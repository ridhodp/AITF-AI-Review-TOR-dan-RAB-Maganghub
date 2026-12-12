"""Behavior tests for creating a Satker review request (PRD v2 schema)."""
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import review_requests as review_api
from app.core.database import get_db
from app.core.rbac import get_current_user
from app.models.review_request import ReviewRequestStatus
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


def _make_row(fiscal_year=2026, unit_eselon2_code="001"):
    return SimpleNamespace(
        id=uuid4(), is_active=True, fiscal_year=fiscal_year,
        unit_eselon2_code=unit_eselon2_code,
        program_code="001", program_name="Program Test",
        activity_code="4511", activity_name="Kegiatan Test",
        kro_code="KRO", kro_name="KRO Test",
        ro_code="001", ro_name="RO Test",
        unit_eselon1_code="001", unit_eselon1_name="Eselon I",
        unit_eselon2_name="Eselon II",
    )


class FakeDB:
    def __init__(self, row):
        self.row = row
        self.added = []
        self.commits = 0

    def get(self, model_class, pk):
        return self.row

    def add(self, value):
        self.added.append(value)

    def commit(self):
        self.commits += 1

    def refresh(self, value):
        if getattr(value, 'id', None) is None:
            value.id = uuid4()
        if getattr(value, 'submitted_at', None) is None:
            value.submitted_at = datetime.now(timezone.utc)
        if getattr(value, 'updated_at', None) is None:
            value.updated_at = datetime.now(timezone.utc)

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


@pytest.fixture
def client():
    row = _make_row()
    db, storage, scheduler = FakeDB(row), FakeStorage(), FakeScheduler()
    user = SimpleNamespace(id=uuid4(), role=UserRole.SATKER, unit_eselon1_code="001", unit_eselon2_code="001")
    app = FastAPI()
    app.include_router(review_api.router, prefix=API)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_file_storage_service] = lambda: storage
    app.dependency_overrides[get_review_scheduler] = lambda: scheduler
    return TestClient(app), db, storage, user, row


VALID_FORM = dict(
    master_ro_row_id=str(uuid4()),
    fiscal_year=2026,
    title="Digitalisasi layanan",
    description="Deskripsi layanan digital",
    proposal_category="K1",
)

VALID_FILES = {
    'tor_file': ('tor.pdf', b'%PDF-TOR', 'application/pdf'),
    'rab_file': ('rab.pdf', b'%PDF-RAB', 'application/pdf'),
}


def test_create_review_request_rejects_non_pdf_without_saving(client):
    http, db, storage, _, row = client
    response = http.post(f'{API}/review-requests', data=VALID_FORM, files={
        'tor_file': ('tor.txt', b'text', 'text/plain'),
        'rab_file': ('rab.pdf', b'%PDF-test', 'application/pdf'),
    })
    assert response.status_code == 422
    assert not storage.saved
    assert not db.added


def test_create_review_request_saves_both_pdf_files_and_creates_record(client):
    http, db, storage, user, row = client
    response = http.post(f'{API}/review-requests', data=VALID_FORM, files=VALID_FILES)
    assert response.status_code == 201, response.text
    assert len(storage.saved) == 2
    record = db.added[0]
    assert record.satker_id == user.id
    assert record.master_ro_row_id == row.id
    assert record.status == ReviewRequestStatus.MENUNGGU_REVIEW
    assert record.tor_filename == 'tor.pdf'
    assert record.rab_filename == 'rab.pdf'


def test_create_review_request_missing_required_fields_returns_422(client):
    http, db, storage, _, _ = client
    response = http.post(f'{API}/review-requests', data={}, files=VALID_FILES)
    assert response.status_code == 422
    assert not db.added


@pytest.mark.parametrize("field", ["unit_eselon1_code", "unit_eselon2_code"])
@pytest.mark.parametrize("unit", [None, ""])
def test_satker_without_unit_cannot_submit_for_any_unit(client, field, unit):
    # Sebelumnya unit kosong membuat pengecekan unit dilewati sama sekali.
    http, db, storage, user, _ = client
    setattr(user, field, unit)

    response = http.post(f'{API}/review-requests', data=VALID_FORM, files=VALID_FILES)

    assert response.status_code == 422
    assert "belum memiliki Unit Eselon I/II" in response.json()["detail"]
    assert not storage.saved
    assert not db.added


def test_satker_cannot_submit_for_unit_with_same_eselon2_code_under_another_eselon1(client):
    # RENJA 2026: kode Eselon II "12" dipakai Sekretariat Dewan Pers (Eselon I 01)
    # dan Direktorat Pos dan Penyiaran (Eselon I 11).
    http, db, storage, user, row = client
    user.unit_eselon1_code, user.unit_eselon2_code = "01", "12"
    row.unit_eselon1_code, row.unit_eselon2_code = "11", "12"

    response = http.post(f'{API}/review-requests', data=VALID_FORM, files=VALID_FILES)

    assert response.status_code == 422
    assert "tidak tersedia untuk unit Anda" in response.json()["detail"]
    assert not storage.saved
    assert not db.added


def test_satker_cannot_submit_for_another_unit(client):
    http, db, storage, user, _ = client
    user.unit_eselon2_code = "999"

    response = http.post(f'{API}/review-requests', data=VALID_FORM, files=VALID_FILES)

    assert response.status_code == 422
    assert "tidak tersedia untuk unit Anda" in response.json()["detail"]
    assert not db.added



def test_inactive_master_ro_row_cannot_be_submitted(client):
    http, db, storage, _, row = client
    row.is_active = False

    response = http.post(f'{API}/review-requests', data=VALID_FORM, files=VALID_FILES)

    assert response.status_code == 422
    assert response.json()["detail"] == "Baris Master RO tidak aktif"
    assert not storage.saved
    assert not db.added


def test_fiscal_year_must_match_the_master_ro_row(client):
    http, db, _, _, row = client
    row.fiscal_year = 2027

    response = http.post(f'{API}/review-requests', data=VALID_FORM, files=VALID_FILES)

    assert response.status_code == 422
    assert "tidak sesuai dengan tahun baris Master RO" in response.json()["detail"]
    assert not db.added
