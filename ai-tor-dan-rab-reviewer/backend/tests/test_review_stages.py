"""Tahap pipeline yang memanggil modul Tim A dan Tim B: ekstraksi, Lapis A, sectioning, substansi, kategorisasi."""
import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.models.review_run import ExtractionKind, PipelineStageEnum as Stage
from app.schemas.result import ERROR_STATUS
from app.services import review_orchestrator as orch
from app.services.reference_tables.builtin import BUILTIN
from app.services.review import substansi
from app.services.review.references import Reference
from app.services.review.documents import ExtractionFormatError

EXAMPLES = Path(__file__).resolve().parents[2] / "docs" / "api" / "examples" / "team-a"
SESUAI, TIDAK = "Sesuai", "Tidak Sesuai atau perlu revisi"


def example(name):
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def extract_result(**extra):
    return {"schema_version": "2.0", "tor": example("tor.example.json"), "rab": example("rab.example.json"),
            "format_check": example("format-check.example.json"), "extraction_path": "team1", "warnings": ["catatan"], **extra}


def item(code, **extra):
    return {"item_id": f"id-{code}", "display_code": code, "section": "Bagian", "inspection_type": "format_completeness",
            "method": "rule", "executor": "team1_lapis_a", "builtin": True, "enabled": True, "criterion": f"Kriteria {code}",
            "evidence_requirements": {}, **extra}


def tim_a_item(code="I.Q.1"):
    return item(code, method="llm", executor="app", applies_to="tor", evidence_requirements={"tor_sections": ["biaya"]})


def tim_b_item(code="IV.A.2", **extra):
    fields = {"inspection_type": "tor_rab_alignment", "method": "llm", "executor": "app", "builtin": False, "applies_to": "tor_rab",
              "pass_criteria": "Biaya TOR sama dengan RAB.", "evidence_requirements": {"tor_sections": ["biaya"]}, **extra}
    return item(code, **fields)


def make_ctx(items, **extra):
    request = SimpleNamespace(
        tor_storage_key="t", rab_storage_key="r", hierarchy_snapshot={"activity_name": "Pemantauan", "ro_name": "Layanan", "ro_code": "4492"},
        fiscal_year=2027,
        proposal_category="K2")  # kode kategori (string, foreign key ke categories.code)
    return orch.PipelineContext(run=SimpleNamespace(id="run1", extraction_path=None), request=request, screening_1=items,
                                screening_2=[], **extra)


class FakeDB:
    def __init__(self):
        self.added = []

    def add(self, row):
        self.added.append(row)


class FakeLLM:
    def __init__(self, model, answer):
        self.model, self.answer, self.calls = model, answer, []

    def complete(self, system, user, schema=None):
        self.calls.append((system, user))
        return json.dumps(self.answer)


def with_extraction(ctx, **extra):
    from app.services.review.documents import parse_extraction
    ctx.extraction = parse_extraction(extract_result(**extra))
    return ctx


# --- ekstraksi -----------------------------------------------------------------------------

@pytest.fixture
def storage(monkeypatch):
    class Storage:
        def get_file(self, key):
            return b"%PDF-uji"

    monkeypatch.setattr(orch, "get_file_storage_service", Storage)
    monkeypatch.setattr(orch, "tables_in_use", lambda db: list(BUILTIN))


def test_extraction_is_validated_stored_per_kind_and_recorded_in_the_provenance(storage, monkeypatch):
    result, received = extract_result(), []
    monkeypatch.setattr(orch.ingestion_tor_rab, "extract", lambda tor, rab, tables: received.append(tables) or result)
    ctx, db = make_ctx([]), FakeDB()

    orch.run_extraction(db, ctx)

    assert received == [list(BUILTIN)]  # tabel SBM/BAS yang dipakai IV.B/IV.C ikut dioper dan dicatat
    assert ctx.provenance["reference_tables"] == [
        {"jenis": "sbm", "tahun": 2026, "dasar_hukum": "PMK 32/2025", "versi": "bawaan"},
        {"jenis": "sbm", "tahun": 2027, "dasar_hukum": "KMK 296/2026", "versi": "bawaan"},
        {"jenis": "bas", "tahun": None, "dasar_hukum": "KEP-331/PB/2021", "versi": "bawaan"}]

    assert {row.kind: row.payload for row in db.added} == {
        ExtractionKind.TOR: result["tor"], ExtractionKind.RAB: result["rab"], ExtractionKind.FORMAT_CHECK: result["format_check"]}
    assert ctx.extraction.rab.parser_version == "1.21-ekstraksi" and ctx.run.extraction_path == "team1"
    assert ctx.provenance["extraction"] == {"path": "team1", "rab_parser_version": "1.21-ekstraksi",
                                            "lapis_a_ruleset_version": "2026.11", "warnings": ["catatan"], "identitas": None,
                                            "tim_a": None}


