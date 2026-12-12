"""Pengecekan kategori (Screening 2) dengan format S2 adapter Tim B: semua kategori dalam satu inference per jendela."""
import json

import pytest

from app.schemas.result import ERROR_STATUS
from app.services.llm import LLMError
from app.services.review import kategorisasi, llm_config, prompt_v84
from app.services.review.documents import parse_tor

SESUAI, TIDAK = "Sesuai", "Tidak Sesuai atau perlu revisi"
SNAPSHOT = {"program_code": "059.WA", "activity_code": "4492", "kro_code": "EBD", "ro_code": "001"}

CATEGORIES = [
    {"code": "K1", "display_code": "K1", "name": "RO Wajib", "is_active": True, "is_fallback": False, "reference_types": ["pkpn"],
     "traits": ["pemeliharaan rutin", "layanan publik esensial"], "example": "operasional perkantoran"},
    {"code": "K2", "display_code": "K2", "name": "RO Prioritas Strategis", "is_active": True, "is_fallback": False,
     "traits": ["prioritas Menteri"], "example": ""},
    {"code": "K3", "display_code": "K3", "name": "RO Strategis/Diskresioner", "is_active": True, "is_fallback": False,
     "traits": ["dukungan manajemen internal"], "example": ""},
    {"code": "K4", "display_code": "K4", "name": "RO Non-Strategis", "is_active": True, "is_fallback": True, "traits": [], "example": ""},
]
TOR = parse_tor([
    {"section_title": "Kerangka Acuan Kerja", "context": "Kegiatan : Layanan BMN"},
    {"section_title": "Latar Belakang", "context": "Layanan BMN merupakan dukungan manajemen internal bagi seluruh unit kerja."},
    {"section_title": "Dasar Hukum", "context": "1. Undang-Undang Nomor 17 Tahun 2003 tentang Keuangan Negara."},
])
K3_FOUND = [{"id": "T2", "bagian": "Latar Belakang", "isi": "dukungan manajemen internal bagi seluruh unit kerja"}]


def answer(found=None, alasan="K3 ada: dukungan manajemen internal.", codes=("K1", "K2", "K3")):
    """Jawaban S2: ``found`` = kode -> bukti untuk ciri yang ada."""
    found = {"K3": K3_FOUND} if found is None else found
    return {"ciri": {code: {"ada": code in found, "bukti": found.get(code, [])} for code in codes}, "alasan": alasan,
            "kategori": next(iter(found), "K4")}


class FakeLLM:
    """Jawaban dari ``reply(user)`` atau satu jawaban tetap; setiap prompt dicatat."""
    model = "tor-screen2"

    def __init__(self, reply):
        self.reply, self.calls, self.schemas = reply, [], []

    def complete(self, system, user, schema=None):
        self.calls.append((system, user))
        self.schemas.append(schema)
        result = self.reply(user) if callable(self.reply) else self.reply
        if isinstance(result, Exception):
            raise result
        return result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)


def use(monkeypatch, reply):
    client = FakeLLM(reply)
    monkeypatch.setattr(kategorisasi, "category_client", lambda: client)
    return client


def categorize(claimed="K3", categories=CATEGORIES, tor=TOR, trace=None, references=None):
    return kategorisasi.run_categorization(claimed, categories, tor, SNAPSHOT, trace, references)


# --- prompt ---------------------------------------------------------------------------------------

def training_categories():
    """Kategori dengan isi dari llm_config.json, seperti tabel kategori sesudah migrasi 0021."""
    return [{"code": code, "display_code": code, "name": row["name"], "is_active": True, "is_fallback": row["fallback"],
             "traits": [row["trait"]], "example": row["example"]} for code, row in llm_config.S2_CATEGORIES.items()]


def test_the_category_lines_built_from_the_table_are_the_training_lines_of_llm_config(monkeypatch):
    llm = use(monkeypatch, answer())

    categorize(categories=training_categories())

    [(_, user)] = llm.calls
    lines = user.splitlines()
    assert lines[1:1 + len(llm_config.CONFIG["s2_kategori"])] == llm_config.CONFIG["s2_kategori"]  # sama persis


def test_the_rest_line_has_only_the_name_while_the_fallback_has_no_traits(monkeypatch):
    llm = use(monkeypatch, answer())

    categorize()

    assert "\nSISA: K4 RO Non-Strategis\n" in llm.calls[0][1]


