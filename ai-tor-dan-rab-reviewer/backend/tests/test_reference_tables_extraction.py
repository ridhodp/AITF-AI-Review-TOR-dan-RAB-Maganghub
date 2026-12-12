"""Ekstraksi tabel SBM/BAS: koreksi OCR BAS, peringatan untuk ROCAN, dan baris tampilan (data karangan, bukan PDF asli)."""
import pytest

from app.services.reference_tables import extraction
from app.services.reference_tables.bas_ocr import fix_rows, fix_text
from app.services.reference_tables.extraction import ExtractionError, bas_result, format_amount, full_number, sbm_result


# --- koreksi OCR BAS -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("Belania Tunjangan Medis", "Belanja Tunjangan Medis"),
    ("Belsmja Denda", "Belanja Denda"),
    ("Belginja Subsidi", "Belanja Subsidi"),
    ("BELANIA PEGAWAI", "BELANJA PEGAWAI"),
    ("Belanja Pemeliharasin Gedung", "Belanja Pemeliharaan Gedung"),
    ("pembayaran tunjanggin anggota", "pembayaran tunjangan anggota"),
    ("Tunjangan Kineija PPPK", "Tunjangan Kinerja PPPK"),
    ("Kartu Prakeija", "Kartu Prakerja"),
    ("PRAKEIJA", "PRAKERJA"),
    ("Peijanjian yang teijadi", "Perjanjian yang terjadi"),
])
def test_known_ocr_misreadings_are_corrected_with_the_original_case(text, expected):
    assert fix_text(text) == expected


@pytest.mark.parametrize("text", ["Kebijakan", "Elpiji", "Dijual", "Kontijensi", "Perijinan", "Belanja Barang"])
def test_correct_words_that_contain_ij_are_left_alone(text):
    assert fix_text(text) == text


def test_only_corrections_to_the_account_description_are_listed_for_rocan():
    rows = [{"kode_akun": "511241", "uraian_akun": "Belania Tunjangan", "penjelasan": "teijadi", "physical_page": 164},
            {"kode_akun": "511111", "uraian_akun": "Belanja Gaji", "penjelasan": "Peijanjian", "physical_page": 160}]

    fixes = fix_rows(rows)

    assert fixes == [{"kode_akun": "511241", "sebelum": "Belania Tunjangan", "sesudah": "Belanja Tunjangan", "halaman": 164}]
    assert [row["penjelasan"] for row in rows] == ["terjadi", "Perjanjian"]


# --- SBM -----------------------------------------------------------------------------------------------------------

def sbm_json(year=2026, **extra_lampiran):
    """Bentuk keluaran sbm_extractor dengan --meta-halaman: 31.1 a tanpa anak (tabelnya terbaca sebagai daftar sejajar)."""
    return {
        "dokumen": {"tahun_anggaran": year},
        "lampiran": [{"id": "I", "bagian_1": [{"no": None, "judul": "SBM BATAS TERTINGGI", "bagian_2": [
            {"no": "9", "judul": "HONORARIUM NARASUMBER", "_halaman": 6, "sub_bagian": [
                {"no": "9.1", "judul": "Narasumber", "sub_bagian": [
                    {"no": "b", "uraian": "Pejabat Eselon I", "satuan": "OJ", "besaran": 1400000}]}]},
            {"no": "31", "judul": "RAPAT", "_halaman": 20, "sub_bagian": [
                {"no": "31.1", "judul": "Paket Rapat", "sub_bagian": [
                    {"no": "a", "uraian": "Menteri", "_halaman": 20},
                    {"no": "1", "provinsi": "ACEH", "satuan": "OP", "besaran": {"HALFDAY": 485000, "FULLBOARD": 1871000}}]}]},
            {"no": "24", "judul": "TRANSPOR", "_halaman": 13, "sub_bagian": [
                {"no": "24.1", "uraian": "Angkutan", "satuan": "OK", "besaran": "Sesuai tarif berlaku"}]},
        ]}], **extra_lampiran}],
    }


