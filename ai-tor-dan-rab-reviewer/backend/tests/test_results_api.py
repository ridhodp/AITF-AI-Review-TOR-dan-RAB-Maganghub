"""GET /result, PATCH /result/final, GET /result/history, POST /finalize (task 18, kontrak §3.6)."""
import copy
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import results as results_api
from app.core.database import get_db
from app.core.rbac import get_current_user
from app.models.category import Category
from app.models.hasil_review import FinalCategory, FinalDecision
from app.models.review_request import ReviewRequest, ReviewRequestStatus
from app.models.user import UserRole
from tests.paths import API

SESUAI = "Sesuai"
REVISI = "Tidak Sesuai atau perlu revisi"
GAGAL = "Terjadi Kesalahan pada proses"

OWNER_ID = uuid4()
ITEM_A = str(uuid4())
ITEM_B = str(uuid4())


def make_hasil_ai():
    return {
        "items": [
            {"item_id": ITEM_A, "display_code": "I.F.1", "status": SESUAI, "explanation": "Ada latar belakang",
             "evidence": [{"source": "tor", "page": 1, "quote": "Latar Belakang"}], "error_reason": None},
            {"item_id": ITEM_B, "display_code": "I.F.2", "status": GAGAL, "explanation": "",
             "evidence": [], "error_reason": "Hasil Lapis A tidak tersedia (jalur fallback)"},
        ],
        "screening_2": {"claimed_category": "K2", "recommended_category": "K2", "status": SESUAI},
        "generated_at": "2026-11-01T00:00:00Z",
    }


class FakeDB:
    def __init__(self, request):
        self.request = request
        self.locked = []
        self.commits = 0

    def get(self, model, key, **kwargs):
        if model is Category and key in {"K1", "K2", "K3", "K4"}:
            return Category(code=key, is_active=True)
        if model is ReviewRequest and key == self.request.id:
            if kwargs.get("with_for_update"):
                self.locked.append(key)
            return self.request
        return None

    def flush(self):
        pass

    def commit(self):
        self.commits += 1

    def refresh(self, obj):
        pass


@pytest.fixture
def setup():
    request = SimpleNamespace(id=uuid4(), satker_id=OWNER_ID, status=ReviewRequestStatus.SIAP_DIVERIFIKASI, hasil_review=None)
    hasil_ai = make_hasil_ai()
    run = SimpleNamespace(id=uuid4(), checklist_version_id=uuid4(), extraction_path="team1",
                          provenance={"llm_model": "uji", "prompt_version": "1"})
    hasil = SimpleNamespace(
        id=uuid4(), review_request_id=request.id, run=run,
        hasil_ai=hasil_ai, hasil_final=copy.deepcopy(hasil_ai), final_revision=0, final_category=None,
        decision=None, finalized_at=None, finalized_by=None, edit_history=[],
    )
    request.hasil_review = hasil
    db = FakeDB(request)
    state = {"user": SimpleNamespace(id=uuid4(), role=UserRole.ROCAN)}

    app = FastAPI()
    app.include_router(results_api.router, prefix=API)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: state["user"]

    def login_as(role, user_id=None):
        state["user"] = SimpleNamespace(id=user_id or uuid4(), role=role)

    return SimpleNamespace(client=TestClient(app), request=request, hasil=hasil, db=db, login_as=login_as,
                           url=f"{API}/review-requests/{request.id}/result")


def patch(s, body):
    return s.client.patch(f"{s.url}/final", json=body)


def finalize_in_place(hasil):
    hasil.decision = FinalDecision.SELESAI_REVISI
    hasil.final_category = FinalCategory.K2
    hasil.finalized_at = datetime(2026, 11, 2, tzinfo=timezone.utc)


# --- GET /result ---------------------------------------------------------------

