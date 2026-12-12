"""Adapter hasil ekstraksi Tim A: pemilihan bagian TOR, tabel untuk prompt, dan pohon RAB."""
import json
from pathlib import Path

import pytest

from app.services.review.documents import (
    NOT_FOUND, ExtractionFormatError, parse_extraction, parse_format_check, parse_rab, parse_tor, plain_for_tim_a, render_for_tim_b, render_table,
)

DASAR = "1) Permen Nomor 1 Tahun 2022 tentang Organisasi.\n2) UU Nomor 36 Tahun 1999 tentang Telekomunikasi."
GAMBARAN = "Kegiatan ini menghasilkan 24 laporan evaluasi."
JADWAL = (
    "[table]\n| No | Rincian Aktivitas | Bulan ke (2027) |\n| --- | --- | --- |\n"
    "| 1 | Persiapan Awal |  |\n|  | 1. Penyusunan TOR | 1 |\n|  | 2. Penyusunan Jadwal | 1 |\n"
    "| 2 | Pelaksanaan | 3, 4, 5 |\n[/table]"
)


def tor():
    return parse_tor([
        {"section_title": "Latar Belakang", "context": f"## a. Dasar Hukum\n\n{DASAR}\n\n## b. Gambaran Umum\n\n{GAMBARAN}"},
        {"section_title": "Dasar Hukum", "context": DASAR},
        {"section_title": "Gambaran Umum", "context": GAMBARAN},
        {"section_title": "Kurun Waktu Pencapaian Keluaran", "context": JADWAL},
        {"section_title": "Biaya yang Diperlukan", "context": "Rp. 437.750.000,- dari PNBP."},
    ])


def titles(selection):
    return [section.title for section in selection.sections]


# --- memilih bagian --------------------------------------------------------------------

def test_the_parent_section_replaces_the_children_it_already_contains():
    selection = tor().select(["latar_belakang", "dasar_hukum", "gambaran_umum"])

    assert titles(selection) == ["Latar Belakang"] and not selection.fallback


def test_a_child_alone_is_selected_without_its_parent():
    assert titles(tor().select(["dasar_hukum"])) == ["Dasar Hukum"]


def test_sections_come_back_in_document_order():
    assert titles(tor().select(["biaya", "kurun_waktu"])) == ["Kurun Waktu Pencapaian Keluaran", "Biaya yang Diperlukan"]


def test_without_a_matching_title_the_whole_tor_is_sent_and_flagged():
    selection = tor().select(["indikator_kinerja"])

    assert selection.fallback is True
    assert titles(selection) == ["Latar Belakang", "Kurun Waktu Pencapaian Keluaran", "Biaya yang Diperlukan"]


def test_the_whole_tor_choice_is_not_a_fallback():
    selection = tor().select(["seluruh_tor"])

    assert selection.fallback is False and len(selection.sections) == 3


def test_identical_sections_are_kept_once():
    doc = parse_tor([{"section_title": "E. Biaya dan sumber anggaran", "context": "Rp 1"}, {"section_title": "Biaya yang Diperlukan", "context": "Rp 1"}])

    assert titles(doc.select(["biaya"])) == ["E. Biaya dan sumber anggaran"]


def test_a_long_selection_is_cut_and_marked():
    doc = parse_tor([{"section_title": "Latar Belakang", "context": "x" * 3000}, {"section_title": "Biaya yang Diperlukan", "context": "y" * 3000}])

    selection = doc.select(["seluruh_tor"], max_chars=2000)

    assert selection.truncated is True
    assert [len(section.text) for section in selection.sections] == [1000, 1000]


@pytest.mark.parametrize("payload", [None, [], {}, [{"section_title": "A"}], [{"section_title": 1, "context": "x"}], [{"section_title": "A", "context": "  "}]])
def test_an_unexpected_tor_shape_is_reported(payload):
    with pytest.raises(ExtractionFormatError):
        parse_tor(payload)


# --- tabel -------------------------------------------------------------------------------