def test_the_tim_a_material_reaches_the_tor_and_is_kept_in_the_provenance_for_replays(storage, monkeypatch):
    tim_a = {"unit": [{"kode": ["I.P"], "pesan": "Kegiatan: K\n\nButir dinilai: I.P Kurun Waktu\n\nBagian: Kurun Waktu\nJanuari"}],
             "butir": {"I.P": {"label": "Kurun Waktu", "label_ditemukan": True, "ada": True, "terisi": True}}, "biaya_tor": None}
    monkeypatch.setattr(orch.ingestion_tor_rab, "extract", lambda tor, rab, tables: extract_result(tim_a=tim_a))
    ctx = make_ctx([])

    orch.run_extraction(FakeDB(), ctx)

    assert ctx.extraction.tor.tim_a.unit_for(["I.P"]).content == "Januari"
    assert ctx.provenance["extraction"]["tim_a"] == tim_a


def test_a_result_that_breaks_the_contract_fails_the_stage(storage, monkeypatch):
    monkeypatch.setattr(orch.ingestion_tor_rab, "extract", lambda tor, rab, tables: {**extract_result(), "schema_version": "1.0"})

    with pytest.raises(ExtractionFormatError):
        orch.run_extraction(FakeDB(), make_ctx([]))


# --- Lapis A ------------------------------------------------------------------------------------

def test_lapis_a_results_are_matched_to_the_builtin_items_by_code():
    ctx = with_extraction(make_ctx([item("I.A.1"), item("I.S.1"), item("III.K.1"), item("I.Z.1")]))

    orch.run_format_check(None, ctx)

    results = {r["item_id"]: r for r in ctx.results[Stage.FORMAT_CHECK]}
    assert results["id-I.A.1"]["status"] == SESUAI
    assert results["id-I.S.1"]["status"] == TIDAK and results["id-I.S.1"]["evidence"] == [{"source": "tor", "section": "Penanggung Jawab"}]
    assert results["id-III.K.1"]["status"] == ERROR_STATUS
    assert results["id-III.K.1"]["error_reason"] == "Halaman RAB tidak terbaca (hasil pindai kualitas rendah)."
    assert results["id-I.Z.1"]["error_reason"] == "Item tidak ada pada hasil Lapis A"


def test_without_lapis_a_the_stage_is_skipped_with_the_fallback_reason():
    ctx = with_extraction(make_ctx([item("I.A.1")]), format_check=None)

    with pytest.raises(orch.StageSkipped, match="jalur fallback"):
        orch.run_format_check(None, ctx)


# --- sectioning -----------------------------------------------------------------------------

def test_sectioning_lists_the_items_whose_section_title_was_not_found():
    missing = tim_a_item("I.R.1")
    missing["evidence_requirements"] = {"tor_sections": ["manajemen_risiko"]}
    ctx = with_extraction(make_ctx([tim_a_item(), missing]))

    orch.run_sectioning(None, ctx)

    assert ctx.provenance["sectioning"] == {"tor_available": True, "items_without_matching_section": ["I.R.1"]}
    assert {s["item_id"]: s["titles"] for s in ctx.sections}["id-I.Q.1"] == ["Biaya yang Diperlukan"]


def test_sectioning_does_not_fail_when_only_the_rab_was_extracted():
    ctx = with_extraction(make_ctx([tim_a_item()]), tor=None, warnings=["TOR tidak terbaca"])

    orch.run_sectioning(None, ctx)

    assert ctx.provenance["sectioning"]["tor_available"] is False


# --- substansi ------------------------------------------------------------------------------

def clients(monkeypatch, a=None, b=None):
    monkeypatch.setattr(orch, "get_llm_client", lambda team: {"a": a, "b": b}[team])