def test_sbm_rows_carry_the_full_number_the_label_path_the_amount_and_the_page():
    result = sbm_result(sbm_json(), 2026)

    assert result.rows[0] == {"values": {"no": "9.1.b", "uraian": "HONORARIUM NARASUMBER › Narasumber › Pejabat Eselon I",
                                         "satuan": "OJ", "besaran": "1.400.000"}, "source_page": 6}
    assert result.rows[1]["values"]["besaran"] == "HALFDAY: 485.000 · FULLBOARD: 1.871.000"
    assert result.rows[1]["values"]["no"] == "31.1.1" and result.rows[1]["source_page"] == 20


def test_page_numbers_are_removed_from_the_json_checklist_rab_reads():
    data = sbm_result(sbm_json(), 2026).data

    assert "_halaman" not in str(data)
    assert data["lampiran"][0]["bagian_1"][0]["bagian_2"][0]["sub_bagian"][0]["sub_bagian"][0]["besaran"] == 1400000


def test_a_heading_without_tariffs_is_reported_in_plain_words_with_its_number_and_page():
    warnings = {warning["kode"]: warning for warning in sbm_result(sbm_json(), 2026).warnings}

    heading = warnings["judul_tanpa_tarif"]
    assert heading["judul"] == "Judul tanpa tarif" and heading["jumlah"] == 1
    assert heading["lokasi"] == ["31.1.a Menteri"] and heading["halaman"] == [20]
    assert "IV.C" in heading["penjelasan"] and "node" not in heading["penjelasan"]


def test_a_tariff_written_as_text_is_explained_as_such():
    warning = next(w for w in sbm_result(sbm_json(), 2026).warnings if w["kode"] == "tarif_keterangan")

    assert warning["lokasi"] == ["24.1 Angkutan → Sesuai tarif berlaku"] and warning["halaman"] == [13]


def test_unusual_numbering_names_the_number_and_page():
    data = sbm_json(_peringatan=[{"halaman": 31, "pesan": "nomor ganda '35.2.2.35'"}])

    warning = next(w for w in sbm_result(data, 2026).warnings if w["kode"] == "penomoran")

    assert warning["lokasi"] == ["35.2.2.35"] and warning["halaman"] == [31]


def test_a_year_different_from_the_pdf_comes_first():
    warnings = sbm_result(sbm_json(year=2027), 2026).warnings

    assert warnings[0]["kode"] == "tahun_berbeda"
    assert "TA 2027" in warnings[0]["penjelasan"] and "TA 2026" in warnings[0]["penjelasan"]
    assert all(w["kode"] != "tahun_berbeda" for w in sbm_result(sbm_json(year=2026), 2026).warnings)


def test_a_pdf_without_any_tariff_fails_with_a_message_for_rocan():
    data = {"dokumen": {}, "lampiran": [{"bagian_1": [{"no": "1", "judul": "PENDAHULUAN"}]}]}

    with pytest.raises(ExtractionError, match="Tidak ada tarif"):
        sbm_result(data, 2026)


@pytest.mark.parametrize("path, expected", [
    (("9", "9.1", "b"), "9.1.b"), (("30", "1"), "30.1"), (("25", "25.1", "25.1.12"), "25.1.12"), (("9",), "9"), ((), "")])
def test_full_number_joins_a_local_number_to_its_parent(path, expected):
    assert full_number(path) == expected


def test_amounts_use_indonesian_separators_and_nested_columns():
    assert format_amount(1400000) == "1.400.000"
    assert format_amount(12.5) == "12,5"
    assert format_amount({"A": {"X": 1000}, "B": None}, "USD ") == "USD A › X: 1.000 · USD B: -"


# --- BAS -----------------------------------------------------------------------------------------------------------

def bas_doc(rows):
    return {"segments": [{"title": "BELANJA", "rows": rows}]}


