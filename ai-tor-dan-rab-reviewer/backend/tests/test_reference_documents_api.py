"""Behavior tests for /reference-documents (contract §3.8)."""
from datetime import datetime, timezone
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4
from zipfile import ZipFile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import reference_documents as ref_api
from app.core.database import get_db
from app.core.rbac import get_current_user
from app.models.reference_document import ReferenceDocument, ReferenceDocumentStatus, ReferenceDocumentValidity
from app.models.user import UserRole
from app.services.file_storage import get_file_storage_service
from tests.paths import API

URL = f"{API}/reference-documents"


class FakeQuery:
    """Evaluates the `Column == value` filters the endpoints use."""

    def __init__(self, docs):
        self.docs = docs

    def filter(self, expr):
        key, value = expr.left.key, expr.right.value
        return FakeQuery([d for d in self.docs if getattr(d, key) == value])

    def order_by(self, *_):
        return self

    def count(self):
        return len(self.docs)

    def limit(self, n):
        self._limit = n
        return self

    def offset(self, k):
        self._offset = k
        return self

    def first(self):
        return self.docs[0] if self.docs else None

    def all(self):
        start = getattr(self, "_offset", 0) or 0
        stop = None if getattr(self, "_limit", None) is None else start + self._limit
        return self.docs[start:stop]


class FakeDB:
    def __init__(self):
        self.docs = {}
        self.commits = 0

    def get(self, _model, pk, **_options):
        return self.docs.get(pk)

    def delete(self, doc):
        del self.docs[doc.id]

    def query(self, _model):
        return FakeQuery(list(self.docs.values()))

    def add(self, doc):
        doc.id = doc.id or uuid4()
        doc.chunks_count = doc.chunks_count or 0
        doc.needs_reingest = doc.needs_reingest or False
        self.docs[doc.id] = doc

    def commit(self):
        self.commits += 1

    def refresh(self, doc):
        doc.uploaded_at = doc.uploaded_at or datetime.now(timezone.utc)

    def rollback(self):
        pass


class FakeStorage:
    def __init__(self):
        self.saved, self.deleted = [], []

    def save_file(self, file, subdirectory):
        self.saved.append(f"{subdirectory}/{file.filename}")
        return self.saved[-1]

    def delete_file(self, path):
        self.deleted.append(path)

    def get_file(self, path):
        if path != "reference_documents/r.pdf":
            raise FileNotFoundError(path)
        return b"%PDF-1.7 isi"


def _doc(db, status, sha="a" * 64):
    doc = ReferenceDocument(
        title="Renstra", doc_type="renstra", validity=ReferenceDocumentValidity.BERLAKU, filename="r.pdf",
        sha256=sha, storage_key="reference_documents/r.pdf", status=status, uploaded_by=uuid4(),
    )
    db.add(doc)
    db.refresh(doc)
    return doc


@pytest.fixture
def ctx(monkeypatch):
    db, storage = FakeDB(), FakeStorage()
    user = SimpleNamespace(id=uuid4(), role=UserRole.ROCAN)
    enqueued, qdrant = [], []
    monkeypatch.setattr(ref_api.celery_app, "send_task", lambda name, args: enqueued.append((name, args)))
    monkeypatch.setattr(ref_api, "set_document_status", lambda doc_id, status: qdrant.append((doc_id, status)))
    monkeypatch.setattr(ref_api, "delete_document_chunks", lambda doc_id: qdrant.append((doc_id, "deleted")))
    monkeypatch.setattr(ref_api, "set_document_payload", lambda doc_id, payload: qdrant.append((doc_id, payload)))
    app = FastAPI()
    app.include_router(ref_api.router, prefix=API)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_file_storage_service] = lambda: storage
    return SimpleNamespace(http=TestClient(app), db=db, storage=storage, user=user, enqueued=enqueued, qdrant=qdrant)


FORM = {"title": "Renstra Komdigi 2025-2029", "doc_type": "renstra", "validity": "berlaku", "effective_year": "2025"}
PDF = {"file": ("renstra.pdf", b"%PDF-1.7 isi", "application/pdf")}