def test_one_call_lists_every_category_with_its_traits_example_rest_and_non_traits(monkeypatch):
    llm = use(monkeypatch, answer())
    references = {"K1": [{"id": "a", "title": "PKPN 2027", "section": "BAB I PENDAHULUAN > Bab I", "pages": [7], "score": 0.5,
                          "text": "Prioritas nasional."}]}

    categorize(references=references)

    [(system, user)] = llm.calls
    assert system == kategorisasi.SYSTEM_PROMPT and system.startswith("Anda reviewer kategori Rincian Output (RO).")
    assert system == llm_config.SYSTEM_S2 and "Evidence R* adalah dokumen acuan" in system  # EXP05, dengan aturan acuan
    assert user.startswith(
        "TOR 059.WA.4492.EBD.001\nKATEGORI (urut):\n"
        "K1 RO Wajib: pemeliharaan rutin; layanan publik esensial. Contoh: operasional perkantoran\n"
        "K2 RO Prioritas Strategis: prioritas Menteri.\n"
        "K3 RO Strategis/Diskresioner: dukungan manajemen internal.\n"
        "SISA: K4 RO Non-Strategis\n"
        f"BUKAN CIRI: {kategorisasi.NOT_A_TRAIT}\n"
        '<e id="T1" s="Sampul">')  # sampul TOR ditulis "Sampul" seperti data latih
    assert 's="Latar Belakang"' in user and 's="Dasar Hukum"' in user  # seluruh TOR
    assert user.endswith('<e id="R1" s="PKPN 2027">Bab I: Prioritas nasional.</e>')  # tingkat judul terakhir saja, tanpa halaman
    assert kategorisasi.PROMPT_VERSION == "kategori-s2-exp05"


def test_the_references_sent_to_the_model_are_kept_for_rocan_in_prompt_order_with_their_category(monkeypatch):
    use(monkeypatch, answer())
    references = {"K3": [{"id": "c", "title": "Renstra", "section": "Bab 3", "text": "Sasaran 3."}],
                  "K1": [{"id": "a", "title": "PKPN 2027", "section": "Bab I", "pages": [7, 8], "score": 0.71234, "text": "Prioritas.",
                          "document_id": "doc-pkpn"},
                         {"id": "b", "title": "Perpres 12", "section": "", "pages": [2], "score": 0.4, "text": "Pasal 1."}]}

    result = categorize(references=references)
    plain = categorize()

    assert result["references"] == [
        {"code": "R1", "category": "K1", "title": "PKPN 2027", "section": "Bab I", "pages": [7, 8], "score": 0.712,
         "text": "Prioritas.", "document_id": "doc-pkpn", "cited": False},
        {"code": "R2", "category": "K1", "title": "Perpres 12", "section": "", "pages": [2], "score": 0.4, "text": "Pasal 1.",
         "document_id": None, "cited": False},
        {"code": "R3", "category": "K3", "title": "Renstra", "section": "Bab 3", "pages": [], "score": None, "text": "Sasaran 3.",
         "document_id": None, "cited": False},
    ]
    assert "references" not in plain


def test_the_schema_asks_every_category_and_allows_only_tor_evidence(monkeypatch):
    llm = use(monkeypatch, answer())

    categorize(references={"K1": [{"id": "a", "title": "PKPN", "section": "", "text": "x"}]})

    [schema] = llm.schemas
    assert list(schema["properties"]) == schema["required"] == ["ciri", "alasan", "kategori"]
    assert schema["properties"]["ciri"]["required"] == ["K1", "K2", "K3"]
    finding = schema["properties"]["ciri"]["properties"]["K1"]["properties"]["bukti"]["items"]
    assert finding["properties"]["id"] == {"enum": ["T1", "T2", "T3"]}  # dokumen acuan bukan bukti
    assert schema["properties"]["kategori"] == {"enum": ["K1", "K2", "K3", "K4"]}