def test_rocan_sees_ai_and_final_side_by_side(setup):
    response = setup.client.get(setup.url)

    assert response.status_code == 200
    body = response.json()
    assert body["hasil_ai"]["screening_2"]["recommended_category"] == "K2"
    assert body["provenance"] == {"llm_model": "uji", "prompt_version": "1"}
    assert body["hasil_final"]["revision"] == 0
    assert body["hasil_final"]["updated_by"] is None
    assert [i["item_id"] for i in body["hasil_final"]["items"]] == [ITEM_A, ITEM_B]


@pytest.mark.parametrize("display", ["semua", "dikutip"])
def test_rocan_sees_the_search_references_only_when_set_to_show_them_all_and_the_stored_result_keeps_them(setup, monkeypatch,
                                                                                                        display):
    references = [{"code": "R1", "title": "Renstra", "cited": True}, {"code": "R2", "title": "PKPN", "cited": False}]
    for result in (setup.hasil.hasil_ai, setup.hasil.hasil_final):
        result["items"][0]["references"] = references
        result["screening_2"]["references"] = references
    monkeypatch.setattr(results_api.settings, "RAG_REFERENCES_DISPLAY", display)

    body = setup.client.get(setup.url).json()

    shown = [body["hasil_ai"]["items"][0], body["hasil_ai"]["screening_2"], body["hasil_final"]["items"][0]]
    assert [part.get("references") for part in shown] == [references if display == "semua" else None] * 3
    assert body["hasil_ai"]["items"][0]["evidence"] == [{"source": "tor", "page": 1, "quote": "Latar Belakang"}]
    assert setup.hasil.hasil_ai["items"][0]["references"] == references  # data tersimpan tidak ikut disaring
    assert setup.hasil.hasil_ai["screening_2"]["references"] == references


def test_satker_owner_sees_ai_result_before_verification(setup):
    setup.login_as(UserRole.SATKER, OWNER_ID)

    body = setup.client.get(setup.url).json()

    assert body["verified"] is False
    assert body["decision"] is None and body["finalized_at"] is None
    assert body["hasil_final"]["final_category"] is None
    items = {i["item_id"]: i for i in body["hasil_final"]["items"]}
    assert items[ITEM_A]["status"] == SESUAI
    # alasan teknis tidak sampai ke Satker
    assert items[ITEM_B]["error_reason"] == "Butir ini belum dapat diperiksa secara otomatis."
    assert "provenance" not in body and "hasil_ai" not in body


def test_satker_gets_the_checklist_question_of_each_item_before_and_after_finalization(setup):
    setup.hasil.run.checklist_version = SimpleNamespace(screening_1_items=[
        {"item_id": ITEM_A, "criterion": "Apakah TOR memuat latar belakang?"}, {"item_id": "lain", "criterion": "Bukan butir hasil ini"},
        {"item_id": ITEM_B, "criterion": "  "}])
    setup.login_as(UserRole.SATKER, OWNER_ID)

    for _ in range(2):
        items = {i["item_id"]: i for i in setup.client.get(setup.url).json()["hasil_final"]["items"]}
        assert items[ITEM_A]["criterion"] == "Apakah TOR memuat latar belakang?"
        assert "criterion" not in items[ITEM_B]  # pertanyaan kosong tidak dikirim
        finalize_in_place(setup.hasil)


def test_satker_gets_the_ai_category_recommendation_with_its_evidence_but_not_the_checks(setup):
    setup.hasil.hasil_ai["screening_2"].update(explanation="Ciri K2 terbukti.", evidence=[{"source": "tor", "quote": "x"}],
                                               checked=[{"code": "K1", "lolos": False}],
                                               references=[{"code": "R1", "category": "K1", "title": "PKPN", "cited": False}])
    setup.login_as(UserRole.SATKER, OWNER_ID)

    for _ in range(2):  # sebelum dan sesudah finalisasi
        assert setup.client.get(setup.url).json()["ai_category"] == {
            "claimed_category": "K2", "recommended_category": "K2", "status": SESUAI, "explanation": "Ciri K2 terbukti.",
            "evidence": [{"source": "tor", "quote": "x"}]}
        finalize_in_place(setup.hasil)


