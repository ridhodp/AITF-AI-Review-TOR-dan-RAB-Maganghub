"""LLM Tim A: prompt (sama dengan data latih), pembacaan jawaban, dan klien."""
import json
from types import SimpleNamespace

import pytest

from app.schemas.result import ERROR_STATUS
from app.services.llm import client as llm_client
from app.services.llm import LLMError, OpenAICompatibleClient
from app.services.review import tim_a
from app.services.review.documents import NOT_FOUND, TorIdentity, parse_rab, parse_tor
from app.services.review.tim_a_criteria import TIM_A_CRITERIA

SESUAI, TIDAK = "Sesuai", "Tidak Sesuai atau perlu revisi"
DASAR = "1) Permen Nomor 1 Tahun 2022 tentang Organisasi dan Tata Kerja."
GAMBARAN = "Kegiatan ini menghasilkan 24 laporan evaluasi kinerja."
BIAYA = "Jumlah biaya yang dibutuhkan sebesar Rp. 437.750.000,- bersumber dari PNBP."
TABEL = "[table]\n| No | Nama Risiko |\n| --- | --- |\n| 1 | Cuaca ekstrem menghambat jadwal |\n[/table]"


def tor():
    return parse_tor([
        {"section_title": "Latar Belakang", "context": f"## a. Dasar Hukum\n\n{DASAR}\n\n## b. Gambaran Umum\n\n{GAMBARAN}"},
        {"section_title": "Dasar Hukum", "context": DASAR},
        {"section_title": "Biaya yang Diperlukan", "context": BIAYA},
        {"section_title": "Manajemen Risiko", "context": TABEL},
    ])


def item(code, enabled=True):
    return {"item_id": f"id-{code}", "display_code": code, "enabled": enabled}


SNAPSHOT = {"activity_name": "Koordinasi Evaluasi Kinerja", "ro_name": "Laporan Evaluasi"}


class FakeLLM:
    model = "uji"

    def __init__(self, answer):
        self.answer, self.calls, self.schemas = answer, [], []

    def complete(self, system, user, schema=None):
        self.calls.append((system, user))
        self.schemas.append(schema)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer if isinstance(self.answer, str) else json.dumps(self.answer)


def verdict(logis, reason, saran=""):
    return {"logis": logis, "alasan": reason, "saran": saran}


# --- prompt ----------------------------------------------------------------------------

def test_every_bagian_has_a_system_prompt_listing_children_before_the_parent():
    prompt = tim_a.system_prompt("I.M")

    lines = [line for line in prompt.splitlines() if line.startswith("- I.M")]
    assert [line.split()[1] for line in lines] == ["I.M.2", "I.M.3", "I.M.1"]
    assert prompt.startswith("Anda penilai TOR/KAK") and "Nilai bagian Latar Belakang pada TOR berikut." in prompt
    assert prompt.endswith('{"<kode>": {"logis": true/false, "alasan": "...", "saran": "..."}}.')


def test_only_the_beneficiary_prompt_explains_internal_and_external_k_l():
    assert "Internal K/L" in tim_a.system_prompt("I.N")
    assert all("Internal K/L" not in tim_a.system_prompt(b) for b in ("I.M", "I.O", "I.P", "I.Q", "I.R"))


def test_model_codes_are_used_in_the_prompt_not_the_checklist_codes():
    prompt = tim_a.system_prompt("I.Q")

    assert "- I.Q Biaya yang Diperlukan:" in prompt and "I.Q.1" not in prompt


def test_the_user_prompt_follows_the_training_layout():
    assert tim_a.user_prompt("I.P", "Kegiatan X", "RO Y", "12 Laporan", "Januari-Desember 2026") == (
        "Kegiatan: Kegiatan X\nRincian Output: RO Y\nVolume Rincian Output: 12 Laporan\n\n"
        "Butir dinilai: I.P Kurun Waktu Pencapaian Keluaran\n\nBagian: Kurun Waktu Pencapaian Keluaran\nJanuari-Desember 2026")