def test_upload_creates_pending_document_and_enqueues_ingestion(ctx):
    r = ctx.http.post(URL, data=FORM, files=PDF)
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["status"] == "pending" and body["doc_type"] == "renstra" and body["effective_year"] == 2025
    assert "storage_key" not in body
    assert ctx.storage.saved == ["reference_documents/renstra.pdf"]
    assert ctx.enqueued == [("reference_document.ingest", [body["id"]])]


def test_upload_same_content_returns_409_with_existing_id(ctx):
    first = ctx.http.post(URL, data=FORM, files=PDF).json()
    r = ctx.http.post(URL, data={**FORM, "title": "Judul lain"}, files={"file": ("lain.pdf", b"%PDF-1.7 isi", "application/pdf")})
    assert r.status_code == 409
    assert r.json()["id"] == first["id"]
    assert len(ctx.storage.saved) == 1 and len(ctx.enqueued) == 1


@pytest.mark.parametrize("form, files", [
    ({**FORM, "doc_type": "sbm"}, PDF),                                      # not in categories.py
    (FORM, {"file": ("renstra.txt", b"teks", "text/plain")}),                # unsupported extension
    (FORM, {"file": ("renstra.pdf", b"bukan pdf", "application/pdf")}),      # content does not match extension
    (FORM, {"file": ("renstra.docx", b"%PDF-1.7", "application/octet-stream")}),
    (FORM, {"file": ("renstra.docx", b"PK\x03\x04 bukan Office", "application/octet-stream")}),
    ({**FORM, "title": "   "}, PDF),
    (FORM, {"file": ("folder/renstra.pdf", b"%PDF-1.7 isi", "application/pdf")}),
])
def test_upload_rejects_invalid_input_without_saving(ctx, form, files):
    assert ctx.http.post(URL, data=form, files=files).status_code == 422
    assert not ctx.storage.saved and not ctx.db.docs


def test_upload_accepts_docx_and_xlsx(ctx):
    for name, entry in (("draft.docx", "word/document.xml"), ("matriks.xlsx", "xl/workbook.xml")):
        data = BytesIO()
        with ZipFile(data, "w") as archive:
            archive.writestr("[Content_Types].xml", "<Types/>")
            archive.writestr(entry, "<example/>")
        r = ctx.http.post(URL, data=FORM, files={"file": (name, data.getvalue(), "application/octet-stream")})
        assert r.status_code == 202, r.text


def test_upload_requires_rocan(ctx):
    ctx.user.role = UserRole.SATKER
    assert ctx.http.post(URL, data=FORM, files=PDF).status_code == 403


def test_upload_marks_failed_when_queue_is_down(ctx, monkeypatch):
    def down(*_a, **_k):
        raise ConnectionError("redis down")
    monkeypatch.setattr(ref_api.celery_app, "send_task", down)
    assert ctx.http.post(URL, data=FORM, files=PDF).status_code == 503
    (doc,) = ctx.db.docs.values()
    assert doc.status == ReferenceDocumentStatus.FAILED and "redis down" in doc.error_message


def test_list_filters_by_status(ctx):
    _doc(ctx.db, ReferenceDocumentStatus.ACTIVE, "a" * 64)
    _doc(ctx.db, ReferenceDocumentStatus.FAILED, "b" * 64)
    r = ctx.http.get(URL, params={"status": "failed"})
    assert [d["status"] for d in r.json()] == ["failed"]


def test_get_unknown_document_returns_404(ctx):
    assert ctx.http.get(f"{URL}/{uuid4()}").status_code == 404


@pytest.mark.parametrize("status", [ReferenceDocumentStatus.PROCESSING, ReferenceDocumentStatus.INACTIVE])
def test_reingest_conflicts_unless_active_failed_or_waiting(ctx, status):
    doc = _doc(ctx.db, status)
    assert ctx.http.post(f"{URL}/{doc.id}/reingest").status_code == 409
    assert not ctx.enqueued