def test_a_failed_ai_category_reaches_satker_as_a_plain_sentence(setup):
    setup.hasil.hasil_ai["screening_2"] = {"claimed_category": "K2", "recommended_category": None, "status": GAGAL,
                                           "explanation": "", "error_reason": "Tim B: timeout"}
    setup.login_as(UserRole.SATKER, OWNER_ID)

    category = setup.client.get(setup.url).json()["ai_category"]

    assert category["recommended_category"] is None and category["explanation"] == "Kategori belum dapat ditentukan secara otomatis."
    assert "error_reason" not in category and category["evidence"] == []


def test_satker_sees_ai_result_not_unfinished_rocan_edits(setup):
    setup.hasil.hasil_final["items"][0]["explanation"] = "suntingan ROCAN yang belum final"
    setup.login_as(UserRole.SATKER, OWNER_ID)

    body = setup.client.get(setup.url).json()

    assert body["hasil_final"]["items"][0]["explanation"] == "Ada latar belakang"


def test_satker_gets_404_while_review_not_ready(setup):
    setup.request.status = ReviewRequestStatus.DALAM_PROSES
    setup.login_as(UserRole.SATKER, OWNER_ID)

    response = setup.client.get(setup.url)

    assert response.status_code == 404
    assert response.json()["detail"] == "Hasil review belum tersedia"


def test_satker_owner_sees_only_final_result_after_finalization(setup):
    finalize_in_place(setup.hasil)
    setup.login_as(UserRole.SATKER, OWNER_ID)

    body = setup.client.get(setup.url).json()

    assert set(body) == {"review_request_id", "verified", "hasil_final", "decision", "finalized_at", "finalization_note", "ai_category"}
    assert body["verified"] is True
    assert body["decision"] == "selesai_revisi"
    assert body["hasil_final"]["final_category"] == "K2"


def test_other_satker_gets_404_and_super_admin_gets_403(setup):
    finalize_in_place(setup.hasil)
    setup.login_as(UserRole.SATKER)
    assert setup.client.get(setup.url).status_code == 404
    setup.login_as(UserRole.SUPER_ADMIN)
    assert setup.client.get(setup.url).status_code == 403


def test_request_without_result_returns_404(setup):
    setup.request.hasil_review = None

    response = setup.client.get(setup.url)

    assert response.status_code == 404
    assert response.json()["detail"] == "Hasil review belum tersedia"


# --- PATCH /result/final ---------------------------------------------------------

def item_a(s):
    return s.hasil.hasil_final["items"][0]


def test_rocan_assessment_differing_from_ai_needs_a_note_and_keeps_ai(setup):
    ai_before = copy.deepcopy(setup.hasil.hasil_ai)

    response = patch(setup, {"expected_revision": 0, "items": [
        {"item_id": ITEM_A, "status": REVISI, "rocan_note": "  Dasar hukum tidak ada  "},
    ]})

    assert response.status_code == 200, response.text
    item = response.json()["hasil_final"]["items"][0]
    assert (item["status"], item["checked"], item["rocan_note"]) == (REVISI, True, "Dasar hukum tidak ada")
    assert item["explanation"] == "Ada latar belakang"  # tulisan AI tidak tersentuh
    assert response.json()["hasil_final"]["revision"] == 1
    assert setup.hasil.hasil_ai == ai_before
    assert setup.db.locked == [setup.request.id]
    assert setup.db.commits == 1
    assert {(e.field, e.old_value, e.new_value, e.change_reason) for e in setup.hasil.edit_history} == {
        ("status", SESUAI, REVISI, "Dasar hukum tidak ada"),
        ("checked", None, True, "Dasar hukum tidak ada"),
        ("rocan_note", None, "Dasar hukum tidak ada", None),
    }


