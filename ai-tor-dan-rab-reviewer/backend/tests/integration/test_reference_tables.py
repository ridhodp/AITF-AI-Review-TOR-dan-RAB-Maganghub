"""Tabel SBM/BAS di halaman Dokumen Acuan ke PostgreSQL sungguhan: unggah, ekstrak, aktifkan (mengganti versi lama), hapus.

Ekstraktor Tim A diganti hasil karangan; yang diuji alur versi dan tabel yang dipakai pemeriksaan IV.B/IV.C.
"""
import json
from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.api import reference_tables as api
from app.core.config import settings
from app.core.database import get_db
from app.core.rbac import get_current_user
from app.main import app
from app.models.reference_table import ReferenceTable, ReferenceTableStatus, ReferenceTableType
from app.models.user import User, UserRole
from app.services.file_storage import LocalFileStorageService, get_file_storage_service
from app.services.reference_tables.builtin import RULES_DIR
from app.services.reference_tables.extraction import Extracted, ExtractionError
from app.services.reference_tables.versions import tables_in_use
from app.tasks import reference_table_task as task
from tests.paths import API

pytestmark = pytest.mark.integration

URL = f"{API}/reference-tables"
WARNING = {"kode": "judul_tanpa_tarif", "judul": "Judul tanpa tarif", "penjelasan": "…", "jumlah": 1,
           "lokasi": ["31.1.a Menteri"], "halaman": [20]}


def sbm_rows(amount):
    return [{"values": {"no": "9.1.b", "uraian": "Honorarium Narasumber › Eselon I", "satuan": "OJ", "besaran": amount},
             "source_page": 6},
            {"values": {"no": "31.1.1", "uraian": "Paket Rapat › ACEH", "satuan": "OP", "besaran": "485.000"},
             "source_page": 20}]


@pytest.fixture
def env(db_session, tmp_path, monkeypatch):
    rocan = User(username=f"R{uuid4().hex[:12]}", hashed_password="x", role=UserRole.ROCAN)
    db_session.add(rocan)
    db_session.flush()
    state = {"user": rocan, "sent": [], "extract": lambda pdf, year: Extracted({"sbm": year}, sbm_rows("1.400.000"), [WARNING])}
    monkeypatch.setattr(settings, "FILE_STORAGE_PATH", str(tmp_path))
    monkeypatch.setattr(api.celery_app, "send_task", lambda name, args: state["sent"].append((name, args)))
    monkeypatch.setattr(task, "extract_sbm", lambda pdf, year: state["extract"](pdf, year))
    monkeypatch.setattr(task, "extract_bas", lambda pdf: Extracted({"segments": []}, [
        {"values": {"kode_akun": "521211", "uraian": "Belanja Bahan"}, "source_page": 170}], []))
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_user] = lambda: state["user"]
    app.dependency_overrides[get_file_storage_service] = lambda: LocalFileStorageService(str(tmp_path))
    try:
        yield TestClient(app), state, db_session
    finally:
        for dependency in (get_db, get_current_user, get_file_storage_service):
            app.dependency_overrides.pop(dependency, None)


def upload(client, table_type="sbm", year=2027, basis="KMK 296/2026", content=None, filename="sbm.pdf"):
    data = {"table_type": table_type, "legal_basis": basis}
    if year is not None:
        data["fiscal_year"] = str(year)
    content = content or b"%PDF-1.7 " + uuid4().bytes
    return client.post(URL, data=data, files={"file": (filename, content, "application/pdf")})


def draft(env, **kwargs):
    client, _state, db = env
    response = upload(client, **kwargs)
    assert response.status_code == 202, response.text
    task.process(db, UUID(response.json()["id"]))
    return response.json()["id"]


def listed(client):
    return {item["id"]: item for item in client.get(URL).json()}