def test_a_waiting_document_whose_task_may_be_lost_can_be_reingested(ctx):
    doc = _doc(ctx.db, ReferenceDocumentStatus.PENDING)
    r = ctx.http.post(f"{URL}/{doc.id}/reingest")
    assert r.status_code == 202 and r.json()["status"] == "pending"
    assert ctx.enqueued == [("reference_document.ingest", [str(doc.id)])]


def test_reingest_resets_to_pending_and_enqueues(ctx):
    doc = _doc(ctx.db, ReferenceDocumentStatus.FAILED)
    doc.error_message = "gagal sebelumnya"
    r = ctx.http.post(f"{URL}/{doc.id}/reingest")
    assert r.status_code == 202
    assert r.json()["status"] == "pending" and r.json()["error_message"] is None
    assert ctx.enqueued == [("reference_document.ingest", [str(doc.id)])]


def test_file_is_served_inline_for_a_pdf(ctx):
    doc = _doc(ctx.db, ReferenceDocumentStatus.ACTIVE)
    r = ctx.http.get(f"{URL}/{doc.id}/file")
    assert r.status_code == 200 and r.content == b"%PDF-1.7 isi"
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"].startswith('inline; filename="r.pdf"')


def test_file_of_a_missing_document_or_berkas_is_404(ctx):
    assert ctx.http.get(f"{URL}/{uuid4()}/file").status_code == 404
    doc = _doc(ctx.db, ReferenceDocumentStatus.ACTIVE)
    doc.storage_key = "reference_documents/hilang.pdf"
    assert ctx.http.get(f"{URL}/{doc.id}/file").status_code == 404


def test_satker_opens_the_file_of_an_active_document(ctx):
    doc = _doc(ctx.db, ReferenceDocumentStatus.ACTIVE)
    ctx.user.role = UserRole.SATKER
    r = ctx.http.get(f"{URL}/{doc.id}/file")
    assert r.status_code == 200 and r.content == b"%PDF-1.7 isi"


@pytest.mark.parametrize("status", [s for s in ReferenceDocumentStatus if s != ReferenceDocumentStatus.ACTIVE])
def test_satker_cannot_open_a_document_that_is_not_in_use(ctx, status):
    doc = _doc(ctx.db, status)
    ctx.user.role = UserRole.SATKER
    assert ctx.http.get(f"{URL}/{doc.id}/file").status_code == 404
    ctx.user.role = UserRole.ROCAN  # ROCAN tetap bisa membukanya
    assert ctx.http.get(f"{URL}/{doc.id}/file").status_code == 200


def test_file_is_closed_to_super_admin(ctx):
    doc = _doc(ctx.db, ReferenceDocumentStatus.ACTIVE)
    ctx.user.role = UserRole.SUPER_ADMIN
    assert ctx.http.get(f"{URL}/{doc.id}/file").status_code == 403


def test_deactivate_then_activate_updates_qdrant_and_status(ctx):
    doc = _doc(ctx.db, ReferenceDocumentStatus.ACTIVE)
    assert ctx.http.post(f"{URL}/{doc.id}/deactivate").json()["status"] == "inactive"
    assert ctx.http.post(f"{URL}/{doc.id}/activate").json()["status"] == "active"
    assert ctx.qdrant == [(str(doc.id), "inactive"), (str(doc.id), "active")]


def test_activate_requires_inactive_and_deactivate_requires_active(ctx):
    doc = _doc(ctx.db, ReferenceDocumentStatus.FAILED)
    assert ctx.http.post(f"{URL}/{doc.id}/activate").status_code == 409
    assert ctx.http.post(f"{URL}/{doc.id}/deactivate").status_code == 409
    assert not ctx.qdrant


def test_deactivate_keeps_status_when_qdrant_fails(ctx, monkeypatch):
    def fail(*_a):
        raise ConnectionError("qdrant down")
    monkeypatch.setattr(ref_api, "set_document_status", fail)
    doc = _doc(ctx.db, ReferenceDocumentStatus.ACTIVE)
    assert ctx.http.post(f"{URL}/{doc.id}/deactivate").status_code == 503
    assert doc.status == ReferenceDocumentStatus.ACTIVE