def test_identity_comes_from_the_snapshot_and_the_rab_and_says_so_when_missing():
    rab = parse_rab({"parser_version": "1.19", "metadata": {"volume": 24, "satuan_ukur": "Laporan"}, "struktur": []})

    assert tim_a.identity(SNAPSHOT, rab) == ("Koordinasi Evaluasi Kinerja", "Laporan Evaluasi", "24 Laporan")
    assert tim_a.identity({}, None) == (NOT_FOUND, NOT_FOUND, NOT_FOUND)


def test_identity_parsed_from_the_tor_comes_first_as_in_the_tim_a_spec():
    rab = parse_rab({"parser_version": "1.19", "metadata": {"volume": 24, "satuan_ukur": "Laporan"}, "struktur": []})
    parsed = TorIdentity((("kegiatan", "Pengelolaan BMN"), ("rincian_output", "Layanan Organisasi"), ("volume", "1"), ("satuan", "layanan")))

    assert tim_a.identity(SNAPSHOT, rab, parsed) == ("Pengelolaan BMN", "Layanan Organisasi", "1 layanan")
    partial = TorIdentity((("rincian_output", "Layanan Organisasi"),))
    assert tim_a.identity(SNAPSHOT, rab, partial) == ("Koordinasi Evaluasi Kinerja", "Layanan Organisasi", "24 Laporan")


def test_the_cost_prompt_is_the_tim_a_v1_1_spec_word_for_word():
    assert tim_a.system_prompt("I.Q").startswith('Anda penilai TOR/KAK (Kerangka Acuan Kerja) Kementerian Komunikasi dan Digital berdasarkan checklist reviu PMK 41/2026. Nilai bagian Biaya yang Diperlukan pada TOR berikut.\nIstilah: RAB = Rencana Anggaran Biaya; RO = Rincian Output, yaitu barang/jasa yang dihasilkan kegiatan (lihat identitas); volume = jumlah dan satuan RO.\nKriteria:\n- I.Q Biaya yang Diperlukan: LOGIS bila semua syarat terpenuhi: (1) bagian Biaya menyebut nilai TOTAL biaya/anggaran dalam rupiah (rincian per komponen tanpa nilai total belum memenuhi); (2) Total Biaya RAB tersedia pada Data Pembanding RAB; (3) nilai total biaya di TOR sama dengan Total Biaya RAB. TIDAK LOGIS bila salah satu syarat tidak terpenuhi, termasuk bila Total Biaya RAB "tidak tersedia". Pernyataan \'RAB terlampir\' atau rujukan lain ke RAB tidak wajib dan tidak memengaruhi penilaian.\n- Data Pembanding RAB berasal dari ekstraksi RAB, bukan isi TOR: jangan dikutip sebagai bukti isi TOR; boleh disebut nilainya.\nKetentuan:\n')
    assert tim_a.PROMPT_VERSION == "tim-a-v1.2"
    assert all("RAB = Rencana Anggaran Biaya" not in tim_a.system_prompt(b) for b in ("I.M", "I.N", "I.O", "I.P", "I.R"))


def test_the_cost_user_prompt_ends_with_the_rab_allocation_and_only_the_cost_section_gets_it():
    # Tim A melatih model dengan alokasi dana RAB sebagai "Total Biaya RAB", bukan jumlah total tabel.
    rab = parse_rab({"parser_version": "1.19", "metadata": {}, "struktur": [],
                     "total": {"alokasi_dana": 58000000, "jumlah_total_tercantum": 587384000}})

    assert tim_a.rab_total(rab) == "Rp58.000.000" and tim_a.rab_total(None) == "tidak tersedia (RAB tidak dilampirkan)"
    assert tim_a.user_prompt("I.Q", "K", "R", "1 layanan", "Biaya Rp587.384.000.", tim_a.rab_total(rab)).endswith(
        "Bagian: Biaya yang Diperlukan\nBiaya Rp587.384.000.\n\n"
        "Data Pembanding RAB (hasil ekstraksi RAB, bukan isi TOR):\nTotal Biaya RAB: Rp58.000.000")
    assert "Data Pembanding RAB" not in tim_a.user_prompt("I.P", "K", "R", "1", "x", "Rp1")