def test_differing_from_ai_without_a_note_is_rejected_and_nothing_changes(setup):
    response = patch(setup, {"expected_revision": 0, "items": [{"item_id": ITEM_A, "status": REVISI}]})

    assert response.status_code == 422
    assert "rocan_note" in response.json()["detail"]
    assert setup.hasil.final_revision == 0
    assert item_a(setup)["status"] == SESUAI and "checked" not in item_a(setup)
    assert setup.db.commits == 0


def test_agreeing_with_ai_marks_the_item_checked_without_a_note(setup):
    response = patch(setup, {"expected_revision": 0, "items": [{"item_id": ITEM_A, "status": SESUAI}]})

    assert response.status_code == 200, response.text
    assert response.json()["hasil_final"]["revision"] == 1
    assert setup.request.status == ReviewRequestStatus.SIAP_DIVERIFIKASI  # draf, belum difinalisasi
    [entry] = setup.hasil.edit_history
    assert (entry.item_id, entry.field, entry.old_value, entry.new_value) == (UUID(ITEM_A), "checked", None, True)


def test_note_cannot_be_removed_while_assessment_differs_from_ai(setup):
    patch(setup, {"expected_revision": 0, "items": [{"item_id": ITEM_A, "status": REVISI, "rocan_note": "alasan"}]})

    cleared = patch(setup, {"expected_revision": 1, "items": [{"item_id": ITEM_A, "rocan_note": ""}]})
    back_to_ai = patch(setup, {"expected_revision": 1, "items": [{"item_id": ITEM_A, "status": SESUAI, "rocan_note": None}]})

    assert cleared.status_code == 422
    assert back_to_ai.status_code == 200, back_to_ai.text
    assert back_to_ai.json()["hasil_final"]["items"][0]["rocan_note"] is None


def test_note_alone_can_be_saved_without_assessing(setup):
    response = patch(setup, {"expected_revision": 0, "items": [{"item_id": ITEM_A, "rocan_note": "Cek ulang hal. 3"}]})

    assert response.status_code == 200
    item = response.json()["hasil_final"]["items"][0]
    assert (item["rocan_note"], item.get("checked")) == ("Cek ulang hal. 3", None)


def test_item_the_ai_failed_on_can_be_assessed_without_a_note_and_clears_error_reason(setup):
    response = patch(setup, {"expected_revision": 0, "items": [{"item_id": ITEM_B, "status": SESUAI}]})

    assert response.status_code == 200, response.text
    item = response.json()["hasil_final"]["items"][1]
    assert (item["status"], item["checked"], item["error_reason"]) == (SESUAI, True, None)
    assert "error_reason" in {e.field for e in setup.hasil.edit_history}


def test_stale_revision_returns_409(setup):
    setup.hasil.final_revision = 2

    response = patch(setup, {"expected_revision": 1, "items": [{"item_id": ITEM_A, "rocan_note": "x"}]})

    assert response.status_code == 409
    assert "muat ulang" in response.json()["detail"]


@pytest.mark.parametrize("status", [
    ReviewRequestStatus.DALAM_PROSES, ReviewRequestStatus.SELESAI_REVISI, ReviewRequestStatus.SELESAI_DISETUJUI,
])
def test_edit_outside_siap_diverifikasi_returns_409(setup, status):
    setup.request.status = status

    response = patch(setup, {"expected_revision": 0, "items": [{"item_id": ITEM_A, "rocan_note": "x"}]})

    assert response.status_code == 409


def test_unknown_item_returns_422(setup):
    response = patch(setup, {"expected_revision": 0, "items": [{"item_id": str(uuid4()), "rocan_note": "x"}]})

    assert response.status_code == 422