def test_delete_failed_document_removes_chunks_row_and_file(ctx):
    doc = _doc(ctx.db, ReferenceDocumentStatus.FAILED)
    assert ctx.http.delete(f"{URL}/{doc.id}").status_code == 204
    assert not ctx.db.docs
    assert ctx.qdrant == [(str(doc.id), "deleted")]
    assert ctx.storage.deleted == ["reference_documents/r.pdf"]


@pytest.mark.parametrize("status", [ReferenceDocumentStatus.ACTIVE, ReferenceDocumentStatus.INACTIVE])
def test_delete_removes_active_and_inactive_documents_too(ctx, status):
    doc = _doc(ctx.db, status)
    assert ctx.http.delete(f"{URL}/{doc.id}").status_code == 204
    assert not ctx.db.docs and ctx.qdrant == [(str(doc.id), "deleted")]


@pytest.mark.parametrize("status", [ReferenceDocumentStatus.PENDING, ReferenceDocumentStatus.PROCESSING])
def test_delete_conflicts_while_the_document_is_being_processed(ctx, status):
    doc = _doc(ctx.db, status)
    assert ctx.http.delete(f"{URL}/{doc.id}").status_code == 409
    assert doc.id in ctx.db.docs and not ctx.qdrant and not ctx.storage.deleted


def test_delete_keeps_document_when_qdrant_fails(ctx, monkeypatch):
    def fail(*_a):
        raise ConnectionError("qdrant down")
    monkeypatch.setattr(ref_api, "delete_document_chunks", fail)
    doc = _doc(ctx.db, ReferenceDocumentStatus.FAILED)
    assert ctx.http.delete(f"{URL}/{doc.id}").status_code == 503
    assert doc.id in ctx.db.docs and not ctx.storage.deleted


def test_delete_requires_rocan(ctx):
    doc = _doc(ctx.db, ReferenceDocumentStatus.FAILED)
    ctx.user.role = UserRole.SATKER
    assert ctx.http.delete(f"{URL}/{doc.id}").status_code == 403
    assert doc.id in ctx.db.docs


def test_list_is_paginated_with_total_count(ctx):
    for i in range(3):
        _doc(ctx.db, ReferenceDocumentStatus.ACTIVE, str(i) * 64)

    r = ctx.http.get(URL, params={"limit": 2})

    assert r.headers["X-Total-Count"] == "3"
    assert len(r.json()) == 2


# --- ubah metadata ------------------------------------------------------------------

EDIT = {"title": "Renstra Komdigi", "doc_type": "rpjmn", "validity": "historis", "number": "12/2025", "effective_year": 2025}
LABELS = {"title": "Renstra Komdigi", "category": "rpjmn", "effective_year": 2025, "number": "12/2025"}


@pytest.mark.parametrize("status", [ReferenceDocumentStatus.ACTIVE, ReferenceDocumentStatus.INACTIVE])
def test_update_changes_metadata_and_the_qdrant_labels_without_reprocessing(ctx, status):
    doc = _doc(ctx.db, status)
    r = ctx.http.put(f"{URL}/{doc.id}", json=EDIT)
    assert r.status_code == 200, r.text
    assert {k: r.json()[k] for k in EDIT} == EDIT and r.json()["status"] == status.value
    assert ctx.qdrant == [(str(doc.id), LABELS)]
    assert not ctx.enqueued


def test_update_of_a_failed_document_touches_only_the_database(ctx):
    doc = _doc(ctx.db, ReferenceDocumentStatus.FAILED)
    assert ctx.http.put(f"{URL}/{doc.id}", json={**EDIT, "doc_type": "sbm_bas"}).status_code == 200
    assert doc.doc_type == "sbm_bas" and doc.status == ReferenceDocumentStatus.FAILED
    assert not ctx.qdrant and not ctx.enqueued
    assert doc.needs_reingest is False  # it has no vectors yet; Proses ulang is offered for failed anyway