def test_tim_a_and_tim_b_items_go_to_their_own_models_and_a_rag_item_without_references_is_judged_on_the_tor(monkeypatch):
    llm_a = FakeLLM("tim-a-7b", {"I.Q": {"logis": False, "alasan": "Tidak ada nilai.", "saran": "Tambahkan."}})
    llm_b = FakeLLM("tim-b-14b", {"bukti": [], "alasan": "Nilai berbeda.", "lolos": False, "saran": "Samakan."})
    clients(monkeypatch, llm_a, llm_b)
    rag = tim_b_item("II.A.1", method="llm_rag", inspection_type="substance")
    ctx = with_extraction(make_ctx([tim_a_item(), tim_b_item(), rag]))

    orch.run_substance(None, ctx)

    results = {r["item_id"]: r for r in ctx.results[Stage.SUBSTANCE_ASSESSMENT]}
    assert results["id-I.Q.1"]["status"] == TIDAK and results["id-IV.A.2"]["status"] == TIDAK
    assert results["id-IV.A.2"]["recommendation"] == "Samakan."
    assert results["id-II.A.1"]["status"] == TIDAK and results["id-II.A.1"]["error_reason"] is None
    assert len(llm_a.calls) == 1 and len(llm_b.calls) == 2  # item keselarasan dan item llm_rag tanpa acuan
    assert llm_b.calls[0][1].startswith("TOR 4492\nCHECKLIST IV.A.2:") and "Kegiatan: Pemantauan" in llm_a.calls[0][1]
    answers = ctx.provenance["llm"].pop("jawaban")
    assert ctx.provenance["llm"] == {"tim_a": {"model": "tim-a-7b", "prompt_version": "tim-a-v1.2"},
                                     "tim_b": {"model": "tim-b-14b", "prompt_version": "tim-b-exp05",
                                               "catatan": "Model tidak tercantum di profil prompt mana pun; memakai profil bawaan exp05"}}
    # jawaban mentah per item Tim B dan per bagian Tim A, satu percobaan karena semuanya bisa dipakai
    assert sorted(answers) == ["II.A.1", "IV.A.2", "Tim A I.Q"]
    assert all(len(attempts) == 1 and attempts[0]["masalah"] is None for attempts in answers.values())
    assert '"lolos": false' in answers["IV.A.2"][0]["jawaban"]


def test_unconfigured_models_make_their_items_errors_and_are_recorded_as_such(monkeypatch):
    clients(monkeypatch)
    ctx = with_extraction(make_ctx([tim_a_item(), tim_b_item()]))

    orch.run_substance(None, ctx)

    reasons = {r["item_id"]: r["error_reason"] for r in ctx.results[Stage.SUBSTANCE_ASSESSMENT]}
    assert reasons == {"id-I.Q.1": "LLM Tim A belum dikonfigurasi", "id-IV.A.2": "LLM Tim B belum dikonfigurasi"}
    assert ctx.provenance["llm"] == {"tim_a": None, "tim_b": None, "jawaban": {}}


def test_without_a_tor_only_items_that_need_it_fail():
    llm_b = FakeLLM("b", {"bukti": [], "alasan": "x", "lolos": False, "saran": "y"})
    rab_only = tim_b_item("IV.B.9", applies_to="rab", evidence_requirements={})

    results = {r["item_id"]: r for r in substansi.run_substance(
        [tim_a_item(), tim_b_item(), rab_only], None, with_extraction(make_ctx([]), tor=None).extraction.rab, {}, None, llm_b)}

    assert results["id-I.Q.1"]["error_reason"] == substansi.TOR_MISSING
    assert results["id-IV.A.2"]["error_reason"] == substansi.TOR_MISSING
    assert results["id-IV.B.9"]["status"] == TIDAK


def test_every_item_sent_to_the_stage_gets_exactly_one_result():
    odd = item("X.1.1", method="manual", executor="app", builtin=False, inspection_type="substance")
    items = [tim_a_item(), tim_b_item(), tim_b_item("II.A.1", method="llm_rag"), odd]

    results = substansi.run_substance(items, None, None, {}, None, None)

    assert sorted(r["item_id"] for r in results) == sorted(i["item_id"] for i in items)


# --- kategorisasi dan urutan tahap --------------------------------------------------------------

