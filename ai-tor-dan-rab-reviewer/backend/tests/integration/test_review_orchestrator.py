"""Orkestrator pipeline review ke PostgreSQL sungguhan (task 17.4, Property 2).

Tahap milik tim AI diganti tiruan agar urutan, pencatatan, dan isolasi kegagalan
bisa diuji tanpa menunggu modul aslinya.
"""
import json
from pathlib import Path
from uuid import uuid4

import pytest

from app.models.category import Category
from app.models.checklist_version import ChecklistVersion
from app.models.hasil_review import HasilReview
from app.models.master_ro import MasterRORow
from app.models.review_request import ProposalCategory, ReviewRequest, ReviewRequestStatus
from app.models.review_run import ExtractionResult, PipelineStageEnum as Stage, PipelineStageStatus as St
from app.models.user import User, UserRole
from app.schemas.result import ERROR_STATUS
from app.services import review_orchestrator as orch
from app.services.review_trigger import ReviewScheduler

pytestmark = pytest.mark.integration

UNITS = {"unit_eselon1_code": "E1", "unit_eselon1_name": "Eselon I",
         "unit_eselon2_code": "E2", "unit_eselon2_name": "Eselon II"}


def item(code, inspection_type, method, executor):
    return {"item_id": str(uuid4()), "display_code": code, "section": "Bagian", "inspection_type": inspection_type,
            "method": method, "executor": executor, "criterion": f"Kriteria {code}"}


LAPIS_A = item("I.F.1", "format_completeness", "rule", "team1_lapis_a")
FORMAT_APP = item("I.F.2", "format_completeness", "rule", "app")
MANUAL = item("I.M.1", "substance", "manual", "app")
TABLE = item("III.T.1", "reference_table", "lookup", "app")
SUBSTANCE = item("II.S.1", "substance", "llm_rag", "app")
ALIGNMENT = item("IV.K.1", "tor_rab_alignment", "llm", "app")
CATEGORY = item("S2", "categorization", "llm_rag", "app")
SCREENING_1 = [LAPIS_A, FORMAT_APP, MANUAL, TABLE, SUBSTANCE, ALIGNMENT]


def verdict(source, status="Sesuai"):
    return {"item_id": source["item_id"], "status": status, "explanation": f"Penilaian {source['display_code']}",
            "evidence": [{"source": "tor", "page": 1, "quote": "kutipan"}], "calculation": None, "error_reason": None}


def ok_stages(**overrides):
    """Semua tahap berhasil dan menilai setiap item miliknya."""
    def extraction(db, ctx):
        ctx.extracted = {"schema_version": "1.0", "tor": {}, "rab": {}, "format_check": {"items": []}}

    def by_owner(stage):
        def run(db, ctx):
            ctx.results[stage] = [verdict(i) for i in ctx.items_for(stage)]
        return run

    def noop(db, ctx):
        pass

    def categorization(db, ctx):
        ctx.screening_2_result = {"recommended_category": "K2", "status": "Sesuai", "explanation": "cocok",
                                  "evidence": []}

    stages = {
        Stage.EXTRACTION: extraction,
        Stage.FORMAT_CHECK: by_owner(Stage.FORMAT_CHECK),
        Stage.SECTIONING: noop,
        Stage.REFERENCE_TABLE_CHECK: by_owner(Stage.REFERENCE_TABLE_CHECK),
        Stage.RETRIEVAL: noop,
        Stage.SUBSTANCE_ASSESSMENT: by_owner(Stage.SUBSTANCE_ASSESSMENT),
        Stage.CATEGORIZATION: categorization,
    }
    stages.update(overrides)
    return stages


def boom(db, ctx):
    raise RuntimeError("rahasia: postgres://user:pass@host")


