"""Teks hasil IV.C (harga satuan terhadap SBM) Tim A: kode teknis, rantai judul, dan catatan pencocokan dirapikan."""
import pytest

from app.services.ingestion_tor_rab import sbm_text

HEADERS = ["No", "Kode akun", "Uraian item", "Harga satuan RAB", "Kode alasan", "Wilayah (uraian)", "Jabatan (uraian)",
           "Padanan SBM", "No SBM", "Hasil", "Keterangan (reasoning)", "Besaran SBM (dibandingkan)"]
CHAIN = ("SATUAN BIAYA PERJALANAN DINAS > SATUAN BIAYA UANG HARIAN DAN UANG REPRESENTASI PERJALANAN DINAS DALAM NEGERI > "
         "Uang Harian Perjalanan Dinas Dalam Negeri > LUAR KOTA")
SHORT = "Uang Harian Perjalanan Dinas Dalam Negeri > Luar Kota"
CATATAN = " Pengecekan dilakukan terhadap SBM Lampiran I sebagai batas tertinggi."


def rab_row(no, code, result, padanan="-"):
    return [str(no), "524111", "Uang Harian", "430,000", code, "-", "-", padanan, "-", result, "ket", "-"]


ROWS = [rab_row(1, "HARGA_SESUAI", "LOLOS"), rab_row(64, "HARGA_MELEBIHI_BATAS", "TIDAK", CHAIN),
        rab_row(65, "HARGA_MELEBIHI_BATAS", "TIDAK"), rab_row(70, "PADANAN_TIDAK_ADA", "MANUAL"),
        rab_row(71, "PADANAN_TIDAK_ADA", "MANUAL"), rab_row(72, "PROVINSI_TIDAK_DISEBUT", "MANUAL"),
        rab_row(73, "KURS_BELUM_ADA", "DILEWATI")]
EXCEEDED = ("2 item melebihi batas tertinggi KMK 296/2026. Contoh baris 64: Harga Rp430,000 melebihi batas tertinggi "
            f"Rp350,000 untuk {CHAIN} (wilayah kalimantan barat). Wilayah dibaca dari uraian induk: Kalimantan Barat. "
            "Rute: asal JAKARTA, tujuan PONTIANAK, KALIMANTAN BARAT (tarif mengikuti provinsi tujuan). Rincian kode: "
            "PADANAN_TIDAK_ADA 2, HARGA_MELEBIHI_BATAS 2, PROVINSI_TIDAK_DISEBUT 1, KURS_BELUM_ADA 1." + CATATAN)


def test_an_exceeded_check_names_the_detail_row_and_lists_the_items_to_check_by_hand():
    assert sbm_text.reason(EXCEEDED, HEADERS, ROWS) == (
        "2 item melebihi batas tertinggi KMK 296/2026. Contoh (baris 64 di Rincian): Harga Rp430,000 melebihi batas "
        f"tertinggi Rp350,000 untuk {SHORT} (wilayah Kalimantan Barat). Wilayah dibaca dari uraian induk: Kalimantan Barat. "
        "Rute: asal Jakarta, tujuan Pontianak, Kalimantan Barat (tarif mengikuti provinsi tujuan). Selain itu, 4 item perlu "
        "diperiksa manual: 2 tidak memiliki padanan SBM, 1 tidak menyebut nama provinsi, dan 1 belum dapat dikonversi ke "
        "USD karena kurs belum tersedia." + CATATAN)


def test_an_exceeded_check_without_items_to_check_by_hand_has_no_extra_sentence():
    rows = [rab_row(64, "HARGA_MELEBIHI_BATAS", "TIDAK", CHAIN)]
    text = sbm_text.reason(EXCEEDED, HEADERS, rows)
    assert "Selain itu" not in text and "Rincian kode" not in text and text.endswith(CATATAN)


def test_an_undecided_check_uses_plain_words_and_the_detail_rows():
    alasan = ("2 dari 6 item yang diperiksa LOLOS; 4 item MANUAL. Rincian kode: PADANAN_TIDAK_ADA 2, "
              "PROVINSI_TIDAK_DISEBUT 1, KURS_BELUM_ADA 1." + CATATAN + " (TA 2026 diperiksa dengan SBM TA 2027)")
    assert sbm_text.reason(alasan, HEADERS, ROWS) == (
        "2 dari 6 item tidak melebihi batas tertinggi; 4 item perlu diperiksa manual: 2 tidak memiliki padanan SBM, 1 tidak "
        "menyebut nama provinsi, dan 1 belum dapat dikonversi ke USD karena kurs belum tersedia." + CATATAN
        + " (TA 2026 diperiksa dengan SBM TA 2027)")


