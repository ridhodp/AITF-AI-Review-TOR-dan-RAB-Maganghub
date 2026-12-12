"""Halaman bukti TOR: teks per halaman dari ekstraksi (``tor_halaman``) dan pencarian halaman sebuah kutipan."""
import pytest

from app.services.review.documents import ExtractionFormatError, TorPage, parse_extraction, parse_pages, parse_tor, searchable

PAGES = [
    {"halaman": 2, "teks": "B. Dasar Hukum\n1. Peraturan Menteri  Keuangan Nomor 174/PMK.06/2021"},
    {"halaman": 1, "teks": "KERANGKA ACUAN KERJA\nProgram : Program Dukungan Manajemen"},
    {"halaman": 3, "teks": "   "},
    {"halaman": 4, "teks": "Manajemen Risiko | Kurangnya kemampuan SDM | Pelatihan kehumasan"},
]


def document():
    tor = parse_tor([
        {"section_title": "Identitas", "context": "Program : Program Dukungan Manajemen"},
        {"section_title": "Dasar Hukum", "context": "## b. Dasar Hukum\n\n\n1. **Peraturan Menteri Keuangan Nomor 174/PMK.06/2021** tentang BMN"},
        {"section_title": "Manajemen Risiko", "context": "[table]\n| No | Risiko |\n| --- | --- |\n| 1 | Kurangnya kemampuan SDM |\n[/table]"},
        {"section_title": "Lampiran", "context": "Tidak ada di PDF ini sama sekali"},
    ])
    return parse_extraction({"schema_version": "2.0", "tor": [{"section_title": s.title, "context": s.text} for s in tor.sections],
                             "rab": None, "format_check": None, "extraction_path": "team1", "warnings": [], "tor_halaman": PAGES}).tor


def test_pages_are_read_in_page_order_and_empty_pages_are_left_out():
    assert parse_pages(PAGES) == (
        TorPage(1, "kerangka acuan kerja program : program dukungan manajemen"),
        TorPage(2, "b. dasar hukum 1. peraturan menteri keuangan nomor 174/pmk.06/2021"),
        TorPage(4, "manajemen risiko kurangnya kemampuan sdm pelatihan kehumasan"),
    )
    assert parse_pages(None) == ()


@pytest.mark.parametrize("value", ["teks", [{"halaman": 0, "teks": "x"}], [{"halaman": True, "teks": "x"}],
                                   [{"halaman": "1", "teks": "x"}], [{"halaman": 1}], ["x"]])
def test_malformed_pages_are_refused(value):
    with pytest.raises(ExtractionFormatError, match="tor_halaman"):
        parse_pages(value)


def test_a_quote_is_found_on_its_page_ignoring_spacing_case_and_markdown():
    tor = document()

    assert tor.page_of("peraturan menteri KEUANGAN nomor 174/PMK.06/2021") == 2
    assert tor.page_of("**Program Dukungan** Manajemen") == 1
    assert tor.page_of("| Kurangnya kemampuan SDM |") == 4
    assert tor.page_of("tidak ada di halaman mana pun") is None
    assert tor.page_of("SDM") == 4  # pendek, tetapi muncul tepat sekali di dokumen sebagai kata utuh
    assert tor.page_of(None) is None and tor.page_of("") is None


def pages(*texts):
    return parse_extraction({"schema_version": "2.0", "tor": [{"section_title": "A", "context": "isi"}], "rab": None, "format_check": None,
                             "extraction_path": "team1", "warnings": [],
                             "tor_halaman": [{"halaman": n, "teks": t} for n, t in enumerate(texts, start=1)]}).tor


def test_a_short_value_is_found_right_after_its_label():
    tor = pages("Daftar isi\nVolume ...... 3", "Rincian Output : Layanan\nVolume : 1\nSatuan : Layanan", "Halaman 1 dari 9")

    assert tor.page_of("1", "Volume") == 2  # daftar isi menyebut Volume, tetapi tidak ada "1" di sampingnya
    assert tor.page_of("1") is None  # tanpa label nilai sependek ini tidak ditunjuk
    assert tor.page_of("12", "Volume") is None and tor.page_of("1", "Vol") is None