def build_review_run(db, screening_1=SCREENING_1):
    """Pengajuan ``dalam_proses`` dengan run baru (8 tahap ``menunggu``) dan checklist aktif."""
    rocan = User(username=f"R{uuid4().hex[:17]}", hashed_password="x", role=UserRole.ROCAN)
    satker = User(username=f"S{uuid4().hex[:17]}", hashed_password="x", role=UserRole.SATKER, **UNITS)
    db.add_all([rocan, satker])
    db.flush()
    row = MasterRORow(fiscal_year=2027, is_active=True, program_code="P", program_name="Program",
                      activity_code="A", activity_name="Kegiatan", kro_code="K", kro_name="KRO",
                      ro_code=uuid4().hex[:8], ro_name="RO", **UNITS)
    db.execute(ChecklistVersion.__table__.update().values(is_active=False))
    checklist = ChecklistVersion(nama_versi="Uji", screening_1_items=screening_1, screening_2_items=[CATEGORY],
                                 created_by=rocan.id, is_active=True)
    db.add_all([row, checklist])
    db.flush()
    request = ReviewRequest(
        satker_id=satker.id, master_ro_row_id=row.id, fiscal_year=2027, title="TOR", description="d",
        proposal_category=ProposalCategory.K2, hierarchy_snapshot={}, status=ReviewRequestStatus.MENUNGGU_REVIEW,
        tor_storage_key="tor_rab/t.pdf", tor_sha256="a" * 64, tor_filename="t.pdf", tor_size_bytes=1,
        rab_storage_key="tor_rab/r.pdf", rab_sha256="b" * 64, rab_filename="r.pdf", rab_size_bytes=1,
    )
    db.add(request)
    run = ReviewScheduler().create_run(db, request)
    db.commit()
    return request, run


@pytest.fixture
def make_run(db_session):
    return lambda screening_1=SCREENING_1: build_review_run(db_session, screening_1)


def stage_rows(run):
    return {row.stage: row for row in run.stages}


def items_by_code(hasil):
    return {i["display_code"]: i for i in hasil.hasil_ai["items"]}


def test_successful_run_ends_ready_for_verification_with_one_result_per_item(db_session, make_run):
    request, run = make_run()

    orch.run_review(db_session, run.id, ok_stages())

    db_session.expire_all()
    assert request.status == ReviewRequestStatus.SIAP_DIVERIFIKASI
    assert run.finished_at is not None
    rows = stage_rows(run)
    assert all(rows[s].status == St.SELESAI for s in Stage)
    assert all(rows[s].started_at and rows[s].finished_at for s in Stage)

    hasil = db_session.query(HasilReview).filter_by(review_request_id=request.id).one()
    assert hasil.run_id == run.id
    # Property 2: tepat satu hasil untuk setiap item Screening 1, dalam urutan checklist.
    assert [i["item_id"] for i in hasil.hasil_ai["items"]] == [i["item_id"] for i in SCREENING_1]
    items = items_by_code(hasil)
    for code in ("I.F.1", "III.T.1", "II.S.1", "IV.K.1"):
        assert items[code]["status"] == "Sesuai"
        assert items[code]["evidence"]
    assert items["II.S.1"]["method"] == "llm_rag" and items["II.S.1"]["section"] == "Bagian"
    assert hasil.hasil_ai["screening_2"]["claimed_category"] == "K2"
    assert hasil.hasil_ai["screening_2"]["recommended_category"] == "K2"
    # Salinan awal hasil_final sama dengan hasil AI dan terpisah objeknya.
    assert hasil.hasil_final["items"] == hasil.hasil_ai["items"]


def test_items_without_a_pipeline_stage_get_an_error_with_a_clear_reason(db_session, make_run):
    request, run = make_run()

    orch.run_review(db_session, run.id, ok_stages())

    hasil = db_session.query(HasilReview).filter_by(review_request_id=request.id).one()
    items = items_by_code(hasil)
    for code in ("I.F.2", "I.M.1"):  # format diperiksa aplikasi, dan method manual
        assert items[code]["status"] == ERROR_STATUS
        assert items[code]["error_reason"] == orch.UNROUTED_REASON


def test_a_format_item_checked_by_ai_goes_to_the_ai_assessment_stage(db_session, make_run):
    ai_format = item("I.F.3", "format_completeness", "llm", "app")
    request, run = make_run([LAPIS_A, ai_format])
    assessed = []

    def substance(db, ctx):
        assessed.extend(i["display_code"] for i in ctx.items_for(Stage.SUBSTANCE_ASSESSMENT))
        ctx.results[Stage.SUBSTANCE_ASSESSMENT] = [verdict(i) for i in ctx.items_for(Stage.SUBSTANCE_ASSESSMENT)]

    orch.run_review(db_session, run.id, ok_stages(**{Stage.SUBSTANCE_ASSESSMENT: substance}))

    hasil = db_session.query(HasilReview).filter_by(review_request_id=request.id).one()
    assert assessed == ["I.F.3"]
    assert items_by_code(hasil)["I.F.3"]["status"] == "Sesuai"