def test_a_schedule_table_keeps_the_activity_group_on_each_child_row():
    assert render_for_tim_b(JADWAL) == "\n".join([
        "Kolom: No | Rincian Aktivitas | Bulan ke (2027)",
        "No: 1; Rincian Aktivitas: Persiapan Awal",
        "Kelompok: Persiapan Awal; Rincian Aktivitas: 1. Penyusunan TOR; Bulan ke (2027): 1",
        "Kelompok: Persiapan Awal; Rincian Aktivitas: 2. Penyusunan Jadwal; Bulan ke (2027): 1",
        "No: 2; Rincian Aktivitas: Pelaksanaan; Bulan ke (2027): 3, 4, 5",
    ])


def test_empty_cells_are_left_out_and_empty_rows_dropped_and_br_becomes_a_separator():
    table = "| No | Risiko | Mitigasi |\n| --- | --- | --- |\n|  |  |  |\n| 1 | Cuaca | Jadwal fleksibel;<br>tim cadangan |"

    assert render_table(table) == "Kolom: No | Risiko | Mitigasi\nNo: 1; Risiko: Cuaca; Mitigasi: Jadwal fleksibel; tim cadangan"


def test_a_table_with_only_a_header_row_is_just_the_columns():
    assert render_table("| No | Nama Risiko |\n| --- | --- |\n|  |  |") == "Kolom: No | Nama Risiko"


def test_text_around_a_table_is_kept():
    text = "Berikut jadwalnya:\n[table]\n| A | B |\n| --- | --- |\n| 1 | 2 |\n[/table]\nCatatan."

    assert render_for_tim_b(text) == "Berikut jadwalnya:\nKolom: A | B\nA: 1; B: 2\nCatatan."


def test_tim_a_gets_the_markdown_table_without_the_markers():
    assert plain_for_tim_a(JADWAL).startswith("| No | Rincian Aktivitas | Bulan ke (2027) |")
    assert "[table]" not in plain_for_tim_a(JADWAL) and "[/table]" not in plain_for_tim_a(JADWAL)


# --- RAB ---------------------------------------------------------------------------------

def rab(**metadata):
    return {
        "parser_version": "1.19-ekstraksi",
        "metadata": {"tahun_anggaran": 2026, **metadata},
        "struktur": [{
            "tipe": "ro", "kode": "4492.EBD.001", "uraian": "Layanan", "volume_suboutput": 4,
            "children": [{
                "tipe": "komponen", "kode": "051", "uraian": "Pemantauan", "children": [{
                    "tipe": "kelompok", "uraian": "Laporan Tahunan", "children": [{
                        "tipe": "akun", "kode": "521211", "uraian": "Belanja Bahan",
                        "items": [{"uraian": "-Kertas HVS", "rincian_perhitungan": "2 RIM", "volume": 2, "satuan": "RIM",
                                   "harga_satuan": 40000, "jumlah": 80000, "rumus_uraian": "1 Rim x 2 Keg"}],
                    }],
                }],
            }],
        }],
        "peringatan": ["Header 'Volume' tidak ditemukan"],
    }


def test_rab_items_are_flattened_with_their_account_component_and_group():
    doc = parse_rab(rab())

    assert len(doc.items) == 1
    item = doc.items[0]
    assert (item.akun, item.akun_uraian, item.komponen, item.kelompok) == ("521211", "Belanja Bahan", "051 Pemantauan", ("Laporan Tahunan",))
    assert (item.volume, item.harga_satuan, item.jumlah) == (2, 40000, 80000)
    assert doc.warnings == ("Header 'Volume' tidak ditemukan",)


def test_volume_prefers_the_header_then_the_sub_output_then_says_it_was_not_found():
    assert parse_rab(rab(volume=2400, satuan_ukur="ASN")).volume_ro() == ("2.400 ASN", "header")
    assert parse_rab(rab()).volume_ro() == ("4", "suboutput")
    bare = rab()
    bare["struktur"][0].pop("volume_suboutput")
    assert parse_rab(bare).volume_ro() == (NOT_FOUND, "tidak_ada")