def test_each_call_of_the_cost_section_sends_the_rab_allocation_and_records_it():
    llm = FakeLLM({"I.Q": verdict(True, "Menyebut 'sebesar Rp. 437.750.000,- bersumber dari PNBP'.")})
    rab = parse_rab({"parser_version": "1.19", "metadata": {}, "struktur": [], "total": {"alokasi_dana": 437750000}})
    trace: dict = {}

    tim_a.review_tim_a([item("I.Q.1")], tor(), SNAPSHOT, rab, llm, trace)

    assert llm.calls[0][1].endswith("Total Biaya RAB: Rp437.750.000")
    assert trace["Tim A I.Q"][0]["total_biaya_rab"] == "Rp437.750.000" and trace["Tim A I.Q"][0]["sumber"] == "alokasi_dana"


@pytest.mark.parametrize("total", [{"jumlah_total_tercantum": 587384000},
                                   {"alokasi_dana": None, "jumlah_total_tercantum": 587384000},
                                   {"alokasi_dana": 0}])
def test_a_rab_without_an_allocation_is_not_available_even_with_a_table_total(total):
    rab = parse_rab({"parser_version": "1.19", "metadata": {}, "struktur": [], "total": total})

    assert tim_a.rab_total(rab) == "tidak tersedia (RAB tidak dilampirkan)"  # teks rab_block Tim A (data latih)


def test_an_older_parser_keeps_the_allocation_in_the_metadata():
    rab = parse_rab({"parser_version": "1.10", "metadata": {"alokasi_dana": 58000000}, "struktur": []})

    assert tim_a.rab_total(rab) == "Rp58.000.000"


def test_a_missing_section_is_written_as_a_dash_and_a_table_loses_its_markers():
    assert tim_a.content_for("I.P", tor()) == ("-", False)
    content, _ = tim_a.content_for("I.R", tor())
    assert content.startswith("| No | Nama Risiko |") and "[table]" not in content


def test_the_parent_section_is_sent_once_for_latar_belakang():
    content, _ = tim_a.content_for("I.M", tor())

    assert content.count("Permen Nomor 1") == 1 and "## b. Gambaran Umum" in content


# --- jawaban -----------------------------------------------------------------------------

def test_the_answer_may_be_wrapped_in_a_code_fence_or_follow_some_text():
    assert tim_a.parse_answer('```json\n{"I.Q": {"logis": true}}\n```') == {"I.Q": {"logis": True}}
    assert tim_a.parse_answer('Berikut: {"I.Q": {"logis": false}} selesai') == {"I.Q": {"logis": False}}


@pytest.mark.parametrize("raw", ["tidak ada json", "[1, 2]", '{"I.Q": '])
def test_an_answer_without_a_json_object_is_rejected(raw):
    with pytest.raises(ValueError):
        tim_a.parse_answer(raw)


def test_quotes_are_checked_against_the_section_ignoring_spacing_dashes_and_case():
    content = "Januari\u2013Oktober 2026 (10 bulan)  sesuai batas waktu"

    assert tim_a.verified_quotes("Menyebut 'januari-oktober 2026 (10 bulan) sesuai' dan 'karangan sendiri tentang waktu'.", content) == [
        "januari-oktober 2026 (10 bulan) sesuai"]
    assert tim_a.verified_quotes("Hanya 'pendek'.", "pendek sekali") == []


# --- satu bagian ----------------------------------------------------------------------

def test_a_single_item_bagian_maps_the_model_code_back_to_the_checklist_item():
    llm = FakeLLM({"I.Q": verdict(True, "Menyebut 'sebesar Rp. 437.750.000,- bersumber dari PNBP' sebagai biaya.")})

    [result] = tim_a.review_tim_a([item("I.Q.1")], tor(), SNAPSHOT, None, llm)

    assert (result["item_id"], result["status"], result["recommendation"], result["error_reason"]) == ("id-I.Q.1", SESUAI, "", None)
    assert result["evidence"] == [{"source": "tor", "quote": "sebesar Rp. 437.750.000,- bersumber dari PNBP"}]
    system, user = llm.calls[0]
    assert "Nilai bagian Biaya yang Diperlukan" in system and "Bagian: Biaya yang Diperlukan\nJumlah biaya" in user