def test_a_builtin_item_switched_off_is_neither_checked_nor_reported(db_session, make_run):
    off = {**LAPIS_A, "builtin": True, "enabled": False}
    on = {**item("I.F.4", "format_completeness", "rule", "team1_lapis_a"), "builtin": True, "enabled": True}
    request, run = make_run([off, on, SUBSTANCE])
    checked = []

    def format_check(db, ctx):
        checked.extend(i["display_code"] for i in ctx.items_for(Stage.FORMAT_CHECK))
        ctx.results[Stage.FORMAT_CHECK] = [verdict(i) for i in ctx.items_for(Stage.FORMAT_CHECK)]

    orch.run_review(db_session, run.id, ok_stages(**{Stage.FORMAT_CHECK: format_check}))

    hasil = db_session.query(HasilReview).filter_by(review_request_id=request.id).one()
    assert checked == ["I.F.4"]
    assert set(items_by_code(hasil)) == {"I.F.4", "II.S.1"}


def test_extraction_failure_fails_the_whole_review_and_skips_later_stages(db_session, make_run):
    request, run = make_run()

    orch.run_review(db_session, run.id, ok_stages(**{Stage.EXTRACTION: boom}))

    db_session.expire_all()
    assert request.status == ReviewRequestStatus.GAGAL
    assert run.finished_at is not None
    rows = stage_rows(run)
    assert rows[Stage.EXTRACTION].status == St.GAGAL
    assert rows[Stage.EXTRACTION].message == orch.STAGE_ERROR_MESSAGE
    assert all(rows[s].status == St.DILEWATI for s in list(Stage)[1:])
    assert db_session.query(HasilReview).filter_by(review_request_id=request.id).count() == 0
    # Detail teknis exception tidak pernah masuk ke pesan yang ditampilkan.
    assert all("postgres://" not in (row.message or "") for row in run.stages)


def test_default_stages_read_the_pdfs_for_real_and_an_unreadable_pair_fails_with_a_clear_message(db_session, make_run, monkeypatch):
    pytest.importorskip("pdfplumber", reason="dependensi Tim A belum terpasang")

    class Storage:
        def get_file(self, key):
            return b"%PDF-uji"  # bukan PDF utuh: kedua dokumen tidak terbaca

    monkeypatch.setattr(orch, "get_file_storage_service", Storage)
    monkeypatch.setattr(orch.settings, "DEV_EXTRACTION_DIR", "")
    request, run = make_run()

    orch.run_review(db_session, run.id)

    db_session.expire_all()
    assert request.status == ReviewRequestStatus.GAGAL
    message = stage_rows(run)[Stage.EXTRACTION].message
    assert message.startswith("Ekstraksi TOR dan RAB gagal") and "TOR gagal diekstrak" in message and "RAB gagal diekstrak" in message
    assert "/" not in message  # tanpa path berkas


def test_failed_assessment_stage_only_affects_its_own_items(db_session, make_run):
    request, run = make_run()

    orch.run_review(db_session, run.id, ok_stages(**{Stage.REFERENCE_TABLE_CHECK: boom}))

    db_session.expire_all()
    assert request.status == ReviewRequestStatus.SIAP_DIVERIFIKASI
    assert stage_rows(run)[Stage.REFERENCE_TABLE_CHECK].status == St.GAGAL
    items = items_by_code(db_session.query(HasilReview).filter_by(review_request_id=request.id).one())
    assert items["III.T.1"]["status"] == ERROR_STATUS
    assert "pemeriksaan tabel acuan gagal" in items["III.T.1"]["error_reason"]
    assert items["II.S.1"]["status"] == "Sesuai"
    assert items["I.F.1"]["status"] == "Sesuai"


def test_categorization_still_runs_when_the_reference_search_fails(db_session, make_run):
    request, run = make_run()
    called = []

    def categorization(db, ctx):
        called.append("categorization")

    orch.run_review(db_session, run.id, ok_stages(**{Stage.RETRIEVAL: boom, Stage.CATEGORIZATION: categorization}))

    db_session.expire_all()
    rows = stage_rows(run)
    assert rows[Stage.RETRIEVAL].status == St.GAGAL
    assert rows[Stage.CATEGORIZATION].status == St.SELESAI and called == ["categorization"]  # kategorisasi tidak memakai dokumen acuan