@pytest.mark.parametrize("body", [
    {"expected_revision": 0},
    {"expected_revision": 0, "items": [{"item_id": ITEM_A, "rocan_note": "a"}, {"item_id": ITEM_A, "rocan_note": "b"}]},
    {"expected_revision": 0, "items": [{"item_id": ITEM_A}]},
    {"expected_revision": 0, "items": [{"item_id": ITEM_A, "status": None}]},
    {"expected_revision": 0, "items": [{"item_id": ITEM_A, "status": "Lumayan"}]},
    # Status ROCAN hanya Sesuai atau Tidak Sesuai.
    {"expected_revision": 0, "items": [{"item_id": ITEM_A, "status": GAGAL, "rocan_note": "catatan ada"}]},
    # Tulisan AI tidak bisa diubah ROCAN; tanda lama terima/tolak sudah tidak ada.
    {"expected_revision": 0, "items": [{"item_id": ITEM_A, "explanation": "x"}]},
    {"expected_revision": 0, "items": [{"item_id": ITEM_A, "recommendation": "x"}]},
    {"expected_revision": 0, "items": [{"item_id": ITEM_A, "evidence": []}]},
    {"expected_revision": 0, "items": [{"item_id": ITEM_A, "review": "diterima"}]},
    {"expected_revision": 0, "items": [{"item_id": ITEM_A, "rocan_note": "x" * 5001}]},
    {"expected_revision": -1, "items": [{"item_id": ITEM_A, "rocan_note": "x"}]},
    {"expected_revision": 0, "items": [{"item_id": ITEM_A, "hasil_ai": {}}]},
])
def test_malformed_bodies_return_422(setup, body):
    assert patch(setup, body).status_code == 422


def test_unchanged_values_do_not_bump_revision_or_history(setup):
    patch(setup, {"expected_revision": 0, "items": [{"item_id": ITEM_A, "status": SESUAI, "rocan_note": "ok"}]})

    response = patch(setup, {"expected_revision": 1, "items": [{"item_id": ITEM_A, "status": SESUAI, "rocan_note": " ok "}]})

    assert response.status_code == 200
    assert response.json()["hasil_final"]["revision"] == 1
    assert len(setup.hasil.edit_history) == 2


def test_satker_sees_rocan_note_but_not_work_marks_after_finalization(setup):
    patch(setup, {"expected_revision": 0, "items": [{"item_id": ITEM_A, "status": REVISI, "rocan_note": "Tambah dasar hukum"}]})
    item_a(setup)["review"] = "diterima"  # tanda lama dari versi sebelumnya
    item_a(setup)["needs_check"] = "Bukti kutipan tidak ditemukan di TOR"
    item_a(setup)["references"] = [{"code": "R1", "title": "Renstra", "cited": False}]
    finalize_in_place(setup.hasil)
    setup.login_as(UserRole.SATKER, OWNER_ID)

    items = setup.client.get(setup.url).json()["hasil_final"]["items"]

    assert (items[0]["status"], items[0]["rocan_note"]) == (REVISI, "Tambah dasar hukum")
    assert all(not {"checked", "review", "needs_check", "references"} & item.keys() for item in items)


def test_final_category_change_is_recorded_without_item(setup):
    response = patch(setup, {"expected_revision": 0, "final_category": "K3"})

    assert response.json()["hasil_final"]["final_category"] == "K3"
    [entry] = setup.hasil.edit_history
    assert (entry.item_id, entry.field, entry.old_value, entry.new_value) == (None, "final_category", None, "K3")


def test_category_note_is_saved_recorded_and_cleared(setup):
    saved = patch(setup, {"expected_revision": 0, "category_note": "  Ciri K3 terbukti di Latar Belakang  "})

    assert saved.status_code == 200, saved.text
    assert saved.json()["hasil_final"]["category_note"] == "Ciri K3 terbukti di Latar Belakang"
    entry = setup.hasil.edit_history[-1]
    assert (entry.item_id, entry.field, entry.old_value, entry.new_value) == (
        None, "category_note", None, "Ciri K3 terbukti di Latar Belakang")

    same = patch(setup, {"expected_revision": 1, "category_note": "Ciri K3 terbukti di Latar Belakang"})
    assert same.json()["hasil_final"]["revision"] == 1  # tidak berubah, tidak menaikkan revisi

    cleared = patch(setup, {"expected_revision": 1, "category_note": "  "})
    assert cleared.json()["hasil_final"]["category_note"] is None and cleared.json()["hasil_final"]["revision"] == 2