def test_the_prompt_uses_the_number_rocan_sees_not_the_stored_code(monkeypatch):
    added = {**CATEGORIES[2], "code": "K5", "display_code": "K4", "name": "Kategori Baru"}
    fallback = {**CATEGORIES[3], "display_code": "K5"}
    llm = use(monkeypatch, answer({"K4": K3_FOUND}, codes=("K4",)))

    result = categorize(categories=[added, fallback])

    assert "\nK4 Kategori Baru: " in llm.calls[0][1] and "\nSISA: K5 RO Non-Strategis\n" in llm.calls[0][1]
    assert result["recommended_category"] == "K5"  # kode tersimpan kategori baru
    assert [(e["code"], e["display_code"], e["lolos"]) for e in result["checked"]] == [("K5", "K4", True)]


# --- hasil ------------------------------------------------------------------------------------------

def test_the_first_category_in_order_whose_trait_is_proven_is_recommended_whatever_the_model_picks(monkeypatch):
    found = {"K3": K3_FOUND, "K2": [{"id": "T3", "bagian": "Dasar Hukum", "isi": "Undang-Undang Nomor 17 Tahun 2003"}]}
    use(monkeypatch, {**answer(found), "kategori": "K3"})

    result = categorize(claimed="K2")

    assert (result["recommended_category"], result["status"]) == ("K2", SESUAI)
    assert result["evidence"] == [{"source": "tor", "section": "Dasar Hukum", "quote": "Undang-Undang Nomor 17 Tahun 2003"}]
    assert [(e["display_code"], e["lolos"]) for e in result["checked"]] == [("K1", False), ("K2", True), ("K3", True)]
    assert result["checked"][1]["alasan"] == "Ciri terbukti: 'Undang-Undang Nomor 17 Tahun 2003'."


def test_the_recommendation_carries_the_model_reason_and_tor_evidence(monkeypatch):
    use(monkeypatch, answer())

    result = categorize()

    assert (result["recommended_category"], result["status"], result["explanation"]) == ("K3", SESUAI, "K3 ada: dukungan manajemen internal.")
    assert result["evidence"] == [{"source": "tor", "section": "Latar Belakang", "quote": "dukungan manajemen internal bagi seluruh unit kerja"}]


def test_the_evidence_codes_in_the_category_reason_become_names(monkeypatch):
    use(monkeypatch, answer(alasan="K3 ada di T2; acuan R1–R2 tidak menyebut prioritas Menteri. T9 tetap."))

    result = categorize(references={"K2": [{"id": "a", "title": "Direktif Menteri", "section": "", "text": "x"},
                                           {"id": "b", "title": "Direktif Menteri", "section": "", "text": "y"}]})

    assert result["explanation"] == ("K3 ada di bagian TOR 'Latar Belakang'; dokumen acuan 'Direktif Menteri' tidak menyebut "
                                     "prioritas Menteri. T9 tetap.")


def test_without_any_proven_trait_the_fallback_is_recommended(monkeypatch):
    use(monkeypatch, answer({}, alasan="Tidak ada ciri yang terbukti."))

    result = categorize()

    assert (result["recommended_category"], result["status"]) == ("K4", TIDAK)
    assert result["explanation"] == ("Ciri kategori K1, K2, K3 tidak terbukti di TOR, jadi kategorinya K4 RO Non-Strategis. "
                                     "Tidak ada ciri yang terbukti.")
    assert result["evidence"] == [] and not any(entry["lolos"] for entry in result["checked"])


@pytest.mark.parametrize("reply, reason", [
    ("bukan json", "Jawaban model bukan JSON yang valid"),
    ({"ciri": {"K1": {"ada": False, "bukti": []}}, "alasan": "x", "kategori": "K4"}, "Jawaban model tidak menilai ciri K2"),
    (answer({"K2": []}), "Jawaban model menyatakan ciri K2 ada tanpa bukti TOR yang dapat diperiksa"),
    (answer({"K2": [{"id": "T9", "bagian": "x", "isi": "y"}]}), "Jawaban model menyatakan ciri K2 ada tanpa bukti TOR yang dapat diperiksa"),
    (LLMError("Panggilan model gagal: BadRequestError (400): terlalu panjang", retryable=False), "Panggilan model gagal: BadRequestError (400): terlalu panjang"),
])
def test_an_answer_that_cannot_be_used_makes_the_whole_check_an_error(monkeypatch, reply, reason):
    use(monkeypatch, reply)

    result = categorize()

    assert (result["status"], result["recommended_category"], result["error_reason"]) == (ERROR_STATUS, None, reason)