def test_stage_whose_prerequisite_failed_is_skipped_and_its_items_say_why(db_session, make_run):
    request, run = make_run()
    called = []

    def substance(db, ctx):
        called.append("substance")

    orch.run_review(db_session, run.id, ok_stages(**{Stage.SECTIONING: boom, Stage.SUBSTANCE_ASSESSMENT: substance}))

    db_session.expire_all()
    rows = stage_rows(run)
    assert rows[Stage.RETRIEVAL].status == St.DILEWATI
    assert rows[Stage.SUBSTANCE_ASSESSMENT].status == St.DILEWATI
    assert rows[Stage.CATEGORIZATION].status == St.DILEWATI
    assert called == []  # tidak dijalankan dengan bahan kosong
    hasil = db_session.query(HasilReview).filter_by(review_request_id=request.id).one()
    items = items_by_code(hasil)
    assert items["II.S.1"]["status"] == ERROR_STATUS
    assert "penilaian substansi dilewati" in items["II.S.1"]["error_reason"]
    assert hasil.hasil_ai["screening_2"]["status"] == ERROR_STATUS
    assert hasil.hasil_ai["screening_2"]["claimed_category"] == "K2"
    assert request.status == ReviewRequestStatus.SIAP_DIVERIFIKASI


def test_stage_can_mark_itself_skipped_with_a_safe_reason(db_session, make_run):
    request, run = make_run()

    def fallback(db, ctx):
        raise orch.StageSkipped("hasil Lapis A tidak tersedia (jalur fallback)")

    orch.run_review(db_session, run.id, ok_stages(**{Stage.FORMAT_CHECK: fallback}))

    db_session.expire_all()
    assert stage_rows(run)[Stage.FORMAT_CHECK].status == St.DILEWATI
    items = items_by_code(db_session.query(HasilReview).filter_by(review_request_id=request.id).one())
    assert "jalur fallback" in items["I.F.1"]["error_reason"]


def test_bad_stage_output_cannot_add_duplicate_foreign_or_invalid_items(db_session, make_run):
    request, run = make_run()

    def messy(db, ctx):
        ctx.results[Stage.SUBSTANCE_ASSESSMENT] = [
            verdict(SUBSTANCE, "Tidak Sesuai atau perlu revisi"),
            verdict(SUBSTANCE, "Sesuai"),               # duplikat: diabaikan
            verdict(TABLE, "Sesuai"),                   # bukan milik tahap ini: diabaikan
            {"item_id": str(uuid4()), "status": "Sesuai"},  # item tidak dikenal
            verdict(ALIGNMENT, "Lumayan"),              # status tidak sah
        ]

    orch.run_review(db_session, run.id, ok_stages(**{
        Stage.SUBSTANCE_ASSESSMENT: messy,
        Stage.REFERENCE_TABLE_CHECK: lambda db, ctx: None,
    }))

    hasil = db_session.query(HasilReview).filter_by(review_request_id=request.id).one()
    assert len(hasil.hasil_ai["items"]) == len(SCREENING_1)
    items = items_by_code(hasil)
    assert items["II.S.1"]["status"] == "Tidak Sesuai atau perlu revisi"
    assert items["III.T.1"]["status"] == ERROR_STATUS
    assert "Item tidak ada pada hasil tahap pemeriksaan tabel acuan" == items["III.T.1"]["error_reason"]
    assert items["IV.K.1"]["status"] == ERROR_STATUS
    assert "tidak valid" in items["IV.K.1"]["error_reason"]


def test_stage_without_items_is_skipped(db_session, make_run):
    _, run = make_run(screening_1=[SUBSTANCE])

    orch.run_review(db_session, run.id, ok_stages())

    db_session.expire_all()
    rows = stage_rows(run)
    assert rows[Stage.FORMAT_CHECK].status == St.DILEWATI
    assert rows[Stage.FORMAT_CHECK].message == orch.NO_ITEMS_MESSAGE
    assert rows[Stage.SUBSTANCE_ASSESSMENT].status == St.SELESAI