# Same title and year as _doc; only nomor, jenis and keberlakuan change.
SAME_TEXT = {"title": "Renstra", "doc_type": "rpjmn", "validity": "historis", "number": "12/2025", "effective_year": None}


@pytest.mark.parametrize("change, outdated", [
    ({}, False),                           # labels only: the vectors stay right
    ({"title": "Renstra Komdigi"}, True),  # judul and tahun are part of the embedded text
    ({"effective_year": 2025}, True),
])
@pytest.mark.parametrize("status", [ReferenceDocumentStatus.ACTIVE, ReferenceDocumentStatus.INACTIVE])
def test_only_a_new_title_or_year_marks_the_vectors_outdated(ctx, status, change, outdated):
    doc = _doc(ctx.db, status)
    r = ctx.http.put(f"{URL}/{doc.id}", json={**SAME_TEXT, **change})
    assert r.status_code == 200 and r.json()["needs_reingest"] is outdated
    assert not ctx.enqueued


def test_an_outdated_document_stays_marked_after_an_edit_of_other_fields(ctx):
    doc = _doc(ctx.db, ReferenceDocumentStatus.ACTIVE)
    doc.needs_reingest = True
    assert ctx.http.put(f"{URL}/{doc.id}", json=SAME_TEXT).json()["needs_reingest"] is True


def test_reprocessing_clears_the_outdated_mark(ctx):
    doc = _doc(ctx.db, ReferenceDocumentStatus.ACTIVE)
    doc.needs_reingest = True
    r = ctx.http.post(f"{URL}/{doc.id}/reingest")
    assert r.status_code == 202 and r.json()["needs_reingest"] is False


def test_update_clears_number_and_year(ctx):
    doc = _doc(ctx.db, ReferenceDocumentStatus.ACTIVE)
    doc.number, doc.effective_year = "1/2020", 2020
    assert ctx.http.put(f"{URL}/{doc.id}", json={**EDIT, "number": None, "effective_year": None}).status_code == 200
    assert (doc.number, doc.effective_year) == (None, None)


@pytest.mark.parametrize("before, after", [("renstra", "sbm_bas"), ("sbm_bas", "pmk")])
def test_switching_to_or_from_sbm_bas_reprocesses_an_active_document(ctx, before, after):
    doc = _doc(ctx.db, ReferenceDocumentStatus.ACTIVE)
    doc.doc_type = before
    r = ctx.http.put(f"{URL}/{doc.id}", json={**EDIT, "doc_type": after})
    assert r.status_code == 200 and r.json()["status"] == "pending"
    assert r.json()["needs_reingest"] is False  # the new title is embedded by this run
    assert ctx.enqueued == [("reference_document.ingest", [str(doc.id)])]


def test_switching_sbm_bas_on_an_inactive_document_asks_to_activate_first(ctx):
    doc = _doc(ctx.db, ReferenceDocumentStatus.INACTIVE)
    r = ctx.http.put(f"{URL}/{doc.id}", json={**EDIT, "doc_type": "sbm_bas"})
    assert r.status_code == 409 and "Aktifkan" in r.json()["detail"]
    assert doc.doc_type == "renstra" and not ctx.qdrant and not ctx.enqueued


@pytest.mark.parametrize("status", [ReferenceDocumentStatus.PENDING, ReferenceDocumentStatus.PROCESSING])
def test_update_conflicts_while_the_document_is_processed(ctx, status):
    doc = _doc(ctx.db, status)
    assert ctx.http.put(f"{URL}/{doc.id}", json=EDIT).status_code == 409
    assert doc.title == "Renstra" and not ctx.qdrant


def test_update_keeps_the_metadata_when_qdrant_fails(ctx, monkeypatch):
    def fail(*_a):
        raise ConnectionError("qdrant down")
    monkeypatch.setattr(ref_api, "set_document_payload", fail)
    doc = _doc(ctx.db, ReferenceDocumentStatus.ACTIVE)
    assert ctx.http.put(f"{URL}/{doc.id}", json=EDIT).status_code == 503
    assert (doc.title, doc.doc_type, doc.validity) == ("Renstra", "renstra", ReferenceDocumentValidity.BERLAKU)