def test_satker_sees_the_category_note_after_finalization(setup):
    assess_failed_items(setup)
    patch(setup, {"expected_revision": 0, "final_category": "K3", "category_note": "Ciri K3 terbukti"})
    finalize(setup, {"decision": "selesai_disetujui"})
    setup.login_as(UserRole.SATKER, OWNER_ID)

    assert setup.client.get(setup.url).json()["hasil_final"]["category_note"] == "Ciri K3 terbukti"


def test_updated_by_reflects_last_editor(setup):
    editor = uuid4()
    setup.login_as(UserRole.ROCAN, editor)

    body = patch(setup, {"expected_revision": 0, "items": [{"item_id": ITEM_A, "rocan_note": "x"}]}).json()

    assert body["hasil_final"]["updated_by"] == str(editor)


@pytest.mark.parametrize("role", [UserRole.SATKER, UserRole.SUPER_ADMIN])
def test_only_rocan_can_edit(setup, role):
    setup.login_as(role, OWNER_ID)

    assert patch(setup, {"expected_revision": 0, "items": [{"item_id": ITEM_A, "rocan_note": "x"}]}).status_code == 403


# --- GET /result/history ---------------------------------------------------------

def test_history_lists_edits_in_revision_order(setup):
    patch(setup, {"expected_revision": 0, "items": [{"item_id": ITEM_A, "rocan_note": "satu"}]})
    patch(setup, {"expected_revision": 1, "final_category": "K1"})

    response = setup.client.get(f"{setup.url}/history")

    assert response.status_code == 200
    assert [(e["revision"], e["field"], e["new"]) for e in response.json()] == [
        (1, "rocan_note", "satu"), (2, "final_category", "K1"),
    ]


@pytest.mark.parametrize("role", [UserRole.SATKER, UserRole.SUPER_ADMIN])
def test_history_is_rocan_only(setup, role):
    setup.login_as(role, OWNER_ID)

    assert setup.client.get(f"{setup.url}/history").status_code == 403


# --- POST /finalize --------------------------------------------------------------

def finalize(s, body):
    return s.client.post(f"{API}/review-requests/{s.request.id}/finalize", json=body)


def assess_failed_items(s):
    """ITEM_B gagal dinilai AI; finalisasi baru boleh setelah ROCAN menilainya."""
    s.hasil.hasil_final["items"][1].update(status=SESUAI, checked=True, error_reason=None)


def test_finalize_is_refused_while_an_item_the_ai_failed_on_is_unassessed(setup):
    response = finalize(setup, {"decision": "selesai_revisi", "final_category": "K2"})

    assert response.status_code == 422
    assert "I.F.2" in response.json()["detail"]
    assert setup.request.status == ReviewRequestStatus.SIAP_DIVERIFIKASI
    assert setup.hasil.decision is None and setup.hasil.edit_history == []


@pytest.mark.parametrize("decision, status", [
    ("selesai_revisi", ReviewRequestStatus.SELESAI_REVISI),
    ("selesai_disetujui", ReviewRequestStatus.SELESAI_DISETUJUI),
])
def test_finalize_sets_decision_and_moves_request_status(setup, decision, status):
    rocan = uuid4()
    setup.login_as(UserRole.ROCAN, rocan)
    assess_failed_items(setup)
    ai_before = copy.deepcopy(setup.hasil.hasil_ai)

    response = finalize(setup, {"decision": decision, "final_category": "K2", "note": "  Lengkapi dasar hukum  "})

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["decision"], body["hasil_final"]["final_category"]) == (decision, "K2")
    assert body["finalized_at"] is not None
    assert setup.request.status == status
    assert setup.hasil.finalized_by == rocan
    assert setup.hasil.hasil_ai == ai_before
    assert setup.db.locked == [setup.request.id]
    [entry] = setup.hasil.edit_history
    assert (entry.field, entry.change_reason, entry.new_value) == (
        "finalization", "Lengkapi dasar hukum", {"decision": decision, "final_category": "K2"},
    )