def test_an_uploaded_sbm_pdf_is_queued_then_becomes_a_draft_with_rows_and_warnings(env):
    client, state, db = env

    response = upload(client)
    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "pending" and body["fiscal_year"] == 2027 and body["is_builtin"] is False
    assert state["sent"] == [("reference_table.extract", [body["id"]])]

    task.process(db, UUID(body["id"]))

    detail = client.get(f"{URL}/{body['id']}").json()
    assert detail["status"] == "draft" and detail["row_count"] == 2 and detail["warnings"] == [WARNING]
    rows = client.get(f"{URL}/{body['id']}/rows")
    assert rows.headers["X-Total-Count"] == "2" and rows.json()[0] == sbm_rows("1.400.000")[0]
    table = db.get(ReferenceTable, UUID(body["id"]))
    assert json.loads(LocalFileStorageService().get_file(table.json_storage_key)) == {"sbm": 2027}
    assert client.get(f"{URL}/{body['id']}/file").content.startswith(b"%PDF-")
    # Draf belum dipakai pemeriksaan.
    assert all(t.version_id is None for t in tables_in_use(db))


def test_a_failed_extraction_keeps_the_message_for_rocan_and_can_be_deleted(env, tmp_path):
    client, state, db = env

    def fail(pdf, year):
        raise ExtractionError("Tidak ada tarif yang terbaca dari PDF ini.")

    state["extract"] = fail
    table_id = draft(env)

    failed = client.get(f"{URL}/{table_id}").json()
    assert failed["status"] == "failed" and failed["error_message"] == "Tidak ada tarif yang terbaca dari PDF ini."
    assert client.delete(f"{URL}/{table_id}").status_code == 204
    assert db.get(ReferenceTable, UUID(table_id)) is None and not list((tmp_path / "reference_tables").iterdir())


def test_an_unexpected_error_does_not_leak_details(env):
    client, state, _db = env
    state["extract"] = lambda pdf, year: {}["/app/storage/rahasia"]

    failed = client.get(f"{URL}/{draft(env)}").json()

    assert failed["status"] == "failed" and "KeyError" in failed["error_message"] and "/app" not in failed["error_message"]


def stored(tmp_path):
    return sorted(path.name for path in (tmp_path / "reference_tables").iterdir())


def test_activating_hides_the_builtin_table_and_deleting_the_upload_brings_it_back(env):
    client, _state, db = env
    table_id = draft(env)
    assert listed(client)["bawaan-sbm-2027"]["status"] == "active"  # tabel yang dipakai tetap tampil di samping draf

    active = client.post(f"{URL}/{table_id}/activate").json()

    assert active["status"] == "active" and active["replacement"] == "SBM 2027 (KMK 296/2026, bawaan sistem)"
    assert "bawaan-sbm-2027" not in listed(client)
    assert client.get(f"{URL}/bawaan-sbm-2027").status_code == 404
    used = {t.key: t for t in tables_in_use(db)}
    assert used[("sbm", 2027)].version_id == table_id and used[("sbm", 2027)].legal_basis == "KMK 296/2026"
    assert used[("sbm", 2026)].path == RULES_DIR / "sbm_2026.json"

    assert client.delete(f"{URL}/{table_id}").status_code == 204

    assert listed(client)["bawaan-sbm-2027"]["status"] == "active"
    assert {t.key: t.version_id for t in tables_in_use(db)}[("sbm", 2027)] is None


def test_activating_a_new_version_deletes_the_old_one_with_its_files(env, tmp_path):
    client, _state, db = env
    old = draft(env, basis="KMK lama")
    client.post(f"{URL}/{old}/activate")
    old_files = stored(tmp_path)
    new = draft(env, basis="KMK baru")
    listing = client.get(URL).json()
    # Calon pengganti tampil di atas tabel yang sedang dipakai; tahun lain dan BAS menyusul.
    assert [item["id"] for item in listing[:3]] == [new, old, "bawaan-sbm-2026"]

    assert client.post(f"{URL}/{new}/activate").json()["status"] == "active"

    assert db.get(ReferenceTable, UUID(old)) is None
    assert not set(old_files) & set(stored(tmp_path)) and len(stored(tmp_path)) == 2  # PDF dan JSON versi baru
    assert {t.key: t.version_id for t in tables_in_use(db)}[("sbm", 2027)] == new


def test_a_new_upload_replaces_the_unactivated_draft_of_the_same_year(env, tmp_path):
    client, _state, db = env
    first = draft(env, basis="KMK lama")
    other_year = draft(env, year=2028)

    second = upload(client, basis="KMK baru")

    assert second.status_code == 202
    assert db.get(ReferenceTable, UUID(first)) is None and db.get(ReferenceTable, UUID(other_year)) is not None
    assert len(stored(tmp_path)) == 3  # PDF baru, serta PDF dan JSON draf 2028


