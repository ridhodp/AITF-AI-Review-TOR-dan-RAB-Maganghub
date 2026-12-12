"""Draf pengajuan (baru dan revisi) ke PostgreSQL sungguhan: simpan, ubah, kirim, hapus, dan kepemilikan."""
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.database import get_db
from app.core.rbac import get_current_user
from app.main import app
from app.models.category import Category
from app.models.master_ro import MasterRORow
from app.models.review_request import ReviewRequest, ReviewRequestStatus
from app.models.review_request_draft import ReviewRequestDraft
from app.models.user import User, UserRole
from app.services.file_storage import get_file_storage_service
from app.services.review_trigger import get_review_scheduler
from tests.paths import API
from tests.review_fakes import FakeScheduler

pytestmark = pytest.mark.integration

URL = f"{API}/review-request-drafts"
TOR = ("tor.pdf", b"%PDF-tor", "application/pdf")
RAB = ("rab.pdf", b"%PDF-rab", "application/pdf")


class MemoryStorage:
    def __init__(self):
        self.files: dict[str, bytes] = {}

    def save_file(self, file, subdirectory):
        key = f"{subdirectory}/{uuid4().hex}_{file.filename}"
        self.files[key] = file.file.read()
        return key

    def get_file(self, key):
        if key not in self.files:
            raise FileNotFoundError(key)
        return self.files[key]

    def delete_file(self, key):
        if key not in self.files:
            raise FileNotFoundError(key)
        del self.files[key]


@pytest.fixture
def world(db_session):
    def user(role, unit=("E1", "E2")):
        u = User(username=f"U{uuid4().hex[:12]}", hashed_password="x", role=role,
                 unit_eselon1_code=unit[0], unit_eselon2_code=unit[1])
        db_session.add(u)
        return u

    satker, other, rocan = user(UserRole.SATKER), user(UserRole.SATKER), user(UserRole.ROCAN)

    def ro_row(unit=("E1", "E2"), year=2026):
        row = MasterRORow(
            fiscal_year=year, is_active=True, program_code="059.GH", program_name="Program", activity_code="4511",
            activity_name="Kegiatan", kro_code="PBM", kro_name="KRO", ro_code="001", ro_name="Layanan",
            unit_eselon1_code=unit[0], unit_eselon1_name="Eselon I", unit_eselon2_code=unit[1], unit_eselon2_name="Eselon II",
        )
        db_session.add(row)
        db_session.flush()
        return row

    row = ro_row()
    db_session.flush()

    def request(owner, status=ReviewRequestStatus.SELESAI_REVISI, **extra):
        r = ReviewRequest(
            satker_id=owner.id, master_ro_row_id=row.id, fiscal_year=2026, title="TOR lama", description="d",
            proposal_category="K1", status=status, hierarchy_snapshot={"program_code": "059.GH", "activity_code": "4511",
                                                                       "kro_code": "PBM", "ro_code": "001", "ro_name": "Layanan"},
            tor_storage_key="t", tor_sha256="a" * 64, tor_filename="t.pdf", tor_size_bytes=1,
            rab_storage_key="r", rab_sha256="b" * 64, rab_filename="r.pdf", rab_size_bytes=1, **extra,
        )
        db_session.add(r)
        db_session.flush()
        return r

    return SimpleNamespace(satker=satker, other=other, rocan=rocan, row=row, ro_row=ro_row, request=request, db=db_session)


@pytest.fixture
def client(db_session):
    state = {"storage": MemoryStorage(), "scheduler": FakeScheduler()}
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_user] = lambda: state["user"]
    app.dependency_overrides[get_file_storage_service] = lambda: state["storage"]
    app.dependency_overrides[get_review_scheduler] = lambda: state["scheduler"]
    http = TestClient(app)

    def as_(user):
        state["user"] = user
        return http

    as_.storage = state["storage"]
    try:
        yield as_
    finally:
        for dependency in (get_db, get_current_user, get_file_storage_service, get_review_scheduler):
            app.dependency_overrides.pop(dependency, None)


def full_form(world):
    return {"master_ro_row_id": str(world.row.id), "fiscal_year": "2026", "title": "Digitalisasi",
            "description": "Deskripsi", "proposal_category": "K1"}


# --- simpan dan baca --------------------------------------------------------------

def test_empty_draft_can_be_saved_and_is_listed_only_for_its_owner(world, client):
    created = client(world.satker).post(URL)
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["title"] is None and body["tor_filename"] is None and body["parent_request_id"] is None

    assert [d["id"] for d in client(world.satker).get(URL).json()] == [body["id"]]
    assert client(world.other).get(URL).json() == []
    assert client(world.other).get(f"{URL}/{body['id']}").status_code == 404
    assert client(world.other).delete(f"{URL}/{body['id']}").status_code == 404
    assert client(world.rocan).get(URL).status_code == 403