@pytest.mark.parametrize("body", [
    {**EDIT, "doc_type": "buku"}, {**EDIT, "title": " "}, {**EDIT, "effective_year": 1900}, {**EDIT, "validity": None},
    {**EDIT, "title": "Renstra\x00Komdigi"}, {**EDIT, "number": "12\x1f/2025"},
])
def test_update_rejects_invalid_metadata(ctx, body):
    doc = _doc(ctx.db, ReferenceDocumentStatus.ACTIVE)
    assert ctx.http.put(f"{URL}/{doc.id}", json=body).status_code == 422
    assert doc.title == "Renstra" and doc.number is None and not ctx.qdrant and not ctx.enqueued


def test_update_requires_rocan_and_an_existing_document(ctx):
    assert ctx.http.put(f"{URL}/{uuid4()}", json=EDIT).status_code == 404
    doc = _doc(ctx.db, ReferenceDocumentStatus.ACTIVE)
    ctx.user.role = UserRole.SATKER
    assert ctx.http.put(f"{URL}/{doc.id}", json=EDIT).status_code == 403


# --- Satuan Kerja: hanya melihat -----------------------------------------------------------------

PUBLIC_FIELDS = {"id", "title", "doc_type", "number", "effective_year", "validity", "uploaded_at"}


def test_a_satker_reads_only_the_active_documents_and_only_the_public_fields(ctx):
    ctx.user.role = UserRole.SATKER
    _doc(ctx.db, ReferenceDocumentStatus.ACTIVE, "a" * 64)
    for number, status in enumerate([ReferenceDocumentStatus.FAILED, ReferenceDocumentStatus.PENDING,
                                     ReferenceDocumentStatus.PROCESSING, ReferenceDocumentStatus.INACTIVE], start=1):
        _doc(ctx.db, status, str(number) * 64)

    response = ctx.http.get(f"{URL}/active")

    assert response.status_code == 200
    (doc,) = response.json()
    assert set(doc) == PUBLIC_FIELDS  # tanpa nama berkas, hash, status pemrosesan, galat, atau pengunggah
    assert doc["title"] == "Renstra"


def test_the_active_list_can_be_filtered_by_type(ctx):
    ctx.user.role = UserRole.SATKER
    _doc(ctx.db, ReferenceDocumentStatus.ACTIVE, "a" * 64)

    assert len(ctx.http.get(f"{URL}/active", params={"doc_type": "renstra"}).json()) == 1
    assert ctx.http.get(f"{URL}/active", params={"doc_type": "pmk"}).json() == []


def test_rocan_can_read_the_active_list_too(ctx):
    _doc(ctx.db, ReferenceDocumentStatus.ACTIVE, "a" * 64)

    assert len(ctx.http.get(f"{URL}/active").json()) == 1


def test_a_satker_cannot_change_anything_or_read_the_management_views(ctx):
    ctx.user.role = UserRole.SATKER
    doc = _doc(ctx.db, ReferenceDocumentStatus.ACTIVE, "a" * 64)
    update = {"title": "Baru", "doc_type": "renstra", "validity": "berlaku"}

    forbidden = [
        ctx.http.get(URL), ctx.http.get(f"{URL}/{doc.id}"),
        ctx.http.post(URL, data=FORM, files=PDF),
        ctx.http.put(f"{URL}/{doc.id}", json=update),
        ctx.http.delete(f"{URL}/{doc.id}"),
        ctx.http.post(f"{URL}/{doc.id}/reingest"),
        ctx.http.post(f"{URL}/{doc.id}/deactivate"),
        ctx.http.post(f"{URL}/{doc.id}/activate"),
    ]

    assert [r.status_code for r in forbidden] == [403] * len(forbidden)
    assert doc.id in ctx.db.docs and doc.status == ReferenceDocumentStatus.ACTIVE and doc.title == "Renstra"
    assert ctx.enqueued == [] and ctx.qdrant == [] and ctx.storage.deleted == []