def test_every_call_is_traced_with_its_raw_answer_and_dropped_evidence(monkeypatch):
    use(monkeypatch, answer({"K3": [*K3_FOUND, {"id": "T9", "bagian": "x", "isi": "y"}]}))
    trace = {}

    categorize(trace=trace)

    [attempt] = trace["percobaan"]["S2"]
    assert attempt["masalah"] is None and json.loads(attempt["jawaban"])["kategori"] == "K3"
    assert attempt["bukti_dibuang"] == ["K3 T9: id T9 tidak dikenal"]
    assert [entry["lolos"] for entry in trace["dinilai"]] == [False, False, True]


# --- jendela ------------------------------------------------------------------------------------------

LONG = parse_tor([{"section_title": f"{n}. Bagian {n}", "context": f"Bagian {n}: " + "x" * 5000} for n in range(1, 4)]
                 + [{"section_title": "Latar Belakang", "context": "Layanan BMN merupakan dukungan manajemen internal bagi seluruh unit kerja."}])


def _found_in_latar(user, code):
    if "dukungan manajemen internal bagi" not in user:
        return answer({})
    evidence_id = next(part.split('"')[1] for part in user.split("<e ")[1:] if 's="Latar Belakang"' in part)
    return answer({code: [{"id": evidence_id, "bagian": "Latar Belakang", "isi": "dukungan manajemen internal bagi seluruh unit kerja"}]})


def test_a_long_tor_is_checked_per_window_and_a_trait_found_in_any_window_counts(monkeypatch):
    llm = use(monkeypatch, lambda user: _found_in_latar(user, "K3"))
    trace = {}

    result = categorize(tor=LONG, trace=trace)

    windows = len(llm.calls)
    assert windows >= 2
    assert [next(line for line in user.splitlines() if line.startswith("JENDELA")) for _, user in llm.calls] == [
        prompt_v84.JENDELA_S2.format(i=i, k=windows) for i in range(1, windows + 1)]
    assert sorted(trace["percobaan"]) == [f"jendela {i}/{windows}" for i in range(1, windows + 1)]
    assert result["recommended_category"] == "K3" and result["evidence"][0]["section"] == "Latar Belakang"


def test_windows_stop_once_the_first_category_is_proven(monkeypatch):
    llm = use(monkeypatch, answer({"K1": [{"id": "T1", "bagian": "1. Bagian 1", "isi": "Bagian 1: " + "x" * 20}]}))

    result = categorize(tor=LONG)

    assert len(llm.calls) == 1 and result["recommended_category"] == "K1"


# --- sebelum memanggil model ----------------------------------------------------------------------

def test_no_model_call_without_a_configured_client_a_tor_or_complete_traits(monkeypatch):
    monkeypatch.setattr(kategorisasi, "category_client", lambda: None)
    assert categorize()["error_reason"] == "LLM Tim B belum dikonfigurasi"

    monkeypatch.setattr(kategorisasi, "category_client", lambda: pytest.fail("tidak perlu model"))
    assert categorize(tor=None)["error_reason"] == "Teks TOR tidak tersedia untuk kategorisasi"
    incomplete = [{**CATEGORIES[0], "traits": []}, *CATEGORIES[1:]]
    assert categorize(categories=incomplete)["error_reason"] == "Kriteria kategori belum lengkap"
    assert categorize(categories=CATEGORIES[:3])["error_reason"] == "Kategori cadangan belum tersedia"
    only_fallback = [{**row, "is_active": row["is_fallback"]} for row in CATEGORIES]
    assert categorize(categories=only_fallback)["recommended_category"] == "K4"


def test_the_category_model_is_the_category_adapter_or_the_tim_b_model(monkeypatch):
    calls = []
    monkeypatch.setattr(kategorisasi, "get_llm_client", lambda team, model=None: calls.append((team, model)))
    monkeypatch.setattr(kategorisasi.get_settings(), "LLM_TEAM_B_CATEGORY_MODEL", "tor-screen2")
    kategorisasi.category_client()
    monkeypatch.setattr(kategorisasi.get_settings(), "LLM_TEAM_B_CATEGORY_MODEL", "")
    kategorisasi.category_client()

    assert calls == [("b", "tor-screen2"), ("b", None)]