def test_a_failing_item_keeps_the_models_reason_and_suggestion():
    llm = FakeLLM({"I.Q": verdict(False, "Tidak ada nilai rupiah.", "Cantumkan nilai biaya dalam rupiah.")})

    [result] = tim_a.review_tim_a([item("I.Q.1")], tor(), SNAPSHOT, None, llm)

    assert (result["status"], result["explanation"], result["recommendation"], result["evidence"]) == (
        TIDAK, "Tidak ada nilai rupiah.", "Cantumkan nilai biaya dalam rupiah.", [])


def test_a_pass_without_evidence_in_the_tor_is_kept_but_marked_for_a_manual_check():
    # Jawaban asli model Tim A untuk paragraf risiko: penilaiannya benar, tetapi alasannya ringkasan, bukan kutipan.
    risiko = ("Risiko yang mungkin timbul adalah perubahan kebijakan anggaran di tengah tahun yang menyebabkan kegiatan "
              "tertunda. Untuk itu dilakukan koordinasi intensif dengan biro perencanaan.")
    document = parse_tor([{"section_title": "Manajemen Risiko", "context": risiko}])
    llm = FakeLLM({"I.R": verdict(True, "Bagian ini mengidentifikasi risiko tertunda kegiatan beserta mitigasinya.")})

    [result] = tim_a.review_tim_a([item("I.R.1")], document, SNAPSHOT, None, llm)

    assert (result["status"], result["evidence"], result["error_reason"]) == (SESUAI, [], None)
    assert result["needs_check"] == "Bukti kutipan tidak ditemukan di TOR"
    assert result["explanation"].startswith("Bagian ini mengidentifikasi risiko")


def test_a_pass_with_evidence_or_a_fail_needs_no_manual_check():
    passed = FakeLLM({"I.Q": verdict(True, "Menyebut 'sebesar Rp. 437.750.000,- bersumber dari PNBP'.")})
    failed = FakeLLM({"I.Q": verdict(False, "Tidak menyebut biaya.", "Cantumkan biaya.")})

    for llm in (passed, failed):
        [result] = tim_a.review_tim_a([item("I.Q.1")], tor(), SNAPSHOT, None, llm)
        assert "needs_check" not in result


def test_quotes_in_double_or_curly_quotes_are_evidence_too():
    content = "Jumlah biaya yang dibutuhkan sebesar Rp. 437.750.000,- bersumber dari PNBP."

    assert tim_a.verified_quotes('Menyebut "sebesar Rp. 437.750.000,- bersumber".', content) == ["sebesar Rp. 437.750.000,- bersumber"]
    assert tim_a.verified_quotes("Menyebut \u201cbiaya yang dibutuhkan sebesar\u201d.", content) == ["biaya yang dibutuhkan sebesar"]
    assert tim_a.verified_quotes("Menyebut \u2018bersumber dari PNBP.\u2019", content) == ["bersumber dari PNBP"]


def test_an_unquoted_passage_of_six_words_or_more_from_the_tor_is_evidence():
    # Jawaban asli model Tim A untuk I.O.2: kalimat TOR disalin tanpa petik.
    content = "Kegiatan dilaksanakan secara swakelola oleh Tim Pengawasan Direktorat.\n\nMetode pelaksanaan: swakelola."
    reason = ("Bagian ini menyatakan bahwa kegiatan dilaksanakan secara swakelola oleh Tim Pengawasan Direktorat. "
              "Metode pelaksanaan: swakelola.")

    assert tim_a.verified_quotes(reason, content) == [
        "kegiatan dilaksanakan secara swakelola oleh Tim Pengawasan Direktorat. Metode pelaksanaan: swakelola"]


def test_an_unquoted_passage_counts_from_exactly_six_words():
    content = "Bagian ini memuat jadwal kegiatan lengkap."

    assert tim_a.verified_quotes("Bagian ini memuat jadwal kegiatan, sehingga logis.", content) == []  # 5 kata
    assert tim_a.verified_quotes("Bagian ini memuat jadwal kegiatan lengkap, sehingga logis.", content) == [
        "Bagian ini memuat jadwal kegiatan lengkap"]


