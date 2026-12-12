"""LLM Tim A dengan bahan dari pipeline Tim A (``tor_rab_checklist``): pesan user apa adanya dan aturan gabungannya."""
import ast
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.schemas.result import ERROR_STATUS
from app.services.ingestion_tor_rab import tima
from app.services.review import tim_a
from app.services.review.documents import ExtractionFormatError, TorDocument, parse_rab, parse_tim_a, parse_tor

SESUAI, TIDAK = "Sesuai", "Tidak Sesuai atau perlu revisi"
TRC = Path(__file__).resolve().parents[1] / "third_party" / "tima" / "checklist" / "tor_rab_checklist.py"
HEAD = "Kegiatan: Koordinasi\nRincian Output: Laporan\nVolume Rincian Output: 24 Laporan\n\n"
DASAR = "Permen Nomor 1 Tahun 2022 tentang Organisasi dan Tata Kerja."
GAMBARAN = "Kegiatan ini menghasilkan 24 laporan evaluasi kinerja."
MSG_M = (HEAD + "Butir dinilai: I.M.2 Dasar Hukum, I.M.3 Gambaran Umum, I.M.1 Latar Belakang\n\n"
         f"Bagian: Latar Belakang\nLatar umum.\n\n## a. Dasar Hukum\n{DASAR}\n\n## b. Gambaran Umum\n{GAMBARAN}")
MSG_Q = HEAD + "Butir dinilai: I.Q Biaya yang Diperlukan\n\nBagian: Biaya yang Diperlukan\nTotal biaya sebesar Rp437.750.000."


def field(label, found=True, present=True, filled=True, inside=None):
    return {"label": label, "label_ditemukan": found, "ada": present, "terisi": filled, "di_dalam_induk": inside}


def butir(**changes):
    fields = {"I.M.1": field("Latar Belakang"), "I.M.2": field("Dasar Hukum", inside=True),
              "I.M.3": field("Gambaran Umum", inside=True), "I.Q": field("Biaya yang Diperlukan")}
    fields.update(changes)
    return fields


def material(units=None, fields=None, cost=437750000):
    return {"unit": units if units is not None else [{"kode": ["I.M.2", "I.M.3", "I.M.1"], "pesan": MSG_M},
                                                    {"kode": ["I.Q"], "pesan": MSG_Q}],
            "butir": fields or butir(), "biaya_tor": cost}


def tor(**kwargs):
    base = parse_tor([{"section_title": "Latar Belakang", "context": "Isi lain yang tidak dikirim ke model."}])
    return TorDocument(base.sections, tim_a=parse_tim_a(material(**kwargs)))


def rab(allocation=437750000):
    return parse_rab({"parser_version": "1.21", "metadata": {}, "struktur": [], "total": {"alokasi_dana": allocation}})


def item(code, enabled=True):
    return {"item_id": f"id-{code}", "display_code": code, "enabled": enabled}


M_ITEMS = [item("I.M.1"), item("I.M.2"), item("I.M.3")]


class FakeLLM:
    model = "uji"

    def __init__(self, answer):
        self.answer, self.calls, self.schemas = answer, [], []

    def complete(self, system, user, schema=None):
        self.calls.append((system, user))
        self.schemas.append(schema)
        return self.answer if isinstance(self.answer, str) else json.dumps(self.answer)


def verdict(logis, reason, saran=""):
    return {"logis": logis, "alasan": reason, "saran": saran}


def good_m():
    return {"I.M.2": verdict(True, f"Menyebut '{DASAR}'."), "I.M.3": verdict(True, "Menyebut '24 laporan evaluasi kinerja'."),
            "I.M.1": verdict(True, "Kedua sub-bagian memenuhi.")}


def judge(items, document, answer, rab_doc=None, trace=None):
    llm = FakeLLM(answer)
    results = {r["item_id"]: r for r in tim_a.review_tim_a(items, document, {}, rab_doc, llm, trace)}
    return results, llm


# --- prompt -----------------------------------------------------------------------------------------------------------

def tim_a_system_prompts():
    tree = ast.parse(TRC.read_text(encoding="utf-8"))
    node = next(n for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "SYSTEM_PROMPTS")
    return ast.literal_eval(node.value)