def test_a_new_upload_waits_for_the_previous_one_still_being_extracted(env):
    client, _state, _db = env
    assert upload(client).status_code == 202

    waiting = upload(client)

    assert waiting.status_code == 409 and "masih diproses" in waiting.json()["detail"]


def test_a_year_without_a_builtin_table_names_the_sbm_checklist_rab_falls_back_to(env):
    client, _state, _db = env
    table_id = draft(env, year=2028, basis="PMK 1/2027")

    active = client.post(f"{URL}/{table_id}/activate").json()

    assert active["replacement"] == "SBM 2027 (KMK 296/2026, bawaan sistem); tidak ada SBM 2028 lain"


def test_bas_has_no_year_and_replaces_the_builtin_bas(env):
    client, _state, db = env
    table_id = draft(env, table_type="bas", year=2027, basis="KEP-331/PB/2021")

    active = client.post(f"{URL}/{table_id}/activate").json()

    assert active["fiscal_year"] is None and active["replacement"] == "BAS (KEP-331/PB/2021, bawaan sistem)"
    assert "bawaan-bas" not in listed(client)
    assert {t.key: t.version_id for t in tables_in_use(db)}[("bas", None)] == table_id
    assert client.get(f"{URL}/{table_id}/rows").json()[0]["values"] == {"kode_akun": "521211", "uraian": "Belanja Bahan"}


def test_builtin_tables_cannot_be_activated_or_deleted_and_only_drafts_activate(env):
    client, _state, _db = env
    table_id = draft(env)
    client.post(f"{URL}/{table_id}/activate")

    assert client.post(f"{URL}/{table_id}/activate").status_code == 409  # sudah aktif
    assert client.post(f"{URL}/bawaan-sbm-2026/activate").status_code == 409
    assert client.delete(f"{URL}/bawaan-sbm-2026").status_code == 409
    assert client.post(f"{URL}/{table_id}/deactivate").status_code in (404, 405)  # tidak ada lagi
    assert client.get(f"{URL}/{uuid4()}").status_code == 404 and client.get(f"{URL}/bawaan-sbm-1999").status_code == 404


def test_pending_tables_cannot_be_activated_or_deleted(env):
    client, _state, _db = env
    table_id = upload(client).json()["id"]

    assert client.post(f"{URL}/{table_id}/activate").status_code == 409
    assert client.delete(f"{URL}/{table_id}").status_code == 409


@pytest.mark.parametrize("kwargs, status, detail", [
    ({"year": None}, 422, "Tahun anggaran wajib diisi untuk SBM"),
    ({"filename": "sbm.xlsx"}, 422, "File harus berformat PDF"),
    ({"content": b"PK\x03\x04 bukan pdf"}, 422, "Isi file tidak sesuai dengan formatnya"),
    ({"basis": "   "}, 422, "Dasar hukum wajib diisi"),
])
def test_invalid_uploads_are_rejected(env, kwargs, status, detail):
    response = upload(env[0], **kwargs)

    assert response.status_code == status and response.json()["detail"] == detail


def test_the_same_pdf_for_the_same_table_is_a_duplicate(env):
    client, _state, _db = env
    content = b"%PDF-1.7 sama"
    first = upload(client, content=content).json()

    duplicate = upload(client, content=content)

    assert duplicate.status_code == 409 and duplicate.json()["id"] == first["id"]
    assert upload(client, year=2028, content=content).status_code == 202  # tahun lain: tabel lain


def test_builtin_tables_are_listed_with_their_rows_and_can_be_searched(env):
    client, _state, _db = env

    items = client.get(URL).json()

    builtin = [item for item in items if item["is_builtin"]]
    assert [item["id"] for item in builtin] == ["bawaan-sbm-2027", "bawaan-sbm-2026", "bawaan-bas"]
    assert all(item["status"] == "active" and item["row_count"] > 100 for item in builtin)
    found = client.get(f"{URL}/bawaan-sbm-2026/rows", params={"search": "  NARASUMBER ", "limit": 2})
    assert int(found.headers["X-Total-Count"]) > 2 and len(found.json()) == 2
    assert all("narasumber" in row["values"]["uraian"].casefold() for row in found.json())