def test_the_parent_cannot_pass_when_a_child_fails():
    llm = FakeLLM({
        "I.M.2": verdict(True, "Memuat 'Permen Nomor 1 Tahun 2022 tentang Organisasi' sebagai dasar."),
        "I.M.3": verdict(False, "Tidak menyebut volume.", "Tambahkan volume."),
        "I.M.1": verdict(True, "Memuat 'Permen Nomor 1 Tahun 2022 tentang Organisasi'."),
    })

    results = {r["item_id"]: r for r in tim_a.review_tim_a([item("I.M.1"), item("I.M.2"), item("I.M.3")], tor(), SNAPSHOT, None, llm)}

    assert [results[f"id-I.M.{n}"]["status"] for n in (1, 2, 3)] == [TIDAK, SESUAI, TIDAK]
    assert "I.M.3" in results["id-I.M.1"]["explanation"]
    assert len(llm.calls) == 1  # satu panggilan untuk seluruh bagian


def test_a_parent_needs_no_quote_of_its_own_and_takes_the_evidence_of_its_children():
    # Jawaban asli model Tim A untuk I.M: induk menilai anak-anaknya tanpa mengutip TOR.
    llm = FakeLLM({
        "I.M.2": verdict(True, "Bagian ini menyebut 'Permen Nomor 1 Tahun 2022' yang relevan."),
        "I.M.3": verdict(True, "Bagian ini menjelaskan bahwa kegiatan menghasilkan '24 laporan evaluasi kinerja.'"),
        "I.M.1": verdict(True, "Bagian ini memuat sub-bagian Dasar Hukum dan Gambaran Umum yang keduanya memenuhi kriteria."),
    })

    results = {r["item_id"]: r for r in tim_a.review_tim_a([item("I.M.1"), item("I.M.2"), item("I.M.3")], tor(), SNAPSHOT, None, llm)}

    parent = results["id-I.M.1"]
    assert (parent["status"], "needs_check" in parent) == (SESUAI, False)
    assert [e["quote"] for e in parent["evidence"]] == ["Permen Nomor 1 Tahun 2022", "24 laporan evaluasi kinerja"]


def test_a_parent_needs_a_manual_check_when_a_child_does():
    llm = FakeLLM({
        "I.M.2": verdict(True, "Bagian ini menyebut 'Permen Nomor 1 Tahun 2022' yang relevan."),
        "I.M.3": verdict(True, "Bagian ini menyebut keluaran dan volumenya."),
        "I.M.1": verdict(True, "Keduanya memenuhi kriteria."),
    })

    results = {r["item_id"]: r for r in tim_a.review_tim_a([item("I.M.1"), item("I.M.2"), item("I.M.3")], tor(), SNAPSHOT, None, llm)}

    assert results["id-I.M.3"]["needs_check"] and results["id-I.M.1"]["needs_check"]
    assert results["id-I.M.1"]["status"] == SESUAI and "needs_check" not in results["id-I.M.2"]


def test_a_parent_that_fails_because_of_a_child_needs_no_manual_check():
    llm = FakeLLM({
        "I.M.2": verdict(False, "Tidak ada peraturan.", "Tambahkan."),
        "I.M.3": verdict(True, "Menyebut '24 laporan evaluasi kinerja'."),
        "I.M.1": verdict(True, "Keduanya memenuhi kriteria."),
    })

    results = {r["item_id"]: r for r in tim_a.review_tim_a([item("I.M.1"), item("I.M.2"), item("I.M.3")], tor(), SNAPSHOT, None, llm)}

    assert results["id-I.M.1"]["status"] == TIDAK and "needs_check" not in results["id-I.M.1"]