@pytest.mark.parametrize("unit, bagian", [("M", "I.M"), ("O", "I.O"), ("I.N.1", "I.N"), ("I.P", "I.P"), ("I.Q", "I.Q"), ("I.R", "I.R")])
def test_the_system_prompt_is_the_one_in_tor_rab_checklist_word_for_word(unit, bagian):
    assert tim_a.system_prompt(bagian) == tim_a_system_prompts()[unit]


def test_the_model_gets_the_tim_a_message_as_is_not_the_sections_of_the_app():
    results, llm = judge(M_ITEMS, tor(), good_m())

    assert llm.calls[0][1] == MSG_M
    assert list(llm.schemas[0]["properties"]) == ["I.M.2", "I.M.3", "I.M.1"]
    assert results["id-I.M.2"]["status"] == SESUAI and results["id-I.M.2"]["evidence"][0]["quote"] == DASAR.rstrip(".")


@pytest.mark.parametrize("allocation, shown", [(437750000, "Rp437.750.000"), (None, "tidak tersedia (RAB tidak dilampirkan)")])
def test_the_cost_message_ends_with_the_rab_block_of_tim_a(allocation, shown):
    trace: dict = {}
    judge([item("I.Q.1")], tor(), {"I.Q": verdict(True, "Menyebut 'Total biaya sebesar Rp437.750.000'.")},
          rab(allocation) if allocation else None, trace)

    assert trace["Tim A I.Q"][0]["total_biaya_rab"] == shown and trace["Tim A I.Q"][0]["sumber_prompt"] == "tor_rab_checklist"


def test_the_cost_message_sent_is_the_tim_a_message_plus_the_allocation():
    _, llm = judge([item("I.Q.1")], tor(), {"I.Q": verdict(True, "Menyebut 'Total biaya sebesar Rp437.750.000'.")}, rab())

    assert llm.calls[0][1] == MSG_Q + "\n\nData Pembanding RAB (hasil ekstraksi RAB, bukan isi TOR):\nTotal Biaya RAB: Rp437.750.000"


# --- aturan gabungan ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("state, reason, advice", [
    (field("Dasar Hukum", found=False, present=False, filled=False), "Label atau bagian Dasar Hukum tidak terdeteksi di TOR.",
     "Tambahkan bagian Dasar Hukum dengan judul yang jelas."),
    (field("Dasar Hukum", found=False), "Informasi terkait Dasar Hukum ditemukan di TOR, tetapi label/judul Dasar Hukum tidak ada, "
     "sehingga butir ini tidak dinilai model.", "Cantumkan bagian Dasar Hukum dengan judul yang jelas."),
    (field("Dasar Hukum", filled=False), 'Label Dasar Hukum ditemukan, tetapi isinya kosong atau "-".', "Lengkapi isi Dasar Hukum."),
])
def test_an_item_without_a_heading_or_content_is_decided_by_the_rule_not_the_model(state, reason, advice):
    results, _ = judge(M_ITEMS, tor(fields=butir(**{"I.M.2": state})), {**good_m(), "I.M.2": verdict(True, f"Menyebut '{DASAR}'.")})

    assert (results["id-I.M.2"]["status"], results["id-I.M.2"]["explanation"], results["id-I.M.2"]["recommendation"]) == (TIDAK, reason, advice)
    assert results["id-I.M.1"]["status"] == TIDAK and "Sub-bagian yang belum memenuhi: Dasar Hukum." in results["id-I.M.1"]["explanation"]


def test_a_bagian_without_a_unit_is_decided_by_rules_without_calling_the_model():
    absent = field("Biaya yang Diperlukan", found=False, present=False, filled=False)
    results, llm = judge([item("I.Q.1")], tor(units=[], fields=butir(**{"I.Q": absent}), cost=None), {}, rab())

    assert llm.calls == [] and results["id-I.Q.1"]["status"] == TIDAK
    assert results["id-I.Q.1"]["explanation"] == "Label atau bagian Biaya yang Diperlukan tidak terdeteksi di TOR."