REPORT = {"empty_uraian": [], "duplicates": [], "orphans": [], "possible_missing_code": [], "footer_mismatch": [{"x": 1}]}


def test_bas_ocr_corrections_become_one_warning_and_the_rows_show_the_corrected_text():
    rows = [{"kode_akun": "51", "uraian_akun": "BELANJA PEGAWAI", "physical_page": 159},
            {"kode_akun": "511241", "uraian_akun": "Belania Tunjangan Medis", "physical_page": 164}]

    result = bas_result(bas_doc(rows), REPORT, "")

    assert [w["kode"] for w in result.warnings] == ["koreksi_ocr"]  # catatan teknis (footer_mismatch) tidak ditampilkan
    assert result.warnings[0]["lokasi"] == ["511241: Belania Tunjangan Medis → Belanja Tunjangan Medis"]
    assert result.warnings[0]["halaman"] == [164]
    assert result.rows[1] == {"values": {"kode_akun": "511241", "uraian": "Belanja Tunjangan Medis"}, "source_page": 164}
    assert result.data["segments"][0]["rows"][1]["uraian_akun"] == "Belanja Tunjangan Medis"


def test_bas_report_lines_are_turned_into_pdf_pages():
    text = "hal 1\n\fhal 2 baris 2\nbaris 3\n\fhal 3"
    report = {**REPORT, "empty_uraian": [{"kode_akun": "521111", "source_line": 3}],
              "duplicates": [{"kode_akun": "521112", "source_line": 4}],
              "possible_missing_code": [{"source_line": 1, "text": " 5211l3 Belanja "}]}
    rows = [{"kode_akun": "521111", "uraian_akun": "", "physical_page": 2}]

    warnings = {w["kode"]: w for w in bas_result(bas_doc(rows), report, text).warnings}

    assert warnings["uraian_kosong"]["lokasi"] == ["521111"] and warnings["uraian_kosong"]["halaman"] == [2]
    assert warnings["kode_ganda"]["halaman"] == [3]
    assert warnings["kode_terlewat"]["lokasi"] == ["5211l3 Belanja"] and warnings["kode_terlewat"]["halaman"] == [1]


def test_a_bas_pdf_without_six_digit_codes_fails():
    with pytest.raises(ExtractionError, match="kode akun 6 digit"):
        bas_result(bas_doc([{"kode_akun": "5", "uraian_akun": "BELANJA NEGARA"}]), REPORT, "")


def test_the_bas_extractor_reads_the_belanja_segment_with_its_ocr_fixes(monkeypatch):
    module, calls = extraction._module("ekstrak_segmen_beban"), []
    monkeypatch.setattr(module, "pdf_to_text", lambda pdf: "teks")
    monkeypatch.setattr(module, "extract", lambda text, key, fix: calls.append((text, key, fix)) or (
        bas_doc([{"kode_akun": "521211", "uraian_akun": "Belanja Bahan"}]), REPORT))

    result = extraction.extract_bas("bas.pdf")

    assert calls == [("teks", "BELANJA", True)] and result.rows[0]["values"]["uraian"] == "Belanja Bahan"


def exit_like_the_extractor(*_args):
    raise SystemExit("pdftotext tidak ditemukan")


@pytest.mark.parametrize("name, call", [
    ("ekstrak_segmen_beban", lambda: extraction.extract_bas("bas.pdf")),
    ("sbm_extractor", lambda: extraction.extract_sbm("sbm.pdf", 2026)),
])
def test_an_extractor_that_exits_becomes_an_extraction_error_instead_of_stopping_the_worker(monkeypatch, name, call):
    module = extraction._module(name)
    target = "pdf_to_text" if name == "ekstrak_segmen_beban" else "extract"
    monkeypatch.setattr(module, target, exit_like_the_extractor)

    with pytest.raises(ExtractionError, match="tidak dapat dibaca: pdftotext tidak ditemukan"):
        call()