def test_finalize_uses_the_category_set_during_verification(setup):
    assess_failed_items(setup)
    patch(setup, {"expected_revision": 0, "final_category": "K3"})

    response = finalize(setup, {"decision": "selesai_disetujui", "note": "Sudah sesuai"})

    assert response.status_code == 200, response.text
    assert response.json()["hasil_final"]["final_category"] == "K3"
    assert setup.hasil.edit_history[-1].new_value == {"decision": "selesai_disetujui", "final_category": "K3"}


def test_finalize_without_any_final_category_is_refused(setup):
    assess_failed_items(setup)

    response = finalize(setup, {"decision": "selesai_disetujui"})

    assert response.status_code == 422 and "Kategori final belum ditetapkan" in response.json()["detail"]
    assert setup.request.status == ReviewRequestStatus.SIAP_DIVERIFIKASI


def test_finalized_result_becomes_visible_to_owner_and_locked_for_edits(setup):
    assess_failed_items(setup)
    finalize(setup, {"decision": "selesai_revisi", "final_category": "K2"})

    edit = patch(setup, {"expected_revision": 0, "items": [{"item_id": ITEM_A, "rocan_note": "telat"}]})
    setup.login_as(UserRole.SATKER, OWNER_ID)
    view = setup.client.get(setup.url)

    assert edit.status_code == 409
    assert view.status_code == 200
    assert view.json()["decision"] == "selesai_revisi"


def test_finalizing_twice_returns_409_and_keeps_first_decision(setup):
    assess_failed_items(setup)
    finalize(setup, {"decision": "selesai_disetujui", "final_category": "K1"})

    second = finalize(setup, {"decision": "selesai_revisi", "final_category": "K3"})

    assert second.status_code == 409
    assert setup.hasil.decision == FinalDecision.SELESAI_DISETUJUI
    assert setup.request.status == ReviewRequestStatus.SELESAI_DISETUJUI


@pytest.mark.parametrize("status", [ReviewRequestStatus.DALAM_PROSES, ReviewRequestStatus.GAGAL])
def test_finalize_before_verification_returns_409(setup, status):
    setup.request.status = status

    assert finalize(setup, {"decision": "selesai_revisi", "final_category": "K2"}).status_code == 409
    assert setup.hasil.decision is None


def test_finalize_after_edits_does_not_change_revision_or_updated_by(setup):
    editor = uuid4()
    setup.login_as(UserRole.ROCAN, editor)
    patch(setup, {"expected_revision": 0, "items": [{"item_id": ITEM_B, "status": SESUAI}]})
    setup.login_as(UserRole.ROCAN)

    body = finalize(setup, {"decision": "selesai_revisi", "final_category": "K2"}).json()

    assert body["hasil_final"]["revision"] == 1
    assert body["hasil_final"]["updated_by"] == str(editor)


@pytest.mark.parametrize("body", [
    {"decision": "selesai_revisi"},
    {"final_category": "K2"},
    {"decision": "ditolak", "final_category": "K2"},
    {"decision": "selesai_revisi", "final_category": "K9"},
    {"decision": "selesai_revisi", "final_category": "K2", "notify": True},
])
def test_finalize_malformed_body_returns_422(setup, body):
    assert finalize(setup, body).status_code == 422
    assert setup.request.status == ReviewRequestStatus.SIAP_DIVERIFIKASI


@pytest.mark.parametrize("role", [UserRole.SATKER, UserRole.SUPER_ADMIN])
def test_only_rocan_can_finalize(setup, role):
    setup.login_as(role, OWNER_ID)

    assert finalize(setup, {"decision": "selesai_revisi", "final_category": "K2"}).status_code == 403


def test_finalize_without_result_returns_404(setup):
    setup.request.hasil_review = None

    assert finalize(setup, {"decision": "selesai_revisi", "final_category": "K2"}).status_code == 404