def test_the_answer_schema_lists_exactly_the_model_codes_of_the_bagian():
    m, r = tim_a.answer_schema("I.M"), tim_a.answer_schema("I.R")

    assert m["required"] == ["I.M.2", "I.M.3", "I.M.1"] and list(m["properties"]) == m["required"]
    assert r["required"] == ["I.R"] and r["additionalProperties"] is False
    assert r["properties"]["I.R"]["required"] == ["logis", "alasan", "saran"]
    assert r["properties"]["I.R"]["properties"]["logis"] == {"type": "boolean"}
    assert r["properties"]["I.R"]["properties"]["alasan"]["maxLength"] == tim_a.MAX_ALASAN_CHARS
    assert r["properties"]["I.R"]["properties"]["saran"]["maxLength"] == tim_a.MAX_SARAN_CHARS


def test_each_bagian_call_sends_its_answer_schema():
    llm = FakeLLM({"I.Q": verdict(False, "Tidak ada.", "Tambah.")})

    tim_a.review_tim_a([item("I.Q.1")], tor(), SNAPSHOT, None, llm)

    assert llm.schemas == [tim_a.answer_schema("I.Q")]


def test_an_item_the_model_left_out_is_an_error_for_that_item_only():
    llm = FakeLLM({"I.M.2": verdict(False, "Tidak ada.", "Tambahkan."), "I.M.1": verdict(False, "Belum.", "Lengkapi.")})

    results = {r["item_id"]: r for r in tim_a.review_tim_a([item("I.M.1"), item("I.M.2"), item("I.M.3")], tor(), SNAPSHOT, None, llm)}

    assert results["id-I.M.3"]["status"] == ERROR_STATUS and results["id-I.M.3"]["error_reason"] == "Model tidak menjawab butir ini"
    assert results["id-I.M.2"]["status"] == TIDAK


@pytest.mark.parametrize("answer", ["bukan json", {"I.Q": "ya"}, {"I.Q": {"logis": "true", "alasan": "x"}}])
def test_a_malformed_answer_marks_the_items_as_errors(answer):
    [result] = tim_a.review_tim_a([item("I.Q.1")], tor(), SNAPSHOT, None, FakeLLM(answer))

    assert result["status"] == ERROR_STATUS and result["error_reason"]


def test_a_failed_call_and_a_missing_client_are_reported_per_item():
    [failed] = tim_a.review_tim_a([item("I.Q.1")], tor(), SNAPSHOT, None, FakeLLM(LLMError("Panggilan model gagal: Timeout")))
    [unset] = tim_a.review_tim_a([item("I.Q.1")], tor(), SNAPSHOT, None, None)

    assert failed["error_reason"] == "Panggilan model gagal: Timeout"
    assert unset["error_reason"] == "LLM Tim A belum dikonfigurasi"


def test_disabled_items_and_items_of_other_executors_are_not_judged():
    llm = FakeLLM({})

    assert tim_a.review_tim_a([item("I.Q.1", enabled=False), item("III.A.1"), item("II.A.1")], tor(), SNAPSHOT, None, llm) == []
    assert llm.calls == []


def test_a_bagian_is_called_once_even_when_only_some_of_its_items_are_enabled():
    llm = FakeLLM({"I.M.2": verdict(False, "Tidak ada.", "Tambah.")})

    results = tim_a.review_tim_a([item("I.M.1", enabled=False), item("I.M.2"), item("I.M.3", enabled=False)], tor(), SNAPSHOT, None, llm)

    assert [r["item_id"] for r in results] == ["id-I.M.2"]
    assert "I.M.3 Gambaran Umum" in llm.calls[0][1]  # prompt tetap lengkap seperti data latih


def test_every_checklist_code_of_tim_a_belongs_to_exactly_one_bagian():
    assert sorted(code for codes in tim_a.groups().values() for code in codes) == sorted(TIM_A_CRITERIA)


# --- klien -----------------------------------------------------------------------------

class FakeSDK:
    def __init__(self, content="{}", error=None):
        self.requests, self._content, self._error = [], content, error
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.requests.append(kwargs)
        if self._error:
            raise self._error
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self._content))])


def test_the_client_sends_a_deterministic_chat_request():
    sdk = FakeSDK("jawaban")
    client = OpenAICompatibleClient("http://llm", "k", "tim-a-7b", timeout=5, max_tokens=900, sdk=sdk)

    assert client.complete("sistem", "pengguna") == "jawaban"
    assert sdk.requests == [{"model": "tim-a-7b", "temperature": 0, "max_tokens": 900,
                             "messages": [{"role": "system", "content": "sistem"}, {"role": "user", "content": "pengguna"}]}]