def test_extraction_results_are_stored_per_kind(db_session, make_run, monkeypatch):
    class Storage:
        def get_file(self, key):
            return b"%PDF-uji"

    tor = [{"section_title": "Biaya yang Diperlukan", "context": "Rp 1"}]
    rab = {"parser_version": "1.21", "metadata": {}, "struktur": [], "peringatan": []}
    extracted = {"schema_version": "2.0", "tor": tor, "rab": rab, "format_check": None, "extraction_path": "team1", "warnings": []}
    monkeypatch.setattr(orch, "get_file_storage_service", Storage)
    monkeypatch.setattr(orch.ingestion_tor_rab, "extract", lambda tor, rab, tables: extracted)
    # PRD K-27: tidak ada retrieval TOR, jadi index() tidak boleh dipanggil.
    monkeypatch.setattr(orch.ingestion_tor_rab, "index", lambda rid, data: pytest.fail("index() dipanggil"))
    request, run = make_run()

    orch.run_review(db_session, run.id, ok_stages(**{Stage.EXTRACTION: orch.run_extraction}))

    kinds = {r.kind.value: r.payload for r in db_session.query(ExtractionResult).filter_by(run_id=run.id)}
    assert kinds == {"tor": tor, "rab": rab}  # format_check None tidak disimpan
    assert db_session.get(type(run), run.id).extraction_path == "team1"


def test_a_run_delivered_twice_only_executes_once(db_session, make_run):
    request, run = make_run()
    calls = []

    def extraction(db, ctx):
        calls.append(1)

    stages = ok_stages(**{Stage.EXTRACTION: extraction})
    orch.run_review(db_session, run.id, stages)
    orch.run_review(db_session, run.id, stages)

    assert calls == [1]
    assert db_session.query(HasilReview).filter_by(review_request_id=request.id).count() == 1


def test_a_second_delivery_while_the_run_is_in_progress_does_nothing(db_session, make_run):
    request, run = make_run()
    extraction = stage_rows(run)[Stage.EXTRACTION]
    extraction.status = St.BERJALAN  # pengiriman pertama sedang mengerjakan run ini
    db_session.commit()
    calls = []

    orch.run_review(db_session, run.id, ok_stages(**{Stage.EXTRACTION: lambda db, ctx: calls.append(1)}))

    db_session.expire_all()
    assert calls == []
    assert stage_rows(run)[Stage.FORMAT_CHECK].status == St.MENUNGGU
    assert request.status == ReviewRequestStatus.DALAM_PROSES


def test_an_older_run_is_not_executed_after_a_newer_one_exists(db_session, make_run):
    request, old = make_run()
    request.status = ReviewRequestStatus.GAGAL
    db_session.commit()
    new = ReviewScheduler().create_run(db_session, request)
    db_session.commit()

    orch.run_review(db_session, old.id, ok_stages())

    db_session.expire_all()
    assert all(row.status == St.MENUNGGU for row in old.stages)
    assert request.status == ReviewRequestStatus.DALAM_PROSES
    assert new.finished_at is None


def test_orchestrator_bug_still_leaves_the_request_retryable(db_session, make_run, monkeypatch):
    request, run = make_run()

    def broken(ctx, now):
        raise RuntimeError("bug agregasi")

    monkeypatch.setattr(orch, "build_hasil_ai", broken)

    orch.run_review(db_session, run.id, ok_stages())

    db_session.expire_all()
    assert request.status == ReviewRequestStatus.GAGAL
    assert stage_rows(run)[Stage.AGGREGATION].status == St.GAGAL
    assert run.finished_at is not None


# --- Screening 2: kategori dari halaman Kategori -------------------------------------

def recommend(category):
    def run(db, ctx):
        ctx.screening_2_result = {"recommended_category": category, "status": "Sesuai", "explanation": "AI",
                                  "evidence": []}
    return run


def set_active(db, code, active):
    db.get(Category, code).is_active = active
    db.commit()


def screening_2(db, request):
    db.expire_all()
    return db.query(HasilReview).filter_by(review_request_id=request.id).one().hasil_ai["screening_2"]


def test_a_legacy_snapshot_still_redirects_an_inactive_recommendation(db_session):
    set_active(db_session, "K3", False)
    request, run = build_review_run(db_session)  # klaim K2
    legacy = [{key: value for key, value in row.items() if key not in {"is_fallback", "display_code"}}
              for row in run.provenance["categories"]]
    run.provenance = {**run.provenance, "categories": legacy}
    db_session.commit()

    orch.run_review(db_session, run.id, ok_stages(**{Stage.CATEGORIZATION: recommend("K3")}))

    result = screening_2(db_session, request)
    assert (result["recommended_category"], result["ai_recommended_category"]) == ("K4", "K3")
    assert result["redirect_reason"] == "K3 sedang nonaktif; dialihkan ke K4"
    assert result["status"] == "Tidak Sesuai atau perlu revisi"  # dihitung ulang terhadap klaim K2