def test_searching_uploaded_rows_treats_wildcards_literally(env):
    client, _state, _db = env
    table_id = draft(env)

    assert len(client.get(f"{URL}/{table_id}/rows", params={"search": "aceh"}).json()) == 1
    assert client.get(f"{URL}/{table_id}/rows", params={"search": "%"}).json() == []


def as_role(state, role):
    state["user"] = User(username=f"U{uuid4().hex[:12]}", hashed_password="x", role=role)


def test_satker_reads_only_the_tables_in_use(env, tmp_path):
    client, state, _db = env
    active = draft(env, basis="KMK aktif")
    client.post(f"{URL}/{active}/activate")
    candidate = draft(env, basis="KMK calon")
    bas = draft(env, table_type="bas", year=None, basis="KEP BAS", filename="bas.pdf")
    as_role(state, UserRole.SATKER)

    shown = listed(client)

    assert set(shown) == {active, "bawaan-sbm-2026", "bawaan-bas"}
    assert client.get(f"{URL}/{active}").json()["legal_basis"] == "KMK aktif"
    assert len(client.get(f"{URL}/{active}/rows").json()) == 2
    assert client.get(f"{URL}/{active}/file").content.startswith(b"%PDF-")
    assert len(client.get(f"{URL}/bawaan-bas/rows", params={"limit": 1}).json()) == 1
    for hidden in (candidate, bas):
        for path in ("", "/rows", "/file"):
            assert client.get(f"{URL}/{hidden}{path}").status_code == 404


def test_only_rocan_uploads_activates_and_deletes(env):
    client, state, _db = env
    table_id = draft(env)

    for role in (UserRole.SATKER, UserRole.SUPER_ADMIN):
        as_role(state, role)
        assert upload(client).status_code == 403
        assert client.post(f"{URL}/{table_id}/activate").status_code == 403
        assert client.delete(f"{URL}/{table_id}").status_code == 403
    assert client.get(URL).status_code == 403  # super admin tidak membaca tabel acuan


@pytest.mark.parametrize("statuses", [(ReferenceTableStatus.ACTIVE, ReferenceTableStatus.ACTIVE),
                                      (ReferenceTableStatus.DRAFT, ReferenceTableStatus.FAILED)])
def test_the_database_allows_one_active_and_one_candidate_per_type_and_year(env, statuses):
    _client, state, db = env
    now = datetime.now(timezone.utc)

    def add(status, year=None):
        db.add(ReferenceTable(table_type=ReferenceTableType.BAS, fiscal_year=year, legal_basis="KEP", created_by=state["user"].id,
                              status=status, activated_at=now))
        db.flush()

    add(ReferenceTableStatus.ACTIVE, year=2026)
    add(ReferenceTableStatus.DRAFT)
    add(ReferenceTableStatus.ACTIVE)  # aktif dan calon pengganti boleh berdampingan
    add(statuses[0], year=2027)
    with pytest.raises(IntegrityError):
        add(statuses[1], year=2027)


def test_a_worker_restart_marks_unfinished_extractions_as_failed(env):
    client, _state, db = env
    table_id = upload(client).json()["id"]
    db.get(ReferenceTable, UUID(table_id)).status = ReferenceTableStatus.PROCESSING
    db.flush()

    assert task.fail_processing(db, task.RESTART_MESSAGE) == 1

    assert client.get(f"{URL}/{table_id}").json()["error_message"] == task.RESTART_MESSAGE


def test_a_worker_start_requeues_uploads_whose_message_was_lost(env, monkeypatch):
    client, _state, db = env
    waiting = upload(client).json()["id"]
    done = draft(env, year=2028)
    sent = []
    monkeypatch.setattr(task.celery_app, "send_task", lambda name, args: sent.append((name, args)))

    assert task.requeue_pending(db) == [waiting]

    assert sent == [("reference_table.extract", [waiting])]
    assert client.get(f"{URL}/{done}").json()["status"] == "draft"


def test_a_duplicate_message_does_not_extract_a_table_twice(env):
    client, state, db = env
    table_id = draft(env)
    calls = []
    state["extract"] = lambda pdf, year: calls.append(pdf)

    task.process(db, UUID(table_id))

    assert calls == [] and client.get(f"{URL}/{table_id}").json()["status"] == "draft"