def test_a_checklist_field_name_finds_the_shorter_label_written_in_the_document():
    tor = pages("Daftar isi\nVolume ...... 3", "Rincian Output (RO) : Kerjasama\nVolume/Target : 50\nSatuan : Dokumen")

    assert tor.page_of("50", "Volume Rincian Output") == 2  # "Volume" di daftar isi tanpa 50 di sampingnya dilewati
    assert tor.page_of("Dokumen", "Satuan Rincian Output") == 2


def test_a_value_without_its_label_is_placed_only_when_it_appears_once_as_a_whole_word():
    tor = pages("Kode RO 059.WA.4491 dan anggaran Rp 500.000", "Target 50 orang", "Tahun 2050")

    assert tor.page_of("059.WA.4491", "Kode Rincian Output") == 1  # label tidak tertulis, nilai khas muncul sekali
    assert tor.page_of("50", "Jumlah Peserta") == 2  # bukan "500.000" atau "2050"
    assert tor.page_of("50") == 2
    assert pages("Target 50 orang", "Volume 50 paket").page_of("50", "Jumlah") is None  # muncul dua kali: tidak ditunjuk


def test_a_quote_with_split_words_hyphenation_or_other_punctuation_is_found():
    tor = pages("Pengantar", "Kementerian Komuni kasi dan Digital melaksanakan pelak-\nsanaan kegiatan secara “swakelola”.")

    assert tor.page_of("Kementerian Komunikasi dan Digital") == 2
    assert tor.page_of('pelaksanaan kegiatan secara "swakelola"') == 2


def test_an_exact_match_wins_and_a_changed_quote_gets_the_page_with_its_longest_part():
    tor = pages("Daftar isi: Metode Pelaksanaan", "Metode pelaksanaan dari kegiatan ini adalah swakelola.", "Metode pelaksanaan")

    assert tor.page_of("Metode Pelaksanaan") == 1  # persis: halaman pertama yang memuatnya
    assert tor.page_of("Metode pelaksanaan dari kegiatan ini adalah swakelola oleh tim internal") == 2
    assert tor.page_of("kegiatan ini dilakukan oleh pihak ketiga") is None  # potongan yang sama terlalu pendek


def test_a_section_starts_on_the_page_of_its_first_line_with_text():
    tor = document()
    by_title = {section.title: section for section in tor.sections}

    assert tor.page_of_section(by_title["Identitas"]) == 1
    assert tor.page_of_section(by_title["Dasar Hukum"]) == 2  # judul "## b. Dasar Hukum" juga ada di halaman 2
    assert tor.page_of_section(by_title["Manajemen Risiko"]) is None  # baris tabel tidak sama dengan teks halaman
    assert tor.page_of_section(by_title["Lampiran"]) is None


def test_without_pages_nothing_is_found():
    tor = parse_tor([{"section_title": "Latar Belakang", "context": "Program Dukungan Manajemen"}])

    assert tor.pages == () and tor.page_of("Program Dukungan Manajemen") is None


def test_searchable_text_drops_markdown_and_table_markers():
    assert searchable("[table]\n| **A**  | ## B |\n[/table]") == "a b"


# --- halaman di setiap pemeriksa -------------------------------------------------------------------

def with_pages(*records):
    return parse_extraction({"schema_version": "2.0", "tor": [{"section_title": t, "context": c} for t, c in records], "rab": None,
                             "format_check": None, "extraction_path": "team1", "warnings": [], "tor_halaman": PAGES}).tor