def test_saved_draft_returns_hierarchy_for_refilling_the_form_and_its_pdf(world, client):
    http = client(world.satker)
    body = http.post(URL, data=full_form(world), files={"tor_file": TOR}).json()
    assert body["hierarchy"] == {"program_code": "059.GH", "activity_code": "4511", "kro_code": "PBM", "ro_code": "001", "ro_name": "Layanan"}
    assert body["tor_filename"] == "tor.pdf" and body["tor_size_bytes"] == len(TOR[1])
    assert body["rab_filename"] is None

    document = http.get(f"{URL}/{body['id']}/documents/tor")
    assert document.status_code == 200 and document.content == TOR[1]
    assert http.get(f"{URL}/{body['id']}/documents/rab").status_code == 404


def test_filled_fields_are_still_checked_when_saving(world, client):
    http = client(world.satker)
    assert http.post(URL, files={"tor_file": ("tor.txt", b"teks", "text/plain")}).status_code == 422
    assert http.post(URL, data={"master_ro_row_id": str(world.ro_row(unit=("X1", "X2")).id)}).status_code == 422
    world.db.get(Category, "K2").is_active = False
    world.db.flush()
    assert http.post(URL, data={"proposal_category": "K2"}).status_code == 422
    assert client.storage.files == {}
    assert world.db.query(ReviewRequestDraft).count() == 0


def test_update_replaces_sent_pdf_keeps_unsent_one_and_clears_unsent_text(world, client):
    http = client(world.satker)
    draft = http.post(URL, data=full_form(world), files={"tor_file": TOR, "rab_file": RAB}).json()
    old_keys = set(client.storage.files)

    updated = http.put(f"{URL}/{draft['id']}", data={"title": "Judul baru"},
                       files={"tor_file": ("tor-2.pdf", b"%PDF-baru", "application/pdf")})
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["title"] == "Judul baru" and body["description"] is None and body["master_ro_row_id"] is None
    assert body["tor_filename"] == "tor-2.pdf" and body["rab_filename"] == "rab.pdf"
    assert len(client.storage.files) == 2 and len(old_keys & set(client.storage.files)) == 1  # TOR lama dihapus

    removed = http.put(f"{URL}/{draft['id']}", data={"remove_rab": "true"}).json()
    assert removed["rab_filename"] is None and removed["tor_filename"] == "tor-2.pdf"
    assert len(client.storage.files) == 1


def test_delete_removes_draft_and_its_files(world, client):
    http = client(world.satker)
    draft = http.post(URL, files={"tor_file": TOR, "rab_file": RAB}).json()
    assert http.delete(f"{URL}/{draft['id']}").status_code == 204
    assert client.storage.files == {}
    assert http.get(f"{URL}/{draft['id']}").status_code == 404


def test_draft_limit_per_satker(world, client, monkeypatch):
    monkeypatch.setattr(settings, "MAX_DRAF_PENGAJUAN", 1)
    assert client(world.satker).post(URL).status_code == 201
    assert client(world.satker).post(URL).status_code == 409
    assert client(world.other).post(URL).status_code == 201


# --- kirim draf baru --------------------------------------------------------------

def test_incomplete_draft_cannot_be_submitted_and_names_what_is_missing(world, client):
    http = client(world.satker)
    draft = http.post(URL, data={"title": "Judul"}, files={"tor_file": TOR}).json()
    response = http.post(f"{URL}/{draft['id']}/submit")
    assert response.status_code == 422
    assert response.json()["detail"] == "Draf belum lengkap: Rincian Output, Deskripsi, Kategori usulan, PDF RAB"
    assert world.db.query(ReviewRequest).count() == 0


def test_submitting_complete_draft_creates_request_with_its_files_and_removes_draft(world, client):
    http = client(world.satker)
    draft = http.post(URL, data=full_form(world), files={"tor_file": TOR, "rab_file": RAB}).json()
    keys = set(client.storage.files)

    response = http.post(f"{URL}/{draft['id']}/submit")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["version_number"] == 1 and body["title"] == "Digitalisasi" and body["status"] == "menunggu_review"
    assert body["hierarchy_snapshot"]["unit_eselon2_code"] == "E2"
    record = world.db.get(ReviewRequest, body["id"])
    assert {record.tor_storage_key, record.rab_storage_key} == keys == set(client.storage.files)
    assert world.db.get(ReviewRequestDraft, draft["id"]) is None
    assert http.post(f"{URL}/{draft['id']}/submit").status_code == 404  # klik kedua