def test_the_rule_checks_receive_the_tor_and_rab_to_place_their_quotes(monkeypatch):
    seen = []
    monkeypatch.setattr(orch.review_format, "run_format_check", lambda check, items, tor=None, rab=None: seen.append((tor, rab)) or [])
    ctx = with_extraction(make_ctx([]))

    orch.run_format_check(None, ctx)
    orch.run_reference_table_check(None, ctx)

    assert ctx.extraction.rab is not None
    assert seen == [(ctx.extraction.tor, ctx.extraction.rab)] * 2


def test_categorization_receives_the_tor_the_categories_and_the_snapshot_and_records_its_prompt(monkeypatch):
    seen, searched = [], []
    monkeypatch.setattr(orch.kategorisasi, "run_categorization", lambda *args: seen.append(args) or {"status": SESUAI})
    monkeypatch.setattr(orch.kategorisasi, "category_client", lambda: FakeLLM("tor-screen2", "{}"))
    monkeypatch.setattr(orch.review_references, "retrieve_for_categories", lambda rows, tor: searched.append(rows) or {})
    ctx = with_extraction(make_ctx([]))
    ctx.screening_2 = [{"code": "K1"}, {"code": "K4", "is_fallback": True}]

    orch.run_categorization(None, ctx)

    ((claimed, categories, tor, snapshot, trace),) = seen
    assert (claimed, categories, snapshot["ro_code"]) == ("K2", ctx.screening_2, "4492")
    assert tor is ctx.extraction.tor
    assert searched == [[{"code": "K1"}]]  # acuan hanya dicari untuk kategori strategis
    assert trace is ctx.provenance["llm"]["kategorisasi"]  # hasil per kategori dari model masuk ke provenance
    assert trace == {"model": "tor-screen2", "prompt_version": orch.kategorisasi.PROMPT_VERSION, "acuan": {}}


def test_categorization_gets_the_screening_2_references_and_survives_a_failed_search(monkeypatch):
    seen = []
    monkeypatch.setattr(orch.kategorisasi, "run_categorization", lambda *args, **kwargs: seen.append(kwargs) or {"status": SESUAI})
    monkeypatch.setattr(orch.kategorisasi, "category_client", lambda: FakeLLM("tor-screen2", "{}"))
    found = {"K1": [{"id": "a", "title": "PKPN", "section": "Bab I", "text": "isi"}]}
    monkeypatch.setattr(orch.review_references, "retrieve_for_categories", lambda rows, tor: found)
    ctx = with_extraction(make_ctx([]))
    ctx.screening_2 = [{"code": "K1"}]
    orch.run_categorization(None, ctx)
    assert seen[-1] == {"references": found} and ctx.provenance["llm"]["kategorisasi"]["acuan"] == {"K1": ["a"]}

    def down(rows, tor):
        raise RuntimeError("qdrant mati")

    monkeypatch.setattr(orch.review_references, "retrieve_for_categories", down)
    ctx = with_extraction(make_ctx([]))
    ctx.screening_2 = [{"code": "K1"}]
    orch.run_categorization(None, ctx)
    assert seen[-1] == {} and ctx.provenance["llm"]["kategorisasi"]["acuan_error"] == "Pencarian dokumen acuan gagal"


def test_the_identity_from_the_tor_reaches_the_provenance_and_tim_b_gets_the_ro_code_header(storage, monkeypatch):
    llm_a, llm_b = FakeLLM("tim-a-7b", {}), FakeLLM("tim-b-8b", {"lolos": False, "alasan": "Tidak selaras.", "bukti": [], "saran": ""})
    clients(monkeypatch, llm_a, llm_b)
    monkeypatch.setattr(orch.ingestion_tor_rab, "extract", lambda tor, rab, tables: extract_result(identitas={"rincian_output": "Konferensi Pers"}))
    ctx = make_ctx([tim_b_item()])

    orch.run_extraction(FakeDB(), ctx)
    orch.run_substance(None, ctx)

    assert ctx.provenance["extraction"]["identitas"] == {"rincian_output": "Konferensi Pers"}
    # Format SFT Tim B: kepala "TOR <kode RO>", tanpa blok identitas RO.
    assert llm_b.calls[0][1].startswith("TOR 4492\n") and "IDENTITAS" not in llm_b.calls[0][1]