def test_inactive_recommendation_from_a_new_snapshot_is_an_error(db_session):
    set_active(db_session, "K1", False)
    request, run = build_review_run(db_session)  # klaim K2

    orch.run_review(db_session, run.id, ok_stages(**{Stage.CATEGORIZATION: recommend("K1")}))

    result = screening_2(db_session, request)
    assert (result["recommended_category"], result["status"]) == (None, "Terjadi Kesalahan pada proses")


def test_an_active_recommendation_is_left_alone(db_session):
    request, run = build_review_run(db_session)

    orch.run_review(db_session, run.id, ok_stages(**{Stage.CATEGORIZATION: recommend("K3")}))

    result = screening_2(db_session, request)
    assert result["recommended_category"] == "K3" and "ai_recommended_category" not in result


def test_changes_after_a_run_starts_do_not_change_how_it_is_judged(db_session):
    request, run = build_review_run(db_session)
    set_active(db_session, "K3", False)  # setelah run dibuat

    orch.run_review(db_session, run.id, ok_stages(**{Stage.CATEGORIZATION: recommend("K3")}))

    assert screening_2(db_session, request)["recommended_category"] == "K3"


def test_a_run_without_a_category_copy_is_not_redirected(db_session):
    set_active(db_session, "K3", False)
    request, run = build_review_run(db_session)
    run.provenance = None  # run lama, sebelum halaman Kategori ada
    db_session.commit()

    orch.run_review(db_session, run.id, ok_stages(**{Stage.CATEGORIZATION: recommend("K3")}))

    assert screening_2(db_session, request)["recommended_category"] == "K3"


def test_the_categorization_stage_receives_only_active_categories_with_their_traits(db_session):
    category = db_session.get(Category, "K1")
    category.traits = ["pemeliharaan rutin"]
    db_session.commit()
    set_active(db_session, "K2", False)
    request, run = build_review_run(db_session)
    seen = {}

    def categorization(db, ctx):
        seen["categories"] = ctx.screening_2
        recommend("K1")(db, ctx)

    orch.run_review(db_session, run.id, ok_stages(**{Stage.CATEGORIZATION: categorization}))

    assert [c["code"] for c in seen["categories"]] == ["K1", "K3", "K4"]
    assert seen["categories"][0]["traits"] == ["pemeliharaan rutin"]


EXAMPLES = Path(__file__).resolve().parents[3] / "docs" / "api" / "examples" / "team-a"


class FakeLLM:
    def __init__(self, model, answer):
        self.model, self.answer = model, answer

    def complete(self, system, user, schema=None):
        return json.dumps(self.answer)