@pytest.mark.parametrize("payload", [None, [], {"metadata": {}}, {"metadata": {}, "struktur": "x"}, {**rab(), "parser_version": "2.0"}, {**rab(), "struktur": ["x"]}])
def test_an_unexpected_rab_shape_or_version_is_reported(payload):
    with pytest.raises(ExtractionFormatError):
        parse_rab(payload)

def test_the_rab_for_tim_b_has_a_header_and_one_line_per_item_and_can_be_cut():
    doc = parse_rab(rab(tahun_anggaran=2026, alokasi_dana=489404000, ro_tabel="4492.EBD.001 Layanan"))

    text, cut = doc.render_for_tim_b()

    assert cut is False
    assert text.splitlines() == [
        "Tahun anggaran: 2026", "Rincian Output: 4492.EBD.001 Layanan", "Alokasi dana: Rp489.404.000",
        "Kolom: Akun | Komponen | Kelompok | Uraian | Rincian Perhitungan | Volume | Satuan | Harga Satuan | Jumlah",
        "Akun: 521211 Belanja Bahan; Komponen: 051 Pemantauan; Kelompok: Laporan Tahunan; Uraian: -Kertas HVS; "
        "Rincian Perhitungan: 2 RIM; Volume: 2; Satuan: RIM; Harga Satuan: Rp40.000; Jumlah: Rp80.000",
    ]
    text, cut = doc.render_for_tim_b(max_rows=0)
    assert cut is True and text.splitlines()[-1] == "(1 baris lainnya tidak ditampilkan)"

# --- hasil extract() dan Lapis A --------------------------------------------------------

EXAMPLES = Path(__file__).resolve().parents[2] / "docs" / "api" / "examples" / "team-a"


def example(name):
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def result(**extra):
    return {"schema_version": "2.0", "tor": example("tor.example.json"), "rab": example("rab.example.json"),
            "format_check": example("format-check.example.json"), "extraction_path": "team1", "warnings": [], **extra}


def test_the_examples_in_the_contract_document_are_read_by_the_application():
    extraction = parse_extraction(result())

    assert [s.title for s in extraction.tor.sections][:2] == ["Latar Belakang", "Dasar Hukum"]
    assert extraction.rab.volume_ro() == ("4 Dokumen", "header") and len(extraction.rab.items) == 2
    assert extraction.format_check.by_code()["I.S.1"].status == "Tidak Sesuai atau perlu revisi"
    assert extraction.extraction_path == "team1"


def test_one_document_may_fail_but_not_both():
    only_rab = parse_extraction(result(tor=None, warnings=["TOR tidak terbaca"]))

    assert only_rab.tor is None and only_rab.warnings == ("TOR tidak terbaca",)
    with pytest.raises(ExtractionFormatError, match="sama-sama"):
        parse_extraction(result(tor=None, rab=None))


def test_format_check_is_optional():
    assert parse_extraction(result(format_check=None)).format_check is None


@pytest.mark.parametrize("change, message", [
    ({"schema_version": "1.0"}, "belum didukung"),
    ({"extraction_path": "docling"}, "extraction_path"),
    ({"warnings": "tidak ada"}, "warnings"),
    ({"warnings": [1]}, "warnings"),
])
def test_a_wrong_wrapper_is_reported(change, message):
    with pytest.raises(ExtractionFormatError, match=message):
        parse_extraction(result(**change))


def test_a_missing_key_is_named():
    broken = result()
    del broken["extraction_path"]
    with pytest.raises(ExtractionFormatError, match="extraction_path"):
        parse_extraction(broken)
    with pytest.raises(ExtractionFormatError):
        parse_extraction([])