def test_neither_substance_nor_categorization_waits_for_the_reference_search():
    assert Stage.RETRIEVAL not in orch.DEPENDS_ON[Stage.SUBSTANCE_ASSESSMENT]
    assert orch.DEPENDS_ON[Stage.CATEGORIZATION] == (Stage.SECTIONING,)  # acuan kategorisasi dicari di tahapnya sendiri
    assert orch.DEFAULT_STAGES[Stage.SECTIONING] is orch.run_sectioning


# --- retrieval dan item llm_rag ------------------------------------------------------------

def ref(chunk_id="c1", **extra):
    fields = {"chunk_id": chunk_id, "document_id": "6f1c0a52-8d5e-4a0b-9d0e-3b2f6d8a1c11", "title": "PMK 41", "section": "Pasal 5",
              "pages": (17,), "text": "Batas biaya pendukung 30 persen.", "score": 0.8, **extra}
    return Reference(**fields)


def rag_item(code="II.A.1", **extra):
    fields = {"inspection_type": "substance", "method": "llm_rag", "builtin": False, "executor": "app", "applies_to": "tor",
              "evidence_requirements": {"tor_sections": ["biaya"], "reference_types": ["pmk"]}, **extra}
    return item(code, **fields)


def test_retrieval_searches_only_for_the_llm_rag_items(monkeypatch):
    calls = []
    monkeypatch.setattr(orch.review_references, "retrieve_for_item", lambda it, tor, year: calls.append(("item", it["display_code"], year)) or [ref()])
    ctx = with_extraction(make_ctx([rag_item(), tim_b_item()]))
    ctx.request.fiscal_year = 2027
    ctx.screening_2 = [{"code": "K1"}]  # kategorisasi tidak memicu pencarian

    orch.run_retrieval(None, ctx)

    assert calls == [("item", "II.A.1", 2027)]  # item llm biasa tidak mencari acuan
    assert [r.chunk_id for r in ctx.references["id-II.A.1"]] == ["c1"]
    assert ctx.provenance["retrieval"] == {"items": {"II.A.1": ["c1"]}, "items_without_references": []}


def test_retrieval_does_nothing_for_a_checklist_with_only_categories(monkeypatch):
    monkeypatch.setattr(orch.review_references, "retrieve_for_item", lambda *a: pytest.fail("tidak boleh mencari"))
    ctx = with_extraction(make_ctx([tim_b_item()]))
    ctx.screening_2 = [{"code": "K1"}]

    orch.run_retrieval(None, ctx)

    assert "retrieval" not in ctx.provenance


def test_an_empty_search_is_not_an_error_but_is_recorded(monkeypatch):
    monkeypatch.setattr(orch.review_references, "retrieve_for_item", lambda it, tor, year: [])
    ctx = with_extraction(make_ctx([rag_item()]))

    orch.run_retrieval(None, ctx)

    assert ctx.retrieval_errors == {} and ctx.references == {"id-II.A.1": []}
    assert ctx.provenance["retrieval"]["items_without_references"] == ["II.A.1"]


def test_retrieval_does_nothing_when_no_item_needs_reference_documents(monkeypatch):
    monkeypatch.setattr(orch.review_references, "retrieve_for_item", lambda *a: pytest.fail("tidak boleh mencari"))
    ctx = with_extraction(make_ctx([tim_a_item(), tim_b_item()]))

    orch.run_retrieval(None, ctx)

    assert ctx.references == {} and "retrieval" not in ctx.provenance


def test_one_failed_search_only_affects_its_item_but_all_failing_fails_the_stage(monkeypatch):
    def search(it, tor, year):
        if it["display_code"] == "II.B.1":
            raise RuntimeError("qdrant mati")
        return [ref()]

    monkeypatch.setattr(orch.review_references, "retrieve_for_item", search)
    ctx = with_extraction(make_ctx([rag_item("II.A.1"), rag_item("II.B.1")]))

    orch.run_retrieval(None, ctx)

    assert ctx.retrieval_errors == {"id-II.B.1": "Pencarian dokumen acuan gagal"} and "id-II.A.1" in ctx.references
    monkeypatch.setattr(orch.review_references, "retrieve_for_item", lambda *a: (_ for _ in ()).throw(RuntimeError("qdrant mati")))
    with pytest.raises(RuntimeError, match="semua pencarian"):
        orch.run_retrieval(None, with_extraction(make_ctx([rag_item("II.A.1"), rag_item("II.B.1")])))


