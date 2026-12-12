"""Server LLM tiruan dan ekstraksi dari berkas uji: seluruh alur review berjalan tanpa model dan tanpa modul ekstraksi Tim A."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.schemas.result import ERROR_STATUS
from app.services import review_orchestrator as orch
from app.services.llm import OpenAICompatibleClient
from app.services.review import dev_extraction, kategorisasi, tim_a, tim_b
from app.services.review.documents import parse_extraction, parse_tor

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "docs" / "api" / "examples" / "team-a"
spec = importlib.util.spec_from_file_location("fake_llm_server", ROOT / "backend" / "scripts" / "fake_llm_server.py")
fake = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fake)


class FakeClient:
    """Menjawab seperti server tiruan tanpa jaringan."""
    model = "fake"

    def complete(self, system, user, schema=None):
        return fake.answer(system, user)


def tor():
    return parse_tor(json.loads((EXAMPLES / "tor.example.json").read_text(encoding="utf-8")))


def rab():
    return parse_extraction({**fake_result()}).rab


def fake_result():
    return {"schema_version": "2.0", "tor": json.loads((EXAMPLES / "tor.example.json").read_text(encoding="utf-8")),
            "rab": json.loads((EXAMPLES / "rab.example.json").read_text(encoding="utf-8")), "format_check": None,
            "extraction_path": "team1", "warnings": []}


# --- jawaban tiruan lolos pemeriksaan pipeline ---------------------------------------------------

def test_every_tim_a_item_gets_a_valid_answer_and_missing_sections_are_reported_not_errors():
    items = [{"item_id": code, "display_code": code, "enabled": True} for code in tim_a.TIM_A_CRITERIA]

    results = {r["item_id"]: r for r in tim_a.review_tim_a(items, tor(), {"activity_name": "K", "ro_name": "R"}, None, FakeClient())}

    assert len(results) == len(items) and all(r["status"] != ERROR_STATUS for r in results.values()), results
    assert results["I.Q.1"]["status"] == "Sesuai" and results["I.Q.1"]["evidence"][0]["quote"]
    assert results["I.N.1"]["status"] == "Tidak Sesuai atau perlu revisi"  # contoh TOR tidak memuat Penerima Manfaat
    assert results["I.M.1"]["status"] == "Sesuai"  # induk lolos karena anaknya lolos


def test_tim_b_answers_are_accepted_for_a_tor_item_a_tor_and_rab_item_and_a_rag_item():
    base = {"inspection_type": "substance", "method": "llm", "builtin": False, "enabled": True, "criterion": "Apakah sesuai?",
            "pass_criteria": "Sesuai.", "evidence_requirements": {"tor_sections": ["biaya", "kurun_waktu"]}}
    items = [{**base, "item_id": f"i{n}", "display_code": f"X.{n}", "criterion": f"Apakah butir {n} terpenuhi?", "applies_to": applies}
             for n, applies in enumerate(["tor", "tor_rab", "tor", "tor_rab", "tor", "tor"])]
    items.append({**base, "item_id": "rag", "display_code": "X.rag", "method": "llm_rag", "applies_to": "tor"})

    results = tim_b.review_tim_b(items, tor(), rab(), {"ro_code": "4492"}, FakeClient())

    assert len(results) == 7 and all(r["status"] != ERROR_STATUS for r in results), results
    assert {r["status"] for r in results} == {"Sesuai", "Tidak Sesuai atau perlu revisi"}  # jawabannya bervariasi
    assert all("(jawaban tiruan)" in r["explanation"] for r in results)


def test_tim_b_answer_with_reference_evidence_is_accepted(monkeypatch):
    from app.services.review.references import Reference

    item = {"item_id": "rag", "display_code": "II.A.1", "inspection_type": "substance", "method": "llm_rag", "builtin": False,
            "enabled": True, "applies_to": "tor", "criterion": "Selaras dengan renstra?", "pass_criteria": "Selaras.",
            "evidence_requirements": {"tor_sections": ["biaya"]}}
    ref = Reference(chunk_id="c", document_id=None, title="Renstra", section="Bab I", pages=(3,), text="Sasaran strategis tahun 2026.", score=0.9)

    [result] = tim_b.review_tim_b([item], tor(), None, {}, FakeClient(), references={"rag": [ref]})

    assert result["status"] != ERROR_STATUS, result


def test_categorization_answers_from_the_fake_model_can_be_read(monkeypatch):
    monkeypatch.setattr(kategorisasi, "category_client", lambda: FakeClient())
    categories = [{"code": "K1", "is_active": True, "is_fallback": False, "traits": ["operasional dasar", "pemeliharaan rutin"], "example": "contoh"},
                  {"code": "K2", "is_active": True, "is_fallback": False, "traits": ["prioritas Menteri"], "example": ""},
                  {"code": "K4", "is_active": True, "is_fallback": True, "traits": []}]

    result = kategorisasi.run_categorization("K2", categories, parse_tor([{"section_title": "Latar Belakang", "context": "Isi TOR."}]), {"ro_code": "956"})

    assert result["status"] != ERROR_STATUS, result
    assert result["recommended_category"] in ("K1", "K4")


# --- server HTTP -----------------------------------------------------------------------------

def post(client, system, user):
    return client.post("/v1/chat/completions", json={"model": "m", "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})


def test_the_server_speaks_the_openai_chat_format_and_the_real_client_can_use_it():
    app_client = TestClient(fake.create_app("ok"))
    system, user = tim_a.system_prompt("I.Q"), tim_a.user_prompt("I.Q", "K", "R", "1 Dokumen", "Jumlah biaya yang dibutuhkan sebesar Rp. 1.000.000,- dari PNBP.")

    body = post(app_client, system, user).json()

    assert body["choices"][0]["message"]["role"] == "assistant"
    assert json.loads(body["choices"][0]["message"]["content"])["I.Q"]["logis"] is True
    sdk = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **kw: SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=post(app_client, system, user).json()["choices"][0]["message"]["content"]))]))))
    assert "I.Q" in OpenAICompatibleClient("http://x", "", "m", 5, 100, sdk=sdk).complete(system, user)


@pytest.mark.parametrize("mode, check", [
    ("bad_json", lambda r: r.json()["choices"][0]["message"]["content"] == "ini bukan json"),
    ("empty", lambda r: r.json()["choices"][0]["message"]["content"] == ""),
    ("http_error", lambda r: r.status_code == 500),
])
def test_failure_modes_let_the_error_paths_be_tried(mode, check):
    assert check(post(TestClient(fake.create_app(mode)), tim_a.system_prompt("I.Q"), tim_a.user_prompt("I.Q", "K", "R", "1", "x")))


def test_an_unknown_mode_is_refused():
    with pytest.raises(ValueError):
        fake.create_app("rusak")


# --- ekstraksi dari berkas uji -----------------------------------------------------------------

def test_the_example_folder_can_be_used_directly_as_the_extraction_source():
    result = dev_extraction.extract_from_fixtures(str(EXAMPLES))

    extraction = parse_extraction(result)
    assert extraction.tor and extraction.rab and extraction.format_check
    assert result["warnings"] == [dev_extraction.WARNING]


def test_a_folder_named_like_the_tor_file_wins_and_a_missing_source_is_reported(tmp_path):
    (tmp_path / "TOR Pemantauan").mkdir()
    (tmp_path / "TOR Pemantauan" / "tor.json").write_text('[{"section_title": "A", "context": "x"}]', encoding="utf-8")
    (tmp_path / "tor.json").write_text('[{"section_title": "B", "context": "y"}]', encoding="utf-8")

    assert dev_extraction.extract_from_fixtures(str(tmp_path), "TOR Pemantauan.pdf")["tor"][0]["section_title"] == "A"
    assert dev_extraction.extract_from_fixtures(str(tmp_path), "lain.pdf")["tor"][0]["section_title"] == "B"
    with pytest.raises(FileNotFoundError):
        dev_extraction.extract_from_fixtures(str(tmp_path / "kosong"))


def test_the_pipeline_uses_the_fixtures_only_when_the_setting_is_given(monkeypatch):
    ctx = SimpleNamespace(run=SimpleNamespace(id="r", extraction_path=None), request=SimpleNamespace(tor_filename="t.pdf"), extracted=None,
                          extraction=None, provenance={})
    monkeypatch.setattr(orch.settings, "DEV_EXTRACTION_DIR", str(EXAMPLES))
    monkeypatch.setattr(orch.ingestion_tor_rab, "extract", lambda *a: pytest.fail("modul Tim A tidak boleh dipanggil"))
    monkeypatch.setattr(orch, "_local_file", lambda *a: pytest.fail("PDF tidak dibaca"))
    added = []

    orch.run_extraction(SimpleNamespace(add=added.append), ctx)

    assert ctx.extraction.rab is not None and ctx.run.extraction_path == "team1"
    assert "berkas uji" in ctx.provenance["extraction"]["warnings"][0]
