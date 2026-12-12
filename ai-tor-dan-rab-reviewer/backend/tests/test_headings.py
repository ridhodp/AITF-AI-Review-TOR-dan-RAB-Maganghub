"""Rantai judul dan teks berhuruf kapital semua untuk tampilan (judul tarif SBM, bagian dokumen acuan)."""
import pytest

from app.services.review.headings import last_level, readable_caps, short_path


@pytest.mark.parametrize(("text", "expected"), [
    ("SATUAN BIAYA UANG HARIAN DAN UANG REPRESENTASI", "Satuan Biaya Uang Harian dan Uang Representasi"),
    ("DAN LAIN-LAIN", "Dan Lain-Lain"),                               # kata sambung di awal tetap berhuruf judul
    ("HONORARIUM PANITIA/TUAN RUMAH (BILATERAL/REGIONAL)", "Honorarium Panitia/Tuan Rumah (Bilateral/Regional)"),
    ("ESELON II DAN IV DI DKI", "Eselon II dan IV di DKI"),           # angka romawi dan singkatan bervokal
    ("SBM PNS BMN RPJMN KPA PPPK", "SBM PNS BMN RPJMN KPA PPPK"),       # singkatan tanpa vokal dan yang terdaftar
    ("Uang Harian LUAR KOTA", "Uang Harian Luar Kota"),               # hanya kata yang kapital semua
    ("Rapat di Kantor", "Rapat di Kantor"),
    ("BAB 3 TAHUN 2026", "Bab 3 Tahun 2026"),
    ("PERJALANAN DINAS DALAM NEGERI", "Perjalanan Dinas Dalam Negeri"),
    ("A", "A"),
    ("", ""),
])
def test_all_capital_words_become_title_case_except_abbreviations(text, expected):
    assert readable_caps(text) == expected


@pytest.mark.parametrize(("path", "expected"), [
    ("SATUAN BIAYA PERJALANAN DINAS > SATUAN BIAYA UANG HARIAN > Uang Harian > LUAR KOTA", "Uang Harian > Luar Kota"),
    ("BAB III ARAH KEBIJAKAN > 3.2 Sasaran Strategis", "Bab III Arah Kebijakan > 3.2 Sasaran Strategis"),
    ("Pengarah > PENGARAH", "Pengarah"),                               # tingkat sama berurutan disatukan
    ("A > B > B > C", "B > C"),
    ("Satu tingkat", "Satu tingkat"),
    ("A >  > B", "A > B"),                                             # tingkat kosong dilewati
    ("", ""),
])
def test_a_heading_path_keeps_its_last_two_levels(path, expected):
    assert short_path(path) == expected


def test_the_number_of_levels_can_be_chosen():
    assert short_path("A > B > C", keep=1) == "C" and short_path("A > B > C", keep=3) == "A > B > C"


@pytest.mark.parametrize(("path", "expected"), [
    ("BAB II PERENCANAAN > Bagian Kedua > Pasal 5", "Pasal 5"),
    ("Matriks Kinerja", "Matriks Kinerja"),
    ("Bab I >  > ", "Bab I"),
    ("", ""),
])
def test_the_last_level_of_a_heading_path_is_its_last_non_empty_heading(path, expected):
    assert last_level(path) == expected


def test_a_heading_path_can_keep_every_level():
    assert short_path("BAB II PERENCANAAN > Bab II Perencanaan >  > PASAL 5", keep=None) == "Bab II Perencanaan > Pasal 5"