def test_retrieval_is_skipped_without_a_tor():
    ctx = with_extraction(make_ctx([rag_item()]), tor=None)

    with pytest.raises(orch.StageSkipped, match="TOR"):
        orch.run_retrieval(None, ctx)


def test_a_rag_item_is_judged_with_its_references_and_cited_page(monkeypatch):
    llm_b = FakeLLM("tim-b", {"bukti": [
        {"id": "T1", "bagian": "Biaya yang Diperlukan", "isi": "Biaya Rp. 437.750.000."},
        {"id": "R1", "bagian": "PMK 41", "isi": "Batas biaya pendukung 30 persen."}],
        "alasan": "Sesuai batas.", "lolos": True, "saran": ""})
    clients(monkeypatch, None, llm_b)
    ctx = with_extraction(make_ctx([rag_item("II.C.9")]))  # item tambahan ROCAN: bagian TOR dari formulirnya
    ctx.references["id-II.C.9"] = [ref()]

    orch.run_substance(None, ctx)

    [result] = ctx.results[Stage.SUBSTANCE_ASSESSMENT]
    assert result["status"] == SESUAI
    assert result["evidence"][1] == {"source": "reference_document", "section": "PMK 41 — Pasal 5", "quote": "Batas biaya pendukung 30 persen.",
                                     "page": 17, "document_id": "6f1c0a52-8d5e-4a0b-9d0e-3b2f6d8a1c11"}
    assert '<e id="R1" s="PMK 41" h="17">Pasal 5: ' in llm_b.calls[0][1]


def test_a_rag_item_says_why_when_the_retrieval_stage_did_not_finish(monkeypatch):
    llm_b = FakeLLM("tim-b", {"bukti": [], "alasan": "x", "lolos": False, "saran": "y"})
    clients(monkeypatch, None, llm_b)
    ctx = with_extraction(make_ctx([rag_item(), tim_b_item()]))
    ctx.problems[Stage.RETRIEVAL] = "Tahap pencarian dokumen acuan gagal: terjadi kesalahan pada tahap ini"

    orch.run_substance(None, ctx)

    results = {r["item_id"]: r for r in ctx.results[Stage.SUBSTANCE_ASSESSMENT]}
    assert results["id-II.A.1"]["error_reason"].startswith("Tahap pencarian dokumen acuan gagal")
    assert len(llm_b.calls) == 1  # item llm biasa tetap dinilai; hanya item llm_rag yang tidak punya rujukan


def test_retrieval_is_now_a_real_stage():
    assert orch.DEFAULT_STAGES[Stage.RETRIEVAL] is orch.run_retrieval


# --- tahap pemeriksaan tabel acuan (IV.B, IV.C, IV.D) ------------------------------------------------

def reference_item(code, method="lookup"):
    return item(code, inspection_type="reference_table", method=method, executor="app")


def reference_format_check():
    return {"ruleset_version": "tima-rules (uji)", "peringatan": [], "items": [
        {"item_code": "IV.B.1", "status": SESUAI, "alasan": "Seluruh kode akun sesuai BAS.", "bukti": [{"dokumen": "RAB", "bagian": "$.struktur[0]", "kutipan": "Belanja Bahan"}]},
        {"item_code": "IV.C.1", "status": TIDAK, "alasan": "Satu uraian melebihi SBM.", "bukti": [], "saran": "Turunkan harga satuan sesuai SBM."},
        {"item_code": "IV.D.1", "status": ERROR_STATUS, "alasan": "Perlu ditinjau manual", "bukti": [], "rincian": DETAIL},
        {"item_code": "I.A.1", "status": SESUAI, "alasan": "ada", "bukti": []},
    ]}


DETAIL = {"title": "Rincian Reviu Komponen Biaya Pendukung", "reference": None,
          "tables": [{"title": "Rincian Komponen Pendukung", "headers": ["No"], "rows": [["1"]]}]}