def test_the_real_stages_judge_a_review_end_to_end_with_fake_models(db_session, make_run, monkeypatch):
    """Ekstraksi, Lapis A, sectioning, dan substansi sungguhan; hanya penyimpanan berkas dan model yang ditiru."""
    class Storage:
        def get_file(self, key):
            return b"%PDF-uji"

    lapis_a = item("I.F.1", "format_completeness", "rule", "team1_lapis_a")
    biaya = {**item("I.Q.1", "format_completeness", "llm", "app"), "builtin": True, "applies_to": "tor",
             "evidence_requirements": {"tor_sections": ["biaya"]}}
    alignment = {**item("IV.K.1", "tor_rab_alignment", "llm", "app"), "builtin": False, "applies_to": "tor_rab",
                 "pass_criteria": "Biaya TOR sama dengan RAB.", "evidence_requirements": {"tor_sections": ["biaya"]}}
    extracted = {
        "schema_version": "2.0", "tor": json.loads((EXAMPLES / "tor.example.json").read_text(encoding="utf-8")),
        "rab": json.loads((EXAMPLES / "rab.example.json").read_text(encoding="utf-8")), "extraction_path": "team1", "warnings": [],
        "format_check": {"ruleset_version": "uji", "items": [{"item_code": "I.F.1", "status": "Sesuai", "alasan": "Ada."}], "peringatan": []},
    }
    llm_a = FakeLLM("tim-a-uji", {"I.Q": {"logis": True, "saran": "",
                                         "alasan": "Menyebut 'sebesar Rp. 437.750.000,- yang bersumber dari PNBP' sebagai biaya."}})
    llm_b = FakeLLM("tim-b-uji", {"bukti": [], "alasan": "Nilai biaya TOR berbeda dari RAB.", "lolos": False,
                                  "saran": "Samakan nilainya."})
    monkeypatch.setattr(orch, "get_file_storage_service", Storage)
    monkeypatch.setattr(orch.ingestion_tor_rab, "extract", lambda tor, rab, tables: extracted)
    monkeypatch.setattr(orch, "get_llm_client", lambda team: {"a": llm_a, "b": llm_b}[team])
    request, run = make_run([lapis_a, biaya, alignment])
    stages = {**ok_stages(), Stage.EXTRACTION: orch.run_extraction, Stage.FORMAT_CHECK: orch.run_format_check,
              Stage.SECTIONING: orch.run_sectioning, Stage.SUBSTANCE_ASSESSMENT: orch.run_substance}

    orch.run_review(db_session, run.id, stages)

    db_session.expire_all()
    assert request.status == ReviewRequestStatus.SIAP_DIVERIFIKASI
    items = items_by_code(db_session.query(HasilReview).filter_by(review_request_id=request.id).one())
    assert items["I.F.1"]["status"] == "Sesuai"
    assert items["I.Q.1"]["status"] == "Sesuai" and items["I.Q.1"]["evidence"][0]["quote"].startswith("sebesar Rp. 437.750.000")
    assert (items["IV.K.1"]["status"], items["IV.K.1"]["recommendation"]) == ("Tidak Sesuai atau perlu revisi", "Samakan nilainya.")
    assert run.extraction_path == "team1"
    assert run.provenance["llm"]["tim_a"] == {"model": "tim-a-uji", "prompt_version": "tim-a-v1.2"}
    assert run.provenance["extraction"]["lapis_a_ruleset_version"] == "uji"


# --- kategorisasi bersamaan dengan penilaian substansi ----------------------------------------------

@pytest.fixture
def parallel_llm(monkeypatch):
    def use(value):
        monkeypatch.setattr(orch.settings, "LLM_MAX_PARALLEL", value)
    return use


def test_categorization_runs_alongside_the_substance_stage_and_its_result_is_kept(db_session, make_run, parallel_llm):
    import threading

    parallel_llm(4)
    request, run = make_run()
    both = threading.Barrier(2, timeout=10)  # macet bila kategorisasi baru mulai setelah substansi selesai
    seen = {}

    def substance(db, ctx):
        both.wait()
        ctx.results[Stage.SUBSTANCE_ASSESSMENT] = [verdict(i) for i in ctx.items_for(Stage.SUBSTANCE_ASSESSMENT)]
        ctx.provenance["llm"] = {"tim_b": {"model": "b"}}

    def categorization(db, ctx):
        both.wait()
        seen["db"], seen["claimed"] = db, ctx.request.proposal_category
        ctx.provenance.setdefault("llm", {})["kategorisasi"] = {"model": "s2"}
        ctx.screening_2_result = {"recommended_category": "K2", "status": "Sesuai", "explanation": "cocok", "evidence": []}

    orch.run_review(db_session, run.id, ok_stages(**{Stage.SUBSTANCE_ASSESSMENT: substance, Stage.CATEGORIZATION: categorization}))

    db_session.expire_all()
    rows = stage_rows(run)
    assert rows[Stage.SUBSTANCE_ASSESSMENT].status == rows[Stage.CATEGORIZATION].status == St.SELESAI
    assert rows[Stage.CATEGORIZATION].started_at <= rows[Stage.SUBSTANCE_ASSESSMENT].finished_at
    assert seen["db"] is None and seen["claimed"] == request.proposal_category  # tanpa sesi database di thread lain
    assert run.provenance["llm"] == {"tim_b": {"model": "b"}, "kategorisasi": {"model": "s2"}}  # tidak saling menimpa
    assert screening_2(db_session, request)["recommended_category"] == "K2"
    assert request.status == ReviewRequestStatus.SIAP_DIVERIFIKASI