@pytest.mark.parametrize("payload, message", [
    (None, "daftar items"),
    ({"items": []}, "ruleset_version"),
    ({"ruleset_version": "1", "items": [{"status": "Sesuai", "alasan": ""}]}, "item_code"),
    ({"ruleset_version": "1", "items": [{"item_code": "I.A.1", "status": "Lulus", "alasan": ""}]}, "status harus"),
    ({"ruleset_version": "1", "items": [{"item_code": "I.A.1", "status": "Sesuai"}]}, "alasan"),
    ({"ruleset_version": "1", "items": [{"item_code": "I.A.1", "status": "Sesuai", "alasan": ""}] * 2}, "lebih dari sekali"),
])
def test_a_wrong_format_check_is_reported(payload, message):
    with pytest.raises(ExtractionFormatError, match=message):
        parse_format_check(payload)


def test_the_checking_script_accepts_the_examples_and_rejects_a_broken_file(tmp_path, capsys):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import check_extraction

    ok = check_extraction.main(["--tor", str(EXAMPLES / "tor.example.json"), "--rab", str(EXAMPLES / "rab.example.json"),
                                "--format-check", str(EXAMPLES / "format-check.example.json")])
    assert ok == 0 and "volume RO '4 Dokumen'" in capsys.readouterr().out

    broken = tmp_path / "tor.json"
    broken.write_text('[{"section_title": "A"}]', encoding="utf-8")
    assert check_extraction.main(["--tor", str(broken)]) == 1
    assert "TOR TIDAK SAH" in capsys.readouterr().out


# --- saran pada butir Lapis A -------------------------------------------------------------------

def test_a_lapis_a_item_may_carry_a_suggestion():
    payload = {"ruleset_version": "v1", "items": [
        {"item_code": "III.K.1", "status": "Tidak Sesuai atau perlu revisi", "alasan": "Tanda tangan tidak ada.", "saran": "  Tambahkan tanda tangan. "},
        {"item_code": "III.A.1", "status": "Sesuai", "alasan": "ada"}]}

    items = {item.item_code: item for item in parse_format_check(payload).items}

    assert items["III.K.1"].saran == "Tambahkan tanda tangan."
    assert items["III.A.1"].saran == ""


def test_a_suggestion_that_is_not_text_breaks_the_contract():
    payload = {"ruleset_version": "v1", "items": [{"item_code": "III.K.1", "status": "Sesuai", "alasan": "ada", "saran": 3}]}

    with pytest.raises(ExtractionFormatError, match="saran harus berupa teks"):
        parse_format_check(payload)


@pytest.mark.parametrize("rincian", ["tabel", {"title": "x"}, {"tables": "bukan daftar"}])
def test_a_detail_table_that_is_not_an_object_with_tables_is_rejected(rincian):
    payload = {"ruleset_version": "v", "items": [{"item_code": "IV.B.1", "status": "Sesuai", "alasan": "ok", "rincian": rincian}]}

    with pytest.raises(ExtractionFormatError, match="rincian"):
        parse_format_check(payload)

# --- Nama komponen RAB (IV.A.1) ---------------------------------------------------------------------

def test_the_component_names_are_listed_once_each_in_document_order():
    rab = parse_rab({"parser_version": "1.19", "metadata": {}, "struktur": [
        {"tipe": "komponen", "kode": "052", "uraian": "Pelaksanaan", "children": [
            {"tipe": "akun", "kode": "521211", "uraian": "Belanja Bahan", "items": [{"uraian": "ATK"}, {"uraian": "Kertas"}]}]},
        {"tipe": "komponen", "kode": "051", "uraian": "Persiapan", "children": [
            {"tipe": "akun", "kode": "522151", "uraian": "Belanja Jasa Profesi", "items": [{"uraian": "Narasumber"}]}]},
        {"tipe": "komponen", "kode": "053", "uraian": "Pelaporan", "children": []},
        {"tipe": "akun", "kode": "521211", "uraian": "Belanja Bahan", "items": [{"uraian": "Tanpa komponen"}]}]})

    assert rab.component_names() == ["052 Pelaksanaan", "051 Persiapan", "053 Pelaporan"]  # komponen tanpa rincian pun ikut