def test_an_old_snapshot_without_the_fallback_flag_still_treats_k4_as_the_fallback(monkeypatch):
    use(monkeypatch, answer({}))
    old = [{key: value for key, value in row.items() if key != "is_fallback"} for row in CATEGORIES]

    assert categorize(categories=old)["recommended_category"] == "K4"


def test_a_category_copied_before_migration_0019_still_reads_its_criteria():
    old = {"criteria": [{"question": "a / b", "detail": "contoh lama"}, {"question": "c", "detail": " "}]}

    assert kategorisasi.trait_lines(old) == ["a", "b", "c"] and kategorisasi.example(old) == "contoh lama"


def test_trait_lines_are_the_traits_without_blanks():
    assert kategorisasi.trait_lines({"traits": ["a", " ", "b "]}) == ["a", "b"]


def _rules(categories):
    """Baris aturan kategori di system prompt S2 (yang menyebut kode K)."""
    return [line for line in kategorisasi.system_prompt(categories).split("\n") if kategorisasi._CATEGORY_CODE.search(line)]


def _with(**changes):
    """CATEGORIES dengan perubahan per kode tersimpan, mis. ``K1={"is_active": False}``."""
    return [{**row, **changes.get(row["code"], {})} for row in CATEGORIES]


def test_the_system_prompt_is_the_training_text_for_the_default_categories(monkeypatch):
    llm = use(monkeypatch, answer())

    categorize()

    assert kategorisasi.system_prompt(CATEGORIES) == llm_config.SYSTEM_S2 == llm.calls[0][0]


def test_the_rules_follow_their_category_when_rocan_changes_the_order():
    rules = _rules(_with(K1={"display_code": "K2"}, K2={"display_code": "K1"}))

    assert rules[0].startswith("- K1 ada bila RO itu sendiri ditetapkan sebagai Prioritas Menteri")
    assert rules[1].startswith("- K2 ada bila RO itu sendiri wajib dan mengikat") and "Bukan K2: pemeliharaan aplikasi" in rules[1]
    assert rules[2].startswith("- K3 ada bila RO mendukung Prioritas Presiden")
    assert rules[3].startswith("- Program Dukungan Manajemen: K3 ada. K2 hanya ada bila RO itu sendiri gaji dan tunjangan")
    assert "; K1 hanya ada bila RO itu sendiri ditetapkan sebagai Prioritas Menteri" in rules[3]


def test_the_rules_of_an_inactive_or_renamed_category_are_left_out():
    for categories in (_with(K2={"is_active": False}), _with(K2={"name": "RO Unggulan"})):
        rules = _rules(categories)

        assert [line[:5] for line in rules] == ["- K1 ", "- K3 ", "- Pro"]
        assert rules[2] == ("- Program Dukungan Manajemen: K3 ada. K1 hanya ada bila RO itu sendiri gaji dan tunjangan atau "
                            "operasional perkantoran. Isi lain di dalam RO tidak mengubah kategori.")


def test_a_new_category_gets_no_rule_of_its_own():
    new = {"code": "K5", "display_code": "K4", "name": "RO Baru", "is_active": True, "is_fallback": False, "traits": ["ciri baru"]}
    rest = {**CATEGORIES[3], "display_code": "K5"}

    rules = _rules([*CATEGORIES[:3], new, rest])

    assert [line[:5] for line in rules] == ["- K1 ", "- K2 ", "- K3 ", "- Pro"]


def test_the_range_in_the_rest_traits_follows_the_number_of_strategic_categories():
    trait = "Tidak terkait Prioritas Nasional; otomatis bila K1-K3 tidak terbukti"
    rest = {**CATEGORIES[3], "traits": [trait]}
    new = {"code": "K5", "display_code": "K4", "name": "RO Baru", "is_active": True, "is_fallback": False, "traits": ["ciri baru"]}

    assert kategorisasi.registry(CATEGORIES[:3], rest)["sisa"]["ciri"] == trait
    assert kategorisasi.registry([*CATEGORIES[:3], new], {**rest, "display_code": "K5"})["sisa"]["ciri"].endswith("bila K1-K4 tidak terbukti")
    assert kategorisasi.registry(CATEGORIES[:1], rest)["sisa"]["ciri"].endswith("bila K1 tidak terbukti")