def test_categorization_starts_right_after_sectioning_alongside_the_reference_search(db_session, make_run, parallel_llm):
    import threading

    parallel_llm(4)
    request, run = make_run()
    both = threading.Barrier(2, timeout=10)  # macet bila kategorisasi baru mulai saat penilaian substansi
    seen = {}

    def retrieval(db, ctx):
        both.wait()

    def categorization(db, ctx):
        both.wait()
        seen["references"] = dict(ctx.references)
        ctx.screening_2_result = {"recommended_category": "K2", "status": "Sesuai", "explanation": "cocok", "evidence": []}

    orch.run_review(db_session, run.id, ok_stages(**{Stage.RETRIEVAL: retrieval, Stage.CATEGORIZATION: categorization}))

    db_session.expire_all()
    rows = stage_rows(run)
    assert rows[Stage.RETRIEVAL].status == rows[Stage.CATEGORIZATION].status == St.SELESAI
    assert rows[Stage.SECTIONING].finished_at <= rows[Stage.CATEGORIZATION].started_at <= rows[Stage.REFERENCE_TABLE_CHECK].started_at
    assert seen["references"] == {}  # tidak memakai hasil pencarian acuan
    assert screening_2(db_session, request)["recommended_category"] == "K2"


def test_categorization_is_not_started_alongside_when_sectioning_fails(db_session, make_run, parallel_llm):
    parallel_llm(4)
    request, run = make_run()
    called = []

    orch.run_review(db_session, run.id, ok_stages(**{Stage.SECTIONING: boom, Stage.CATEGORIZATION: lambda db, ctx: called.append(1)}))

    db_session.expire_all()
    rows = stage_rows(run)
    assert rows[Stage.CATEGORIZATION].status == St.DILEWATI and called == []
    assert "pemetaan bagian dokumen" in rows[Stage.CATEGORIZATION].message


def test_the_categorization_time_is_its_own_not_the_wait_for_the_substance_stage(db_session, make_run, parallel_llm):
    import time

    parallel_llm(4)
    request, run = make_run()

    def slow_substance(db, ctx):
        time.sleep(0.5)
        ctx.results[Stage.SUBSTANCE_ASSESSMENT] = [verdict(i) for i in ctx.items_for(Stage.SUBSTANCE_ASSESSMENT)]

    orch.run_review(db_session, run.id, ok_stages(**{Stage.SUBSTANCE_ASSESSMENT: slow_substance}))

    db_session.expire_all()
    rows = stage_rows(run)
    assert rows[Stage.CATEGORIZATION].finished_at < rows[Stage.SUBSTANCE_ASSESSMENT].finished_at


def test_a_failing_categorization_alongside_the_substance_stage_fails_alone(db_session, make_run, parallel_llm):
    parallel_llm(4)
    request, run = make_run()

    orch.run_review(db_session, run.id, ok_stages(**{Stage.CATEGORIZATION: boom}))

    db_session.expire_all()
    rows = stage_rows(run)
    assert rows[Stage.CATEGORIZATION].status == St.GAGAL and rows[Stage.CATEGORIZATION].message == orch.STAGE_ERROR_MESSAGE
    assert rows[Stage.SUBSTANCE_ASSESSMENT].status == St.SELESAI
    assert screening_2(db_session, request)["status"] == ERROR_STATUS


def test_categorization_still_runs_alongside_when_the_substance_stage_has_no_items(db_session, parallel_llm):
    parallel_llm(4)
    request, run = build_review_run(db_session, [LAPIS_A])

    orch.run_review(db_session, run.id, ok_stages())

    db_session.expire_all()
    rows = stage_rows(run)
    assert rows[Stage.SUBSTANCE_ASSESSMENT].status == St.DILEWATI and rows[Stage.CATEGORIZATION].status == St.SELESAI
    assert screening_2(db_session, request)["recommended_category"] == "K2"


def test_with_one_parallel_call_categorization_waits_for_the_substance_stage(db_session, make_run, parallel_llm):
    parallel_llm(1)
    request, run = make_run()
    order = []

    def substance(db, ctx):
        order.append("substance")

    def categorization(db, ctx):
        order.append("categorization")
        assert db is not None  # berurutan seperti dulu, dengan sesi database

    orch.run_review(db_session, run.id, ok_stages(**{Stage.SUBSTANCE_ASSESSMENT: substance, Stage.CATEGORIZATION: categorization}))

    db_session.expire_all()
    assert order == ["substance", "categorization"]
    assert stage_rows(run)[Stage.CATEGORIZATION].status == St.SELESAI