def test_without_detail_rows_the_codes_of_the_sentence_are_used():
    alasan = "1 dari 3 item yang diperiksa LOLOS; 2 item MANUAL. Rincian kode: KODE_BARU_TIM_A 1, PADANAN_TIDAK_ADA 1." + CATATAN
    assert sbm_text.reason(alasan) == ("1 dari 3 item tidak melebihi batas tertinggi; 2 item perlu diperiksa manual: "
                                       "1 kode baru tim a dan 1 tidak memiliki padanan SBM." + CATATAN)
    assert sbm_text.reason("0 dari 1 item yang diperiksa LOLOS; 1 item MANUAL. Rincian kode: -." + CATATAN) == (
        "0 dari 1 item tidak melebihi batas tertinggi; 1 item perlu diperiksa manual." + CATATAN)


@pytest.mark.parametrize("alasan", ["Seluruh 5 item yang diperiksa tidak melebihi batas KMK 296/2026." + CATATAN,
                                    "File SBM untuk TA 2030 belum tersedia atau tidak terbaca (tersedia untuk TA: 2026, 2027).",
                                    "Tidak ada item RAB.", ""])
def test_other_sentences_are_left_as_they_are(alasan):
    assert sbm_text.reason(alasan, HEADERS, ROWS) == alasan


def test_same_phrases_are_counted_together_and_most_frequent_first():
    assert sbm_text.counted([("MATA_UANG_ASING", 1), ("LUAR_NEGERI_KONVERSI", 2), ("PADANAN_TIDAK_ADA", 2)]) == (
        "3 perjalanan luar negeri yang perlu konversi kurs dan 2 tidak memiliki padanan SBM")


def test_every_reason_code_has_a_phrase_and_tim_a_codes_are_all_known():
    from app.services.ingestion_tor_rab import tima
    import re
    source = (tima.THIRD_PARTY / "checklist" / "checklist_rab.py").read_text(encoding="utf-8")
    codes = set(re.findall(r'"([A-Z][A-Z_]{5,})":\s*"', source[source.index("_TEMPLATE = {"):].split("\n}\n")[0]))
    codes |= set(re.findall(r'kode\s*=\s*"([A-Z][A-Z_]{4,})"', source))
    passing = {"HARGA_SESUAI", "HARGA_SESUAI_RENTANG", "HARGA_DI_BAWAH_SEMUA_TARIF"}  # item yang lolos tidak didaftar
    assert codes - passing - set(sbm_text.REASONS) == set()


@pytest.mark.parametrize(("text", "expected"), [
    ("29.1.1.1, 29.1.1.10, 29.1.1.2, 29.1.1.2", "29.1.1.1, 29.1.1.2, 29.1.1.10"),
    (", ".join(f"9.{n}" for n in range(12, 0, -1)), "9.1, 9.2, 9.3, 9.4, 9.5, dan 7 lainnya"),
    ("25.1.a, 25.1.2", "25.1.2, 25.1.a"),
    ("9.1", "9.1"), ("-", "-"), ("", ""),
])
def test_sbm_numbers_are_unique_sorted_and_shortened(text, expected):
    assert sbm_text.sbm_numbers(text) == expected


@pytest.mark.parametrize(("text", "expected"), [
    (CHAIN, SHORT),
    (f"{CHAIN} / {CHAIN}", SHORT),
    ("Keputusan Menteri > Pengarah / Keputusan Eselon I > Pengarah", "Keputusan Menteri > Pengarah / Keputusan Eselon I > Pengarah"),
    ("tarif USD Swiss (kawasan EROPA BARAT, no 26.4.6)", "tarif USD Swiss (kawasan Eropa Barat, no 26.4.6)"),
    ("-", "-"), ("", ""),
])
def test_a_padanan_keeps_the_last_two_levels_of_each_title(text, expected):
    assert sbm_text.short_padanan(text) == expected


MEETING = "SATUAN BIAYA RAPAT/PERTEMUAN DI LUAR KANTOR > Paket Kegiatan Rapat/Pertemuan di Luar Kantor > "
MINISTER = MEETING + "Menteri, Setingkat Menteri dan Wakil Menteri"
# Padanan Tim A dipotong 200 karakter (``checklist_rab``), lalu kadang disambung kunci tarif semua kandidat.
CUT_LIST = f"{MINISTER} / {MEETING}Pejabat Eselon I dan II"[:sbm_text.PADANAN_LIMIT]
CUT_ONE = ("Standar Biaya Masukan Tahun Anggaran 2026 Yang Bersifat Sebagai Batas Tertinggi > " + MINISTER)[:sbm_text.PADANAN_LIMIT]