def test_a_passing_parent_explains_that_its_children_pass_inside_it_and_takes_their_evidence():
    results, _ = judge(M_ITEMS, tor(), good_m())

    parent = results["id-I.M.1"]
    assert parent["status"] == SESUAI and "needs_check" not in parent
    assert parent["explanation"] == ("Kedua sub-bagian memenuhi. Sub-bagian Dasar Hukum serta Gambaran Umum memenuhi dan berada "
                                     "di dalam Latar Belakang.")
    assert [e["quote"] for e in parent["evidence"]] == [DASAR.rstrip("."), "24 laporan evaluasi kinerja"]


def test_a_child_outside_its_parent_fails_the_parent_but_is_still_judged_on_its_content():
    results, llm = judge(M_ITEMS, tor(fields=butir(**{"I.M.3": field("Gambaran Umum", inside=False)})), good_m())

    assert len(llm.calls) == 1 and results["id-I.M.3"]["status"] == SESUAI
    assert results["id-I.M.1"]["status"] == TIDAK
    assert results["id-I.M.1"]["explanation"] == "Gambaran Umum ditemukan di luar Latar Belakang."
    assert results["id-I.M.1"]["recommendation"] == "Pindahkan Gambaran Umum ke dalam Latar Belakang."


def test_a_parent_without_its_heading_fails_by_rule():
    no_parent = field("Latar Belakang", found=False, present=False, filled=False)
    results, _ = judge(M_ITEMS, tor(fields=butir(**{"I.M.1": no_parent})), good_m())

    assert results["id-I.M.1"]["status"] == TIDAK
    assert results["id-I.M.1"]["explanation"] == "Label atau bagian Latar Belakang tidak terdeteksi di TOR."


def test_a_parent_the_model_rejects_keeps_the_models_reason():
    answer = {**good_m(), "I.M.1": verdict(False, "Latar belakang tidak terkait RO.", "Kaitkan dengan RO.")}
    results, _ = judge(M_ITEMS, tor(), answer)

    assert (results["id-I.M.1"]["status"], results["id-I.M.1"]["explanation"]) == (TIDAK, "Latar belakang tidak terkait RO.")


def test_a_parent_whose_child_could_not_be_judged_is_an_error_not_a_fail():
    answer = {key: value for key, value in good_m().items() if key != "I.M.3"}
    results, _ = judge(M_ITEMS, tor(), answer)

    assert results["id-I.M.3"]["error_reason"] == "Model tidak menjawab butir ini"
    assert results["id-I.M.1"]["status"] == ERROR_STATUS
    assert results["id-I.M.1"]["error_reason"] == "Sub-bagian yang belum dapat dinilai: Gambaran Umum."


def test_a_disabled_child_still_counts_for_its_parent_but_is_not_returned():
    answer = {**good_m(), "I.M.3": verdict(False, "Tanpa volume.", "Tambahkan volume.")}
    results, _ = judge([item("I.M.1"), item("I.M.2")], tor(), answer)

    assert sorted(results) == ["id-I.M.1", "id-I.M.2"] and results["id-I.M.1"]["status"] == TIDAK


@pytest.mark.parametrize("answer", [
    {"I.M.2": {"logis": "true", "alasan": f"Menyebut '{DASAR}'.", "saran": ""}, "I.M.3": verdict(True, "x '24 laporan evaluasi kinerja'"),
     "I.M.1": verdict(True, "y")},
    {"logis": True, "alasan": f"Menyebut '{DASAR}'.", "saran": ""},  # satu penilaian untuk seluruh unit
])
def test_answers_are_read_as_leniently_as_tim_a_does(answer):
    results, _ = judge(M_ITEMS, tor(), answer)

    assert results["id-I.M.2"]["status"] == SESUAI


# --- I.Q: total biaya TOR vs alokasi dana RAB (cek_biaya_rab) -----------------------------------------------------------

def test_a_cost_different_from_the_rab_allocation_fails_even_when_the_model_passes_it():
    results, _ = judge([item("I.Q.1")], tor(), {"I.Q": verdict(True, "Menyebut 'Total biaya sebesar Rp437.750.000'.")}, rab(400000000))

    result = results["id-I.Q.1"]
    assert result["status"] == TIDAK and "needs_check" not in result
    assert result["explanation"].endswith("Biaya di TOR Rp437.750.000 berbeda dengan total RAB Rp400.000.000.")
    assert result["recommendation"] == "Samakan nilai biaya di TOR dengan total RAB (Rp400.000.000) atau perbarui RAB."