def test_a_rule_check_gets_the_page_of_its_tor_quote_or_the_page_tim_a_gave():
    from app.services.review.documents import FormatCheck, FormatCheckItem
    from app.services.review.format import run_format_check

    check = FormatCheck("v", (
        FormatCheckItem("I.C.1", "Sesuai", "Ada.", ({"dokumen": "TOR", "bagian": "Program", "kutipan": "Program Dukungan Manajemen"},), ""),
        FormatCheckItem("IV.B.1", "Sesuai", "Ada.", ({"dokumen": "RAB", "bagian": "Akun 524111", "kutipan": "Belanja", "halaman": 7},), ""),
        FormatCheckItem("I.D.1", "Sesuai", "Ada.", ({"dokumen": "TOR", "kutipan": "tidak ada di PDF ini"},), ""),
        FormatCheckItem("III.A.1", "Sesuai", "Ada.", ({"dokumen": "RAB", "kutipan": "Program Dukungan Manajemen", "halaman": True},), ""),
    ), ())
    items = [{"item_id": code, "display_code": code} for code in ("I.C.1", "IV.B.1", "I.D.1", "III.A.1")]

    pages = [[entry.get("page") for entry in result["evidence"]] for result in run_format_check(check, items, document())]

    assert pages == [[1], [7], [None], [None]]  # halaman RAB hanya dari Tim A; kutipan RAB tidak dicari di TOR
    assert [r["evidence"][0].get("page") for r in run_format_check(check, items)] == [None, 7, None, None]  # tanpa TOR


# --- halaman bukti RAB ----------------------------------------------------------------------------

RAB_PAGES = [
    {"halaman": 1, "teks": "RINCIAN ANGGARAN BELANJA\nKementerian/Lembaga : Kementerian Komunikasi dan Digital\n"
                           "Unit Eselon II/Satker : [MASKED DATA]"},
    {"halaman": 2, "teks": "RINCIAN ANGGARAN BELANJA\nKementerian/Lembaga : Kementerian Komunikasi dan Digital\n"
                           "524111 Belanja Perjalanan Dinas Biasa"},
    {"halaman": 3, "teks": "Jakarta, [MASKED DATA]\nKepala Biro Umum"},
]


def rab_document(rab_pages=RAB_PAGES):
    return parse_extraction({"schema_version": "2.0", "tor": None, "format_check": None, "extraction_path": "team1", "warnings": [],
                             "rab": {"parser_version": "1.19", "metadata": {}, "struktur": []}, "rab_halaman": rab_pages}).rab


def test_rab_pages_are_read_like_the_tor_pages():
    rab = rab_document()

    assert [page.number for page in rab.pages] == [1, 2, 3]
    assert rab.pages[0] == parse_pages(RAB_PAGES)[0]
    assert rab_document(None).pages == ()
    with pytest.raises(ExtractionFormatError, match="rab_halaman"):
        rab_document("teks")


def test_a_rab_quote_is_found_like_a_tor_quote():
    rab = rab_document()

    assert rab.page_of("Kepala Biro Umum") == 3
    assert rab.page_of("Belanja perjalanan dinas BIASA") == 2
    assert rab.page_of("Kementerian Komunikasi dan Digital") == 1  # kepala diulang di hal. 2: halaman pertama
    assert rab.page_of("[MASKED DATA]", "Unit Eselon II/Satker") == 1  # nilai tepat sesudah labelnya
    assert rab.page_of("tidak ada di RAB") is None


def test_a_rule_check_gets_the_page_of_its_rab_quote_when_tim_a_gave_none():
    from app.services.review.documents import FormatCheck, FormatCheckItem
    from app.services.review.format import run_format_check

    check = FormatCheck("v", (
        FormatCheckItem("III.A.1", "Sesuai", "Ada.", ({"dokumen": "RAB", "bagian": "Kementerian/Lembaga",
                                                      "kutipan": "Kementerian Komunikasi dan Digital"},), ""),
        FormatCheckItem("IV.B.1", "Sesuai", "Ada.", ({"dokumen": "RAB", "kutipan": "Kepala Biro Umum", "halaman": 2},), ""),
        FormatCheckItem("I.A.1", "Sesuai", "Ada.", ({"dokumen": "TOR", "kutipan": "Kepala Biro Umum"},), ""),
    ), ())
    items = [{"item_id": code, "display_code": code} for code in ("III.A.1", "IV.B.1", "I.A.1")]

    pages = [result["evidence"][0].get("page") for result in run_format_check(check, items, document(), rab_document())]

    assert pages == [1, 2, None]  # halaman dari Tim A didahulukan; kutipan TOR tidak dicari di RAB
    assert [r["evidence"][0].get("page") for r in run_format_check(check, items, document())] == [None, 2, None]  # tanpa RAB