@pytest.mark.parametrize(("text", "expected"), [
    (f"{CUT_LIST} > FULLBOARD", "Paket Kegiatan Rapat/Pertemuan di Luar Kantor > Menteri, Setingkat Menteri dan Wakil Menteri / "
                                "dan tarif lain (Fullboard)"),
    (CUT_LIST, "Paket Kegiatan Rapat/Pertemuan di Luar Kantor > Menteri, Setingkat Menteri dan Wakil Menteri / dan tarif lain"),
    (CUT_ONE, "Paket Kegiatan Rapat/Pertemuan di Luar Kantor > Menteri, Setingkat Mente…"),
    (f"{CUT_ONE} > HALFDAY", "Paket Kegiatan Rapat/Pertemuan di Luar Kantor > Menteri, Setingkat Mente… (Halfday)"),
    # tidak terpotong: lebih pendek dari batas, atau sesudah batas bukan kunci tarif tunggal
    (CUT_LIST[:-1], "Paket Kegiatan Rapat/Pertemuan di Luar Kantor > Menteri, Setingkat Menteri dan Wakil Menteri / "
                    "Satuan Biaya Rapat/Pertemuan di Luar Kantor > Paket Kegiat"),
    (f"{CUT_ONE} > A > B", "A > B"),
    (f"{CUT_ONE} > K / Y", "Menteri, Setingkat Mente > K / Y"),
])
def test_a_padanan_cut_by_tim_a_shows_no_half_word(text, expected):
    assert sbm_text.short_padanan(text) == expected


def test_the_note_repeating_a_cut_padanan_is_tidied_too():
    padanan = f"{CUT_LIST} > FULLBOARD"
    note = f"Beberapa tarif SBM cocok dengan besaran berbeda ({padanan}); uraian belum cukup spesifik."
    assert sbm_text.clean_note(note, padanan) == (
        "Beberapa tarif SBM cocok dengan besaran berbeda (Paket Kegiatan Rapat/Pertemuan di Luar Kantor > Menteri, Setingkat "
        "Menteri dan Wakil Menteri / dan tarif lain (Fullboard)); uraian belum cukup spesifik.")


def test_a_note_loses_the_matching_details_and_the_unfiltered_candidates():
    # Kandidat Tim A belum disaring wilayah: untuk RAB Jawa Barat yang tercantum tarif Aceh. Besarannya ada di kolom Besaran SBM.
    note = (f"Tarif {CHAIN} dihitung per provinsi, tetapi uraian tidak menyebut nama provinsi. Cara pencocokan: konteks. "
            "Wilayah uraian: aceh. Kata tidak dikenali: bogor, pos. Kandidat SBM: 25.1.1 (SATUAN BIAYA > Uang Harian; nilai "
            "370,000); 25.1.2 (SATUAN > RAPAT BIASA > kudapan(snack); nilai 360,000); 25.1.3 (X; nilai 370,000).")
    assert sbm_text.clean_note(note, CHAIN) == (
        f"Tarif {SHORT} dihitung per provinsi, tetapi uraian tidak menyebut nama provinsi.")


def test_a_note_with_other_candidate_forms_keeps_the_rest():
    assert sbm_text.clean_note("Alasan. Kandidat SBM: rusak.") == "Alasan."
    assert sbm_text.clean_note("Alasan. Kandidat SBM: 26.4 (Swiss; nilai USD 636).") == "Alasan."
    assert sbm_text.clean_note("Uraian memuat perjalana dinas luar negeri.") == "Uraian memuat perjalanan dinas luar negeri."
    assert sbm_text.clean_note("Harga sesuai.") == "Harga sesuai."


def test_detail_rows_are_cleaned_column_by_column_and_odd_rows_are_kept():
    rows = [["1", "524111", "Uang Harian", "430,000", "HARGA_MELEBIHI_BATAS", "-", "-", CHAIN, "25.1.10, 25.1.2", "TIDAK",
             f"Melebihi batas untuk {CHAIN}. Cara pencocokan: konteks.", "350,000"], "rusak", ["2", "x"]]

    assert sbm_text.clean_rows(HEADERS, rows) == [
        ["1", "524111", "Uang Harian", "430,000", "HARGA_MELEBIHI_BATAS", "-", "-", SHORT, "25.1.2, 25.1.10", "TIDAK",
         f"Melebihi batas untuk {SHORT}.", "350,000"], "rusak", ["2", "x"]]
    assert sbm_text.clean_rows(None, rows) is rows and sbm_text.clean_rows(HEADERS, None) is None


def test_items_to_check_by_hand_are_counted_from_the_detail_rows():
    assert sbm_text.manual_counts(HEADERS, ROWS) == [("PADANAN_TIDAK_ADA", 2), ("PROVINSI_TIDAK_DISEBUT", 1), ("KURS_BELUM_ADA", 1)]
    assert sbm_text.manual_counts(HEADERS[:4], ROWS) == [] and sbm_text.manual_counts(None, ROWS) == []