def test_the_same_cost_keeps_the_models_pass():
    results, _ = judge([item("I.Q.1")], tor(), {"I.Q": verdict(True, "Menyebut 'Total biaya sebesar Rp437.750.000'.")}, rab())

    assert results["id-I.Q.1"]["status"] == SESUAI


def test_without_a_rab_allocation_the_cost_item_fails():
    results, _ = judge([item("I.Q.1")], tor(), {"I.Q": verdict(True, "Menyebut 'Total biaya sebesar Rp437.750.000'.")}, None)

    assert results["id-I.Q.1"]["status"] == TIDAK
    assert "Total Biaya RAB tidak tersedia" in results["id-I.Q.1"]["explanation"]


def test_an_unreadable_tor_cost_leaves_the_models_verdict():
    results, _ = judge([item("I.Q.1")], tor(cost=None), {"I.Q": verdict(True, "Menyebut 'Total biaya sebesar Rp437.750.000'.")},
                       rab(400000000))

    assert results["id-I.Q.1"]["status"] == SESUAI


# --- kontrak dan ekstraksi ----------------------------------------------------------------------------------------------

def test_without_material_the_app_builds_the_prompt_from_the_sections():
    document = parse_tor([{"section_title": "Latar Belakang", "context": "Isi lain yang tidak dikirim ke model."}])
    _, llm = judge(M_ITEMS, document, good_m())

    assert "Isi lain yang tidak dikirim ke model." in llm.calls[0][1]


@pytest.mark.parametrize("value", [
    [], {"unit": []}, {"unit": [{"kode": ["I.X"], "pesan": "x"}], "butir": {}}, {"unit": [{"kode": ["I.P"], "pesan": " "}], "butir": {}},
    {"unit": [], "butir": {"I.P": {"label": "x", "label_ditemukan": "ya", "ada": True, "terisi": True}}},
    {"unit": [], "butir": {"Z": field("x")}},
])
def test_a_malformed_tim_a_material_is_rejected(value):
    with pytest.raises(ExtractionFormatError):
        parse_tim_a(value)


def test_the_material_is_read_from_the_extraction():
    parsed = parse_tim_a(material())

    assert parsed.unit_for(["I.M.1"]).content == f"Latar umum.\n\n## a. Dasar Hukum\n{DASAR}\n\n## b. Gambaran Umum\n{GAMBARAN}"
    assert parsed.field("I.M.3").inside_parent is True and parsed.tor_cost == 437750000
    assert parse_tim_a(None) is None and parse_tim_a(material(cost=None)).tor_cost is None


def fake_trc(q_message):
    units = [{"unit": "I.Q", "codes": ["I.Q"], "messages": [{"role": "system", "content": "s"}, {"role": "user", "content": q_message}]}]
    recs = {"I.Q": {"label": "Biaya yang Diperlukan", "label_found": True, "present": True, "context": "Total Rp5.000.",
                    "di_dalam_induk": None}}
    return SimpleNamespace(build_units=lambda doc, sp, alokasi: (units, recs), rab_block=lambda alokasi: "\n\nRAB: tidak tersedia",
                           total_tor=lambda text: 5000)


def test_the_extraction_stores_the_tim_a_messages_without_the_rab_block():
    result = tima.tim_a_material(fake_trc("pesan I.Q\n\nRAB: tidak tersedia"), {})

    assert result == {"unit": [{"kode": ["I.Q"], "pesan": "pesan I.Q"}], "biaya_tor": 5000,
                      "butir": {"I.Q": {"label": "Biaya yang Diperlukan", "label_ditemukan": True, "ada": True, "terisi": True,
                                        "di_dalam_induk": None}}}
    assert parse_tim_a(result) is not None  # sesuai kontrak


def test_a_cost_message_without_the_expected_rab_block_is_refused():
    with pytest.raises(ValueError):
        tima.tim_a_material(fake_trc("pesan I.Q tanpa blok"), {})