def test_tim_a_quotes_get_their_page():
    from app.services.review import tim_a

    class LLM:
        model = "uji"

        def complete(self, system, user, schema=None):
            return '{"I.Q": {"logis": true, "alasan": "Menyebut \'Peraturan Menteri Keuangan Nomor 174/PMK.06/2021\' dan \'tentang BMN di sini\'.", "saran": ""}}'

    tor = with_pages(("Biaya yang Diperlukan", "Peraturan Menteri Keuangan Nomor 174/PMK.06/2021 tentang BMN di sini"))
    [result] = tim_a.review_tim_a([{"item_id": "q", "display_code": "I.Q.1"}], tor, {}, None, LLM())

    assert result["evidence"] == [{"source": "tor", "quote": "Peraturan Menteri Keuangan Nomor 174/PMK.06/2021", "page": 2},
                                  {"source": "tor", "quote": "tentang BMN di sini"}]  # tidak ada di halaman mana pun


def test_tim_a_quotes_get_the_letters_of_the_tor_and_a_picture_quote_shows_only_the_picture():
    from app.services.review import tim_a

    class LLM:
        model = "uji"

        def complete(self, system, user, schema=None):
            return ('{"I.Q": {"logis": true, "alasan": "Menyebut \'peraturan menteri keuangan nomor 174/pmk.06/2021\' dan '
                    '\'Kepala Biro membawahi tiga tim kerja\'.", "saran": ""}}')

    tor = with_pages(("Biaya yang Diperlukan", "Peraturan Menteri Keuangan Nomor 174/PMK.06/2021 tentang BMN di sini\n"
                      "[Deskripsi otomatis, perlu verifikasi] Kepala Biro membawahi tiga tim kerja."))
    [result] = tim_a.review_tim_a([{"item_id": "q", "display_code": "I.Q.1"}], tor, {}, None, LLM())

    assert result["evidence"] == [{"source": "tor", "quote": "Peraturan Menteri Keuangan Nomor 174/PMK.06/2021", "page": 2},
                                  {"source": "tor", "figure": True}]


def test_category_evidence_gets_its_page(monkeypatch):
    from app.services.review import kategorisasi

    class LLM:
        model = "uji"

        def complete(self, system, user, schema=None):
            return ('{"ciri": {"K1": {"ada": true, "bukti": [{"id": "T1", "bagian": "Identitas", "isi": "Program Dukungan Manajemen"}]}},'
                    ' "alasan": "Ciri K1 ada.", "kategori": "K1"}')

    monkeypatch.setattr(kategorisasi, "category_client", lambda: LLM())
    categories = [{"code": "K1", "name": "Wajib", "traits": ["operasional dasar"]},
                  {"code": "K4", "name": "Sisa", "is_fallback": True, "traits": []}]

    result = kategorisasi.run_categorization("K1", categories, with_pages(("Identitas", "Program : Program Dukungan Manajemen")))

    assert result["evidence"] == [{"source": "tor", "section": "Identitas", "quote": "Program Dukungan Manajemen", "page": 1}]


# --- LLM Tim B: kutipan persis ---------------------------------------------------------------------