def test_the_reference_table_stage_reads_iv_b_to_d_from_the_rule_results_of_tim_a():
    ctx = with_extraction(make_ctx([reference_item("IV.B.1"), reference_item("IV.C.1"), reference_item("IV.D.1", "rule"), item("I.A.1")]),
                          format_check=reference_format_check())

    orch.run_reference_table_check(None, ctx)

    results = {r["item_id"]: r for r in ctx.results[Stage.REFERENCE_TABLE_CHECK]}
    assert set(results) == {"id-IV.B.1", "id-IV.C.1", "id-IV.D.1"}  # I.A.1 milik tahap format, bukan tahap ini
    assert results["id-IV.B.1"]["status"] == SESUAI and results["id-IV.B.1"]["evidence"] == [{"source": "rab", "section": "$.struktur[0]", "quote": "Belanja Bahan"}]
    assert results["id-IV.C.1"]["status"] == TIDAK and results["id-IV.C.1"]["recommendation"] == "Turunkan harga satuan sesuai SBM."
    assert results["id-IV.D.1"]["status"] == ERROR_STATUS and results["id-IV.D.1"]["error_reason"] == "Perlu ditinjau manual"
    assert results["id-IV.D.1"]["detail_table"] == DETAIL  # tabel tetap ada walau Tim A tidak bisa memutuskan
    assert "detail_table" not in results["id-IV.B.1"]

    items = {i["item_id"]: i for i in orch.build_hasil_ai(ctx, datetime.now(timezone.utc))["items"]}
    assert items["id-IV.D.1"]["detail_table"] == DETAIL and "detail_table" not in items["id-IV.B.1"]


def test_the_reference_table_stage_is_skipped_without_the_rule_results():
    ctx = with_extraction(make_ctx([reference_item("IV.B.1")]), format_check=None)

    with pytest.raises(orch.StageSkipped, match="jalur fallback"):
        orch.run_reference_table_check(None, ctx)


def test_the_reference_table_stage_is_a_real_stage_now():
    assert orch.DEFAULT_STAGES[Stage.REFERENCE_TABLE_CHECK] is orch.run_reference_table_check


def test_a_manual_check_mark_reaches_the_ai_result_only_where_it_was_given():
    flagged, plain = tim_a_item("I.Q.1"), tim_a_item("I.P.1")
    ctx = make_ctx([flagged, plain])
    result = {"status": "Sesuai", "explanation": "Ada.", "recommendation": "", "evidence": [], "calculation": None, "error_reason": None}
    ctx.results[orch.stage_for_item(flagged)] = [
        {**result, "item_id": "id-I.Q.1", "needs_check": "Bukti kutipan tidak ditemukan di TOR"}, {**result, "item_id": "id-I.P.1"}]

    items = {i["item_id"]: i for i in orch.build_hasil_ai(ctx, datetime.now(timezone.utc))["items"]}

    assert items["id-I.Q.1"]["needs_check"] == "Bukti kutipan tidak ditemukan di TOR"
    assert "needs_check" not in items["id-I.P.1"]


def test_the_aspects_of_a_many_aspect_item_reach_the_ai_result():
    five_w = tim_b_item("II.B.1")
    ctx = make_ctx([five_w])
    aspects = [{"kode": "WHAT", "lolos": True, "alasan": "Ada."}, {"kode": "WHY", "lolos": False, "alasan": "Tidak ada."}]
    ctx.results[orch.stage_for_item(five_w)] = [{"item_id": "id-II.B.1", "status": "Tidak Sesuai atau perlu revisi", "explanation": "x",
                                                 "recommendation": "", "evidence": [], "calculation": None, "error_reason": None,
                                                 "aspects": aspects}]

    [result] = orch.build_hasil_ai(ctx, datetime.now(timezone.utc))["items"]

    assert result["aspects"] == aspects


def test_the_references_found_for_an_rag_item_reach_the_ai_result():
    rag = tim_b_item("II.A.1")
    ctx = make_ctx([rag])
    found = [{"code": "R1", "title": "Renstra", "section": "Bab 3", "pages": [159], "score": 0.71, "text": "Sasaran 1",
              "document_id": None, "cited": False}]
    ctx.results[orch.stage_for_item(rag)] = [{"item_id": "id-II.A.1", "status": "Sesuai", "explanation": "x", "recommendation": "",
                                              "evidence": [], "calculation": None, "error_reason": None, "references": found}]

    [result] = orch.build_hasil_ai(ctx, datetime.now(timezone.utc))["items"]

    assert result["references"] == found