def test_submit_rechecks_rules_that_may_have_changed_since_saving(world, client):
    http = client(world.satker)
    draft = http.post(URL, data=full_form(world), files={"tor_file": TOR, "rab_file": RAB}).json()
    world.db.get(Category, "K1").is_active = False
    world.db.flush()
    assert http.post(f"{URL}/{draft['id']}/submit").status_code == 422
    assert world.db.get(ReviewRequestDraft, draft["id"]) is not None


# --- draf revisi ------------------------------------------------------------------

def test_revision_draft_only_for_a_revisable_version_and_one_per_version(world, client):
    http = client(world.satker)
    waiting = world.request(world.satker, status=ReviewRequestStatus.DALAM_PROSES)
    assert http.post(URL, data={"parent_request_id": str(waiting.id)}).status_code == 409
    assert http.post(URL, data={"parent_request_id": str(world.request(world.other).id)}).status_code == 404

    parent = world.request(world.satker)
    assert http.post(URL, data={"parent_request_id": str(parent.id), "fiscal_year": "2026"}).status_code == 422
    created = http.post(URL, data={"parent_request_id": str(parent.id)})
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["parent_version_number"] == 1 and body["parent_title"] == "TOR lama"
    assert body["hierarchy"]["ro_code"] == "001"
    assert http.post(URL, data={"parent_request_id": str(parent.id)}).status_code == 409
    listed = http.get(URL, params={"parent_request_id": str(parent.id)}).json()
    assert [d["id"] for d in listed] == [body["id"]]


def test_submitting_revision_draft_creates_next_version_with_parent_values(world, client):
    http = client(world.satker)
    parent = world.request(world.satker)
    draft = http.post(URL, data={"parent_request_id": str(parent.id), "description": "Diperbaiki"},
                      files={"tor_file": TOR}).json()
    assert http.post(f"{URL}/{draft['id']}/submit").json()["detail"] == "Draf belum lengkap: PDF RAB"

    http.put(f"{URL}/{draft['id']}", data={"description": "Diperbaiki"}, files={"rab_file": RAB})
    response = http.post(f"{URL}/{draft['id']}/submit")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["version_number"] == 2 and body["parent_request_id"] == str(parent.id)
    assert body["title"] == "TOR lama" and body["description"] == "Diperbaiki"
    assert parent.resubmission_count == 1
    assert world.db.get(ReviewRequestDraft, draft["id"]) is None


def test_submitting_revision_draft_has_no_resubmission_limit(world, client):
    http = client(world.satker)
    parent = world.request(world.satker)
    draft = http.post(URL, data={"parent_request_id": str(parent.id)}, files={"tor_file": TOR, "rab_file": RAB}).json()
    parent.resubmission_count = 50
    world.db.flush()
    response = http.post(f"{URL}/{draft['id']}/submit")
    assert response.status_code == 201, response.text
    assert parent.resubmission_count == 51


def test_direct_resubmit_removes_the_versions_revision_draft_and_its_files(world, client):
    http = client(world.satker)
    parent = world.request(world.satker)
    draft = http.post(URL, data={"parent_request_id": str(parent.id)}, files={"tor_file": TOR}).json()
    draft_keys = set(client.storage.files)

    response = http.post(f"{API}/review-requests/{parent.id}/resubmit", files={"tor_file": TOR, "rab_file": RAB})
    assert response.status_code == 201, response.text
    assert world.db.get(ReviewRequestDraft, draft["id"]) is None
    assert not draft_keys & set(client.storage.files)


# --- nomor dan nama kategori dibekukan saat diajukan -------------------------------

def test_requests_keep_the_category_numbers_and_names_of_when_they_were_sent(world, client):
    http = client(world.satker)
    draft = http.post(URL, data=full_form(world), files={"tor_file": TOR, "rab_file": RAB}).json()
    sent = http.post(f"{URL}/{draft['id']}/submit").json()
    assert sent["category_snapshot"]["K1"] == {"display_code": "K1", "name": "RO Wajib"}

    category = world.db.get(Category, "K1")
    category.position, category.name = 9, "RO Wajib Nasional"
    world.db.flush()

    again = http.get(f"{API}/review-requests/{sent['id']}").json()
    assert again["category_snapshot"]["K1"] == {"display_code": "K1", "name": "RO Wajib"}
    revised = world.request(world.satker)
    revision = http.post(f"{API}/review-requests/{revised.id}/resubmit", files={"tor_file": TOR, "rab_file": RAB}).json()
    assert revision["category_snapshot"]["K1"] == {"display_code": "K3", "name": "RO Wajib Nasional"}