def tim_b_read(findings):
    import json

    from app.services.review import tim_b
    from app.services.review.tim_b_aspects import aspects_for
    item = {"item_id": "i", "display_code": "II.C.1", "criterion": "k", "applies_to": "tor", "method": "llm",
            "evidence_requirements": {"tor_sections": ["dasar_hukum", "manajemen_risiko"]}}
    tor = with_pages(("Dasar Hukum", "B. Dasar Hukum\n1. Peraturan Menteri Keuangan Nomor 174/PMK.06/2021"),
                     ("Manajemen Risiko", "[table]\n| No | Risiko |\n| --- | --- |\n| 1 | Kurangnya kemampuan SDM |\n[/table]"))
    [aspect] = aspects_for(item)
    blocks = tim_b.build_evidence(item, aspect, tor, None)
    raw = json.dumps({"bukti": findings, "alasan": "r", "lolos": False, "saran": ""})
    return blocks, tim_b.read_answer(item, aspect, raw, blocks, tor)


def test_a_verified_quote_is_kept_and_gives_the_page():
    blocks, result = tim_b_read([{"id": "T1", "bagian": "Dasar Hukum", "isi": "peraturan menteri keuangan nomor 174/PMK.06/2021"}])

    assert blocks[0].page == 2
    assert result.evidence == [{"source": "tor", "section": "Dasar Hukum", "quote": "peraturan menteri keuangan nomor 174/PMK.06/2021", "page": 2}]


def test_without_a_verified_quote_the_page_where_the_section_starts_is_used():
    _, result = tim_b_read([
        {"id": "T1", "bagian": "Dasar Hukum", "isi": "Ada PMK."},
        {"id": "T1", "bagian": "Dasar Hukum", "isi": "PMK"},
        {"id": "T2", "bagian": "Manajemen Risiko", "isi": "Kurangnya kemampuan SDM"},
    ])

    assert [(e.get("quote"), e.get("summary"), e.get("page")) for e in result.evidence] == [
        (None, "Ada PMK.", 2), (None, "PMK", 2),
        ("Kurangnya kemampuan SDM", None, 4),  # kutipan dari tabel tetap ditemukan di halamannya
    ]


def test_the_prompt_is_the_tim_b_exp05_format():
    from app.services.review import llm_config

    from app.services.review.prompt_profiles import PROFILES

    assert PROFILES["exp05"].system == llm_config.SYSTEM_S1 and "id dan bagian disalin dari evidence" in llm_config.SYSTEM_S1
    assert PROFILES["exp05"].version == "tim-b-exp05"


def test_a_section_start_uses_the_first_words_and_skips_lines_too_short_to_place():
    tor = parse_extraction({"schema_version": "2.0", "tor": [
        {"section_title": "Gambaran Umum", "context": "A.\nLayanan BMN di Badan Pengembangan SDM melayani seluruh unit kerja dan satuan organisasi"},
    ], "rab": None, "format_check": None, "extraction_path": "team1", "warnings": [],
        "tor_halaman": [{"halaman": 5, "teks": "A. Layanan BMN di Badan Pengembangan SDM melayani seluruh"},
                        {"halaman": 6, "teks": "unit kerja dan satuan organisasi"}]}).tor

    assert tor.page_of_section(tor.sections[0]) == 5  # baris panjang terpotong ke halaman berikutnya; delapan kata pertama cukup


def test_a_section_start_skips_a_line_added_by_the_extractor_that_is_not_in_the_pdf():
    tor = parse_extraction({"schema_version": "2.0", "tor": [
        {"section_title": "Latar Belakang", "context": "Rincian Output: Diseminasi Penyiaran\nLiterasi media merupakan aktivitas edukasi masyarakat"},
    ], "rab": None, "format_check": None, "extraction_path": "team1", "warnings": [],
        "tor_halaman": [{"halaman": 1, "teks": "Rincian Output : Diseminasi"}, {"halaman": 3, "teks": "Literasi media merupakan aktivitas edukasi masyarakat"}]}).tor

    assert tor.page_of_section(tor.sections[0]) == 3