def test_a_schema_is_sent_as_a_json_schema_response_format_unless_switched_off():
    schema = {"type": "object"}
    on, off = FakeSDK("{}"), FakeSDK("{}")

    OpenAICompatibleClient("http://llm", "", "m", timeout=5, max_tokens=10, sdk=on).complete("s", "u", schema=schema)
    OpenAICompatibleClient("http://llm", "", "m", timeout=5, max_tokens=10, sdk=off, json_schema=False).complete("s", "u", schema=schema)

    assert on.requests[0]["response_format"] == {"type": "json_schema", "json_schema": {"name": "jawaban", "schema": schema}}
    assert "response_format" not in off.requests[0]


def test_thinking_can_be_switched_off_for_models_that_support_it():
    sdk = FakeSDK("{}")
    OpenAICompatibleClient("http://llm", "", "qwen3", timeout=5, max_tokens=10, sdk=sdk, disable_thinking=True).complete("s", "u")

    assert sdk.requests[0]["extra_body"] == {"chat_template_kwargs": {"enable_thinking": False}}


@pytest.mark.parametrize("raw, expected", [
    ("<think>\nmikir dulu\n</think>\n\n{\"status\":\"PASS\"}", '{"status":"PASS"}'),
    ("<think>a</think>x<think>b</think>{\"k\":1}", 'x{"k":1}'),
    ('{"status":"PASS"}', '{"status":"PASS"}'),
])
def test_a_thinking_block_is_dropped_from_the_answer(raw, expected):
    assert OpenAICompatibleClient("http://llm", "", "m", timeout=5, max_tokens=10, sdk=FakeSDK(raw)).complete("s", "u") == expected


@pytest.mark.parametrize("sdk", [FakeSDK("  "), FakeSDK("<think>terpotong sebelum selesai"), FakeSDK("<think>x</think>  "),
                                 FakeSDK(error=TimeoutError("lambat"))])
def test_an_empty_answer_or_a_failing_call_becomes_an_llm_error(sdk):
    with pytest.raises(LLMError):
        OpenAICompatibleClient("http://llm", "", "m", timeout=5, max_tokens=10, sdk=sdk).complete("s", "u")


def test_a_client_exists_only_when_url_and_model_are_set(monkeypatch):
    def settings(**values):
        base = {"LLM_TEAM_A_BASE_URL": "", "LLM_TEAM_A_API_KEY": "", "LLM_TEAM_A_MODEL": "", "LLM_TIMEOUT_SECONDS": 5, "LLM_MAX_TOKENS": 10,
                "LLM_DISABLE_THINKING": False, "LLM_JSON_SCHEMA": True}
        monkeypatch.setattr(llm_client, "get_settings", lambda: SimpleNamespace(**{**base, **values}))

    settings()
    assert llm_client.get_llm_client("a") is None
    settings(LLM_TEAM_A_BASE_URL="http://llm", LLM_TEAM_A_MODEL="tim-a")
    assert llm_client.get_llm_client("a").model == "tim-a"


# --- jawaban tidak diulang; tercatat di provenance --------------------------------------------------------

def test_items_left_out_are_errors_once_and_the_answer_is_traced():
    llm, trace = FakeLLM({"I.M.2": verdict(False, "Tidak ada.", "Tambahkan.")}), {}

    results = {r["item_id"]: r for r in tim_a.review_tim_a([item("I.M.2"), item("I.M.3")], tor(), SNAPSHOT, None, llm, trace)}

    assert len(llm.calls) == 1
    assert results["id-I.M.2"]["status"] == TIDAK
    assert results["id-I.M.3"]["error_reason"] == "Model tidak menjawab butir ini"
    [attempt] = trace["Tim A I.M"]
    assert attempt["masalah"] == "Butir I.M.3 belum terjawab dengan sah" and '"I.M.2"' in attempt["jawaban"]
