"""Adapter ke kode Tim A: penerjemahan hasil pemeriksaan, penggabungan bagian TOR, dan ekstraksi PDF yang sungguhan."""
import json
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import httpx
import pypdfium2 as pdfium
import pytest
from PIL import Image, ImageDraw, ImageFont

from app.schemas.result import ERROR_STATUS
from app.services.ingestion_tor_rab import tima
from app.services.ingestion_tor_rab.contract import extract
from app.services.review.documents import parse_extraction, parse_format_check
from app.services.review.format import run_format_check

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "docs" / "api" / "examples" / "team-a"
TOR_PDF = Path(__file__).parent / "fixtures" / "tor_sintetis.pdf"
SESUAI, TIDAK = "Sesuai", "Tidak Sesuai atau perlu revisi"


def row(code="III.A.1", status="LOLOS", **extra):
    return {"kriteria_kode": code, "status": status, "alasan": f"alasan {code}", "feedback": "", "jenis_dokumen": "RAB",
            "evidence": {"quote": None, "location": None}, "evidence_quote": "", **extra}


# --- penerjemahan baris pemeriksaan (tanpa kode Tim A) -------------------------------------------------

@pytest.mark.parametrize("status, expected", [("LOLOS", SESUAI), ("TIDAK", TIDAK), ("MANUAL", ERROR_STATUS), ("lolos", SESUAI), ("ANEH", ERROR_STATUS)])
def test_the_status_of_tim_a_becomes_ours_and_manual_means_an_error(status, expected):
    assert tima.format_item(row(status=status))["status"] == expected


def test_a_suggestion_is_kept_only_for_an_item_that_needs_revision():
    assert tima.format_item(row(status="TIDAK", feedback="Tambahkan tanda tangan."))["saran"] == "Tambahkan tanda tangan."
    assert "saran" not in tima.format_item(row(status="LOLOS", feedback="SBM yang digunakan: TA 2026."))
    assert "saran" not in tima.format_item(row(status="MANUAL", feedback="SBM yang digunakan: TA 2026."))


def evidence_at(quote, **location):
    return {"quote": quote, "location": {"json_path": None, "section": None, "heading": None, **location}}


NAMES = tima.Names(
    fields={"I.A": "Kementerian Negara/Lembaga", "I.B": "Unit Eselon I/II", "I.N": "Penerima Manfaat",
            "I.S.1": "Tanda Tangan", "I.S.2": "Penanggung Jawab"},
    places={"I.A.1": "Kementerian Negara/Lembaga", "I.B.1": "Unit Eselon I/II", "I.S.1": "Tanda Tangan, Penanggung Jawab"},
    rab={"struktur": [{"tipe": "program", "kode": "EB", "children": [{"tipe": "akun", "kode": "524111", "uraian": "Belanja Perjalanan"}]}]},
)


def test_a_tor_quote_is_placed_by_the_field_its_own_criterion_checks_not_by_the_json_path():
    # Tim A menunjuk isian menurut kutipan: dua isian "[MASKED DATA]" membuat I.B.1 menunjuk $.fields.I.A.
    masked = evidence_at("[MASKED DATA]", json_path="$.fields.I.A")

    items = [tima.format_item(row(code, jenis_dokumen="TOR", evidence=masked), NAMES) for code in ("I.A.1", "I.B.1", "I.S.1", "I.C.1")]

    assert [item["bukti"] for item in items] == [
        [{"dokumen": "TOR", "bagian": "Kementerian Negara/Lembaga", "kutipan": "[MASKED DATA]"}],
        [{"dokumen": "TOR", "bagian": "Unit Eselon I/II", "kutipan": "[MASKED DATA]"}],
        [{"dokumen": "TOR", "bagian": "Tanda Tangan, Penanggung Jawab", "kutipan": "[MASKED DATA]"}],
        [{"dokumen": "TOR", "kutipan": "[MASKED DATA]"}],  # tanpa label: hanya dokumennya, bukan $.fields.I.A
    ]


@pytest.mark.parametrize("location, place", [
    ({"json_path": "$.metadata.satuan_ukur"}, "Satuan Ukur"),
    ({"json_path": "$.metadata.alokasi_dana"}, "Alokasi Dana"),
    ({"json_path": "$.metadata.unit_eselon2_satker"}, "Unit Eselon II/Satker"),
    ({"json_path": "$.x", "heading": "kode_ro"}, "Kode RO"),
    ({"json_path": "$.struktur[0].children[0]"}, "Akun 524111"),
    ({"json_path": "$.struktur[0]"}, "Program EB"),
    ({"json_path": "$.struktur[0].children[5]"}, None),  # tidak ada di RAB (induknya ada)
    ({"json_path": "$.struktur[0].anak[0]"}, None),  # kunci salah di bawah baris yang ada: bukan baris itu
    ({"json_path": "$.struktur[0].children[0].kode"}, None),  # bukan baris anggaran
    ({"section": "Rekap"}, "Rekap"),
])
def test_a_rab_quote_gets_a_readable_place_and_never_a_json_path(location, place):
    item = tima.format_item(row("IV.B.1", evidence=evidence_at("Belanja", **location)), NAMES)

    assert item["bukti"] == [{"dokumen": "RAB", **({"bagian": place} if place else {}), "kutipan": "Belanja"}]


INDICATORS = ["Persentase (%) Batas Tertinggi Nilai Temuan LHP BPK", "Nilai Kinerja  Anggaran\nDitjen ID", "Nilai SPIP Ditjen ID"]


def test_a_quote_written_as_a_json_list_becomes_a_numbered_list_like_in_the_document():
    item = tima.format_item(row("III.E.1", jenis_dokumen="RAB", evidence_quote=json.dumps(INDICATORS, ensure_ascii=False)))

    assert item["bukti"][0]["kutipan"] == ("1. Persentase (%) Batas Tertinggi Nilai Temuan LHP BPK 2. Nilai Kinerja Anggaran Ditjen ID "
                                           "3. Nilai SPIP Ditjen ID")


@pytest.mark.parametrize(("quote", "expected"), [
    ('["Nilai SPIP Ditjen ID"]', "Nilai SPIP Ditjen ID"),  # satu butir: tanpa nomor
    ('["a", "", "  ", "b"]', "1. a 2. b"),  # butir kosong dibuang
    ("[1, 2.5]", "1. 1 2. 2.5"),
    ("[MASKED DATA]", "[MASKED DATA]"),  # bukan JSON
    ("[MASKED DATA] dan [MASKED DATA]", "[MASKED DATA] dan [MASKED DATA]"),
    ('["a", {"b": 1}]', '["a", {"b": 1}]'),  # bukan daftar teks
    ("[true, false]", "[true, false]"),
    ('[""]', '[""]'),
    ("[]", "[]"),
    ('{"a": 1}', '{"a": 1}'),
    ("Kegiatan BMN", "Kegiatan BMN"),
])
def test_only_a_json_list_of_plain_values_is_turned_into_a_list(quote, expected):
    assert tima.list_quote(quote) == expected


def test_a_row_without_a_quote_or_a_known_document_has_no_evidence():
    assert tima.format_item(row("III.A.1"))["bukti"] == []
    assert tima.format_item(row("III.A.1", jenis_dokumen="LAINNYA", evidence_quote="x"))["bukti"] == []


@pytest.mark.parametrize("document, alasan, expected", [
    ("TOR", "Kriteria I.A.1 terpenuhi. Field TOR ditemukan dan memenuhi pemeriksaan keberadaan.", "Informasi ini ditemukan di TOR."),
    ("RAB", "Kriteria III.G.1 terpenuhi. Key dan nilai ditemukan", "Informasi ini ditemukan di RAB."),
    ("RAB", "Kriteria III.D.1 belum terpenuhi: Key wajib tidak ditemukan atau nilainya kosong.",
     "Informasi ini tidak ditemukan di RAB atau isinya kosong."),
    ("RAB", "Kriteria III.K.1 belum terpenuhi: Nama dan jabatan wajib tersedia, serta tanda_tangan atau tanda_tangan_elektronik harus true.",
     "Nama dan jabatan penanda tangan wajib tercantum, dan RAB harus ditandatangani (basah atau elektronik)."),
    ("TOR", "Kriteria I.T.1 belum terpenuhi: Label NIP secara eksplisit tidak ditemukan.", "Label NIP tidak ditemukan."),
    ("RAB", "Kriteria III.L.1 belum terpenuhi: Key ditemukan tetapi nilai/flag verifikasi belum memenuhi syarat.",
     "Informasi ini ada di RAB, tetapi isinya belum memenuhi syarat."),
    ("TOR", "Kriteria I.N.1 belum terpenuhi (1 bagian kurang): I.N belum tercantum dalam dokumen.",
     "Belum lengkap: Penerima Manfaat belum tercantum dalam dokumen."),
    ("TOR", "Kriteria I.S.1 belum terpenuhi (2 bagian kurang): I.S.1 tidak terdeteksi pada dokumen; I.S.2 tidak terdeteksi pada dokumen.",
     "Belum lengkap: Tanda Tangan tidak terdeteksi pada dokumen; Penanggung Jawab tidak terdeteksi pada dokumen."),
    ("TOR", "Kriteria I.B.1 belum terpenuhi: Field TOR tidak memenuhi syarat present=true, label_found=true, dan value tidak kosong: I.A, I.B.",
     "Informasi ini belum lengkap di TOR: Kementerian Negara/Lembaga, Unit Eselon I/II."),
    # Catatan yang tidak dikenali: hanya awalan "Kriteria X" yang dibuang; kode isian yang tidak dikenal tetap.
    ("RAB", "Kriteria III.A.1 terpenuhi. nama ditemukan di kop", "Nama ditemukan di kop."),
    ("RAB", "Kriteria III.A.1 terpenuhi. ", "Informasi ini ditemukan di RAB."),
    ("TOR", "Kriteria I.Z.1 belum terpenuhi: I.Z kosong, lihat II.A.", "Belum terpenuhi: I.Z kosong, lihat II.A."),
    # Alasan selain kalimat baku (mis. BAS, SBM) tidak diubah.
    ("RAB", "Seluruh 1 kode dan uraian akun sesuai BAS KEP-331/PB/2021.", "Seluruh 1 kode dan uraian akun sesuai BAS KEP-331/PB/2021."),
])
def test_the_fixed_sentences_of_tim_a_become_plain_language(document, alasan, expected):
    assert tima.format_item(row("X.1", jenis_dokumen=document, alasan=alasan), NAMES)["alasan"] == expected


def test_a_suggestion_names_the_fields_and_ends_its_sentence_before_the_focus():
    item = tima.format_item(row("I.N.1", "TIDAK", jenis_dokumen="TOR",
                                feedback="Tambahkan penerima manfaat Fokus pada: I.N belum tercantum dalam dokumen."), NAMES)

    assert item["saran"] == "Tambahkan penerima manfaat. Fokus pada: Penerima Manfaat belum tercantum dalam dokumen."
    assert tima.format_item(row(status="TIDAK", feedback="Lengkapi. Fokus pada: x"), NAMES)["saran"] == "Lengkapi. Fokus pada: x"


def missing(feedback, alasan="Kriteria I.I.1 belum terpenuhi (1 bagian kurang): I.I tidak terdeteksi pada dokumen."):
    return tima.format_item(row("I.I.1", "TIDAK", jenis_dokumen="TOR", alasan=alasan, feedback=feedback),
                            tima.Names(fields={"I.I": "Klasifikasi Rincian Output", "I.J": "Rincian Output"}))


def test_a_focus_that_only_repeats_the_reason_is_left_out_of_the_suggestion():
    item = missing("Tambahkan informasi KRO sesuai SEB No. 6/2025 Fokus pada: I.I tidak terdeteksi pada dokumen.")

    assert item["alasan"] == "Belum lengkap: Klasifikasi Rincian Output tidak terdeteksi pada dokumen."
    assert item["saran"] == "Tambahkan informasi KRO sesuai SEB No. 6/2025."


def test_a_focus_that_says_something_new_stays():
    item = missing("Tambahkan informasi KRO. Fokus pada: I.J tidak terdeteksi pada dokumen.")

    assert item["saran"] == "Tambahkan informasi KRO. Fokus pada: Rincian Output tidak terdeteksi pada dokumen."


def test_a_focus_on_several_gaps_is_left_out_only_when_the_reason_names_them_all():
    reason = "Kriteria I.I.1 belum terpenuhi (2 bagian kurang): I.I tidak terdeteksi pada dokumen; I.J tidak terdeteksi pada dokumen."
    both = "Lengkapi 2 bagian. Fokus pada: I.J tidak terdeteksi pada dokumen; I.I tidak terdeteksi pada dokumen."

    assert missing(both, alasan=reason)["saran"] == "Lengkapi 2 bagian."
    assert missing(both)["saran"].endswith("Fokus pada: Rincian Output tidak terdeteksi pada dokumen; "
                                           "Klasifikasi Rincian Output tidak terdeteksi pada dokumen.")


def test_a_suggestion_that_is_only_the_repeated_focus_is_kept_whole():
    assert missing("Fokus pada: I.I tidak terdeteksi pada dokumen.")["saran"] == "Fokus pada: Klasifikasi Rincian Output tidak terdeteksi pada dokumen."
    assert missing("Lengkapi. Fokus pada: ")["saran"] == "Lengkapi. Fokus pada:"


def test_the_tor_is_written_out_per_page_from_the_extractor_blocks():
    doc = {"blocks": [
        {"type": "heading", "page": 1, "text": "KERANGKA ACUAN KERJA"},
        {"type": "paragraph", "page": 1, "text": "Program : Dukungan Manajemen"},
        {"type": "table", "page": 2, "pages": [2, 3], "cells": [{"text": "No"}, {"text": "Risiko SDM"}, {"text": ""}, "rusak"]},
        {"type": "figure", "page": 4, "text": "gambar"}, {"type": "paragraph", "page": 5, "text": "  "},
        {"type": "paragraph", "page": 0, "text": "halaman tidak sah"}, {"type": "paragraph", "page": True, "text": "x"}, "rusak",
    ]}

    assert tima.tor_pages(doc) == [
        {"halaman": 1, "teks": "KERANGKA ACUAN KERJA\nProgram : Dukungan Manajemen"},
        {"halaman": 2, "teks": "No Risiko SDM"}, {"halaman": 3, "teks": "No Risiko SDM"},
    ]
    assert tima.tor_pages({"blocks": []}) is None


def test_the_pdf_text_of_a_page_wins_over_blocks_that_span_pages():
    # Blok identitas melintasi halaman 1-2: dari blok saja, "Rincian Output" ikut tercatat di halaman 1.
    doc = {"blocks": [{"type": "paragraph", "page": 1, "pages": [1, 2], "text": "Kegiatan : BMN\nRincian Output : Layanan Perkantoran"},
                      {"type": "paragraph", "page": 3, "text": "Halaman hasil scan"}]}
    pdf = {1: "Kegiatan : BMN", 2: "Rincian Output : Layanan Perkantoran", 3: "   "}

    assert tima.tor_pages(doc, pdf) == [
        {"halaman": 1, "teks": "Kegiatan : BMN"},
        {"halaman": 2, "teks": "Rincian Output : Layanan Perkantoran"},
        {"halaman": 3, "teks": "Halaman hasil scan"},  # tanpa lapisan teks: dari blok ekstraktor
    ]
    assert tima.tor_pages({"blocks": []}, {4: "Hanya dari PDF"}) == [{"halaman": 4, "teks": "Hanya dari PDF"}]


def test_rab_evidence_carries_the_page_of_its_budget_line():
    rab = {"struktur": [{"tipe": "program", "kode": "EB", "halaman": 2, "children": [{"tipe": "akun", "kode": "524111", "halaman": True}]}]}
    names = tima.Names(rab=rab)

    on_line = tima.format_item(row("IV.B.1", evidence=evidence_at("Belanja", json_path="$.struktur[0]")), names)
    bad_page = tima.format_item(row("IV.B.1", evidence=evidence_at("Belanja", json_path="$.struktur[0].children[0]")), names)
    header = tima.format_item(row("III.I.1", evidence=evidence_at("Dokumen", json_path="$.metadata.satuan_ukur")), names)

    assert on_line["bukti"] == [{"dokumen": "RAB", "bagian": "Program EB", "kutipan": "Belanja", "halaman": 2}]
    assert "halaman" not in bad_page["bukti"][0] and "halaman" not in header["bukti"][0]


@pytest.mark.parametrize(("signer", "page"), [
    ({"tanda_tangan": {"detected": True, "halaman": 10}, "nip": {"halaman": 9}}, 10),  # blok tanda tangan dulu
    ({"tanda_tangan": {"detected": False, "halaman": None}, "nip": {"halaman": 9}}, 9),  # lalu baris NIP
    ({"tanda_tangan": {"halaman": True}, "nip": {"halaman": 0}}, None),
    ({"tanda_tangan": "rusak"}, None),
    (None, None),
])
def test_signer_evidence_carries_the_page_of_the_signature_block(signer, page):
    names = tima.Names(rab={"struktur": [], "penandatangan": signer})

    for path in ("$.metadata.penanggung_jawab.nama", "$.metadata.penanggung_jawab.nip", "$.penandatangan.jabatan"):
        item = tima.format_item(row("III.K.1", evidence=evidence_at("[MASKED DATA PEJABAT]", json_path=path)), names)
        assert item["bukti"][0].get("halaman") == page
    identity = tima.format_item(row("III.A.1", evidence=evidence_at("Kementerian", json_path="$.metadata.kementerian")), names)
    assert "halaman" not in identity["bukti"][0]  # identitas: halaman tidak dicatat Tim A, dicari aplikasi


def test_rab_page_texts_skip_empty_pages_and_an_unreadable_pdf(tmp_path, monkeypatch):
    pages = tima.rab_page_texts(str(TOR_PDF))
    assert pages[0]["halaman"] == 1 and pages[0]["teks"].strip()

    monkeypatch.setattr(tima, "pdf_page_texts", lambda path: {2: "Kepala Biro", 1: "  ", 3: "Jakarta"})
    assert tima.rab_page_texts("rab.pdf") == [{"halaman": 2, "teks": "Kepala Biro"}, {"halaman": 3, "teks": "Jakarta"}]
    monkeypatch.setattr(tima, "pdf_page_texts", lambda path: {1: ""})
    assert tima.rab_page_texts("rab.pdf") is None  # hasil scan tanpa lapisan teks
    broken = tmp_path / "rusak.pdf"
    broken.write_bytes(b"bukan pdf")
    monkeypatch.undo()
    assert tima.rab_page_texts(str(broken)) is None


def test_names_come_from_the_field_labels_and_the_rules_of_tim_a():
    fields = {"fields": {"I.A": {"label": "Kementerian Negara/Lembaga"}, "I.S.1": {"label": "Tanda Tangan"},
                         "I.S.2": {"label": "Penanggung Jawab"}, "I.X": {"label": " "}, "I.Y": "rusak"}}
    rules = {"I.A.1": ["I.A"], "I.S.1": ["I.S.1", "I.S.2"], "I.X.1": ["I.X"], "I.Q.1": ["I.Q"]}

    names = tima.names_for(fields, rules, {"struktur": []})

    assert names.fields == {"I.A": "Kementerian Negara/Lembaga", "I.S.1": "Tanda Tangan", "I.S.2": "Penanggung Jawab"}
    assert names.places == {"I.A.1": "Kementerian Negara/Lembaga", "I.S.1": "Tanda Tangan, Penanggung Jawab"}
    assert names.rab == {"struktur": []}
    assert tima.names_for(None, rules, None) == tima.Names()


def _signature_fields(signature_label: bool = True, signer_label: bool = True, signer: str = "Dr. Budi") -> dict:
    return {"fields": {"I.S.1": {"label": "Tanda Tangan", "present": True, "label_found": signature_label, "value": "Tanda Tangan Basah"},
                       "I.S.2": {"label": "Penanggung Jawab", "present": bool(signer), "label_found": signer_label, "value": signer}}}


def _signature_row(fields: dict) -> dict:
    """Baris I.S.1 dari ``checklist_tor`` Tim A yang asli, lalu aturan label aplikasi."""
    rows = tima.require_labels(tima._load().ctor.evaluate_document(fields, "tor.pdf"), fields)
    return next(row for row in rows if row["kriteria_kode"] == "I.S.1")


def test_signature_and_signer_with_their_labels_meet_i_s_1():
    assert _signature_row(_signature_fields())["status"] == "LOLOS"


@pytest.mark.parametrize(("signature_label", "signer_label", "missing"), [
    (True, False, "Penanggung Jawab"), (False, True, "Tanda Tangan"), (False, False, "Tanda Tangan dan Penanggung Jawab")])
def test_i_s_1_without_the_label_of_the_signer_or_signature_is_not_met_like_the_merge_of_tim_a(signature_label, signer_label, missing):
    fields = _signature_fields(signature_label, signer_label)
    raw = tima._load().ctor.evaluate_document(fields, "tor.pdf")
    assert next(row for row in raw if row["kriteria_kode"] == "I.S.1")["status"] == "LOLOS"  # checklist_tor sendiri meloloskannya
    row = _signature_row(fields)

    item = tima.format_item(row, NAMES)

    assert row["status"] == "TIDAK" and item["status"] == tima._STATUS["TIDAK"]
    assert item["alasan"] == f"Isi {missing} ditemukan, tetapi label/judulnya tidak terdeteksi secara eksplisit."
    assert item["saran"] == f"Cantumkan label/judul {missing} secara eksplisit."


def test_an_empty_signer_stays_not_met_with_the_reason_of_tim_a():
    row = _signature_row(_signature_fields(signer_label=False, signer=""))
    assert row["status"] == "TIDAK" and "label/judulnya" not in row["alasan"]


def test_only_passing_rows_with_a_required_label_are_touched():
    fields = {"fields": {"I.A": {"label": "K/L", "present": True, "label_found": False, "value": "x"}}}
    rows = [{"kriteria_kode": "I.A.1", "status": "LOLOS"}, {"kriteria_kode": "I.S.1", "status": "MANUAL"}]
    assert tima.require_labels([dict(row) for row in rows], fields) == rows


def test_the_llm_criteria_are_left_out_of_format_check_and_each_code_appears_once():
    tor = [row("I.A.1", jenis_dokumen="TOR"), row("I.M.1", "MANUAL", jenis_dokumen="TOR"), row("I.R.1", "TIDAK", jenis_dokumen="TOR")]
    rab = [row("III.A.1"), row("III.A.1", "TIDAK"), row("IV.C.1", "MANUAL")]

    result = tima.format_check(tor, rab, "v-uji")

    assert [item["item_code"] for item in result["items"]] == ["I.A.1", "III.A.1", "IV.C.1"]
    assert result["ruleset_version"] == "v-uji" and result["peringatan"] == []
    parse_format_check(result)  # sesuai kontrak


# --- tabel rincian IV.B-D (pop-up "Rincian") -----------------------------------------------------------

IV_B_HEADERS = ["No", "Kode akun", "Uraian RAB", "Uraian BAS (KEP-331)", "Hasil", "Keterangan", "Lokasi"]
IV_C_HEADERS = ["No", "Kode akun", "Uraian item", "Harga satuan RAB", "Kode alasan", "Hasil", "Keterangan (reasoning)",
                "Besaran SBM (dibandingkan)"]
REFERENCES = {"IV.B": "Kepdirjen Perbendaharaan Nomor KEP-331/PB/2021", "IV.C": "Standar Biaya Masukan TA 2026 (PMK 32/2025)",
              "IV.D": "Standar Biaya Masukan TA 2026 (PMK 32/2025)"}


def test_the_bas_detail_table_drops_the_internal_location_and_uses_our_result_words():
    rows = [[1, "521211", "Belanja Bahan", "Belanja Bahan", "LOLOS", "uraian sama persis dengan BAS", "$.struktur[0]"],
            [2, "524111", "Belanja Perjalanan Biasa", "Belanja Perjalanan Dinas Biasa", "TIDAK", "uraian berbeda", "$.struktur[1]"],
            [3, "521219", "Belanja Barang", "-", "MANUAL", "uraian BAS rusak", None]]

    item = tima.format_item(row("IV.B.1", "TIDAK", detail_headers=IV_B_HEADERS, detail_rows=rows), references=REFERENCES)

    assert item["rincian"] == {"title": "Rincian Reviu Kodefikasi Komponen Belanja", "reference": REFERENCES["IV.B"], "tables": [{
        "title": None, "headers": ["No", "Kode akun", "Uraian RAB", "Uraian BAS (KEP-331)", "Hasil", "Keterangan"],
        "rows": [["1", "521211", "Belanja Bahan", "Belanja Bahan", "Sesuai", "uraian sama persis dengan BAS"],
                 ["2", "524111", "Belanja Perjalanan Biasa", "Belanja Perjalanan Dinas Biasa", "Tidak sesuai", "uraian berbeda"],
                 ["3", "521219", "Belanja Barang", "-", "Periksa manual", "uraian BAS rusak"]]}]}


def test_the_sbm_detail_table_drops_the_reason_code_and_renames_columns_and_is_kept_when_tim_a_cannot_decide():
    rows = [[1, "524111", "Uang Harian", "530000", "PROVINSI_TIDAK_DISEBUT", "MANUAL", "provinsi tujuan tidak disebut", "-"]]

    item = tima.format_item(row("IV.C.1", "MANUAL", detail_headers=IV_C_HEADERS, detail_rows=rows), references=REFERENCES)

    assert item["status"] == TIDAK  # item yang perlu diperiksa manual bukan galat proses
    [table] = item["rincian"]["tables"]
    assert table["headers"] == ["No", "Kode akun", "Uraian item", "Harga satuan RAB", "Hasil", "Keterangan", "Besaran SBM"]
    assert table["rows"] == [["1", "524111", "Uang Harian", "530000", "Periksa manual", "provinsi tujuan tidak disebut", "-"]]
    assert item["rincian"]["reference"] == REFERENCES["IV.C"]


UNDECIDED = ("5 dari 7 item yang diperiksa LOLOS; 2 item MANUAL. Rincian kode: PROVINSI_TIDAK_DISEBUT 1, "
             "PADANAN_TIDAK_ADA 1. Pengecekan dilakukan terhadap SBM Lampiran I sebagai batas tertinggi.")
UNDECIDED_ROWS = [[1, "524111", "Uang Harian", "530000", "PROVINSI_TIDAK_DISEBUT", "MANUAL", "x", "-"],
                  [2, "521211", "ATK", "10000", "PADANAN_TIDAK_ADA", "MANUAL", "y", "-"],
                  [3, "521211", "Snack", "10000", "HARGA_SESUAI", "LOLOS", "z", "-"]]


def test_an_sbm_check_with_only_undecided_items_asks_to_check_them_instead_of_failing():
    item = tima.format_item(row("IV.C.1", "MANUAL", alasan=UNDECIDED, feedback="SBM yang digunakan: TA 2026 (PMK 32/2025).",
                                detail_headers=IV_C_HEADERS, detail_rows=UNDECIDED_ROWS))

    assert item["status"] == TIDAK
    assert item["alasan"] == ("5 dari 7 item tidak melebihi batas tertinggi; 2 item perlu diperiksa manual: 1 tidak menyebut "
                              "nama provinsi dan 1 tidak memiliki padanan SBM. Pengecekan dilakukan terhadap SBM Lampiran I "
                              "sebagai batas tertinggi.")
    assert item["saran"] == f"{tima.sbm_text.MANUAL_ADVICE} SBM yang digunakan: TA 2026 (PMK 32/2025)."


@pytest.mark.parametrize("rows", [None, [], [[1, "524111", "Uang Harian", "530000", "HARGA_SESUAI", "LOLOS", "z", "-"]]])
def test_an_sbm_check_tim_a_could_not_run_stays_a_process_error(rows):
    item = tima.format_item(row("IV.C.1", "MANUAL", alasan="Tahun anggaran RAB tidak terbaca.", detail_headers=IV_C_HEADERS,
                                detail_rows=rows))

    assert item["status"] == ERROR_STATUS and item["alasan"] == "Tahun anggaran RAB tidak terbaca."
    assert "saran" not in item


def test_only_the_sbm_check_turns_undecided_items_into_a_finding():
    item = tima.format_item(row("IV.B.1", "MANUAL", alasan=UNDECIDED, detail_headers=IV_C_HEADERS, detail_rows=UNDECIDED_ROWS))
    assert item["status"] == ERROR_STATUS and "LOLOS" in item["alasan"]


def test_reasons_and_advice_have_no_line_breaks_or_double_spaces():
    item = tima.format_item(row("III.E.1", "TIDAK", alasan="Indikator  Kinerja\n Kegiatan tidak ada.",
                                feedback="Tambahkan Indikator Kinerja Kegiatan\n dilaksanakan  oleh unit."))

    assert item["alasan"] == "Indikator Kinerja Kegiatan tidak ada."
    assert item["saran"] == "Tambahkan Indikator Kinerja Kegiatan dilaksanakan oleh unit."


def test_the_sbm_detail_rows_get_short_titles_sorted_numbers_and_no_matching_notes():
    headers = ["No", "Kode akun", "Uraian item", "Harga satuan RAB", "Kode alasan", "Padanan SBM", "No SBM", "Hasil",
               "Keterangan (reasoning)", "Besaran SBM (dibandingkan)"]
    chain = "SATUAN BIAYA PERJALANAN DINAS > SATUAN BIAYA UANG HARIAN > Uang Harian > LUAR KOTA"
    rows = [[1, "524111", "Uang Harian", "430,000", "HARGA_MELEBIHI_BATAS", chain, "25.1.10, 25.1.2, 25.1.2", "TIDAK",
             f"Harga Rp430,000 melebihi batas tertinggi Rp350,000 untuk {chain}. Cara pencocokan: konteks.", "350,000"]]

    [table] = tima.format_item(row("IV.C.1", "TIDAK", detail_headers=headers, detail_rows=rows))["rincian"]["tables"]

    assert table["rows"] == [["1", "524111", "Uang Harian", "430.000", "Uang Harian > Luar Kota", "25.1.2, 25.1.10", "Tidak sesuai",
                              "Harga Rp430.000 melebihi batas tertinggi Rp350.000 untuk Uang Harian > Luar Kota.", "350.000"]]


def test_the_support_cost_detail_has_the_components_and_the_calculation():
    detail = (["No", "Kode akun", "Uraian item", "Jumlah (Rp)", "Kategori", "Kata kunci", "Lokasi"],
              [[1, "521211", "Konsumsi Rapat (makan)", "8,190,000", "b. Biaya konsumsi rapat dalam kantor", "konsumsi + rapat", "$.s"]])
    summary = (["Komponen", "Nilai (Rp)", "% dari total RAB"], [["a. Honorarium kegiatan", "607,500,000", "1.54%"]])

    item = tima.format_item(row("IV.D.1", detail_headers=detail[0], detail_rows=detail[1], summary_headers=summary[0],
                                summary_rows=summary[1]), references=REFERENCES)

    assert item["rincian"]["title"] == "Rincian Reviu Komponen Biaya Pendukung"
    assert [t["title"] for t in item["rincian"]["tables"]] == ["Rincian Komponen Pendukung", "Rincian Perhitungan Komponen Pendukung"]
    assert item["rincian"]["tables"][0]["headers"][-1] == "Kata kunci"  # Lokasi dibuang
    assert item["rincian"]["tables"][0]["rows"][0][3] == "8.190.000"  # format Indonesia
    assert item["rincian"]["tables"][1]["rows"] == [["a. Honorarium kegiatan", "607.500.000", "1,54%"]]


@pytest.mark.parametrize("text, expected", [
    ("8,190,000", "8.190.000"), ("40,000", "40.000"), ("14,221,000,000.50", "14.221.000.000,50"), ("48.26%", "48,26%"),
    ("Rp27,989,000 (48.26% dari total RAB)", "Rp27.989.000 (48,26% dari total RAB)"), ("100,00%", "100,00%"),
    ("521211", "521211"), ("1", "1"), ("4.191.549.000", "4.191.549.000"), ("PMK 32/2025", "PMK 32/2025"), ("", ""),
])
def test_detail_numbers_are_written_the_indonesian_way(text, expected):
    assert tima.indonesian_numbers(text) == expected


def test_the_reason_and_advice_of_rab_checks_use_indonesian_numbers_but_tor_checks_are_left_alone():
    reason = "Komponen a–f Rp27,989,000 (48.26% dari total RAB) melebihi batas 30% (Rp17,400,000)."
    rab_item = tima.format_item(row("IV.D.1", "TIDAK", alasan=reason, feedback="Kurangi hingga Rp17,400,000."))
    tor_item = tima.format_item(row("I.Q.1", "TIDAK", jenis_dokumen="TOR", alasan="Biaya 1,500 orang."))

    assert rab_item["alasan"] == "Komponen a–f Rp27.989.000 (48,26% dari total RAB) melebihi batas 30% (Rp17.400.000)."
    assert rab_item["saran"] == "Kurangi hingga Rp17.400.000."
    assert tor_item["alasan"] == "Biaya 1,500 orang."


def test_a_long_detail_table_is_cut_and_says_how_long_it_was(monkeypatch):
    monkeypatch.setattr(tima, "MAX_DETAIL_ROWS", 2)
    rows = [[n, "521211", "x", "x", "LOLOS", "ok", "-"] for n in range(1, 6)]

    [table] = tima.format_item(row("IV.B.1", detail_headers=IV_B_HEADERS, detail_rows=rows))["rincian"]["tables"]

    assert [r[0] for r in table["rows"]] == ["1", "2"] and table["total_rows"] == 5


def test_only_iv_b_to_d_with_a_table_get_a_detail():
    assert "rincian" not in tima.format_item(row("III.A.1", detail_headers=IV_B_HEADERS, detail_rows=[]))
    assert "rincian" not in tima.format_item(row("IV.B.1"))  # Tim A tidak memberi tabel
    assert tima.format_item(row("IV.B.1", detail_headers=IV_B_HEADERS, detail_rows=[]))["rincian"]["reference"] is None  # tanpa acuan


def test_the_sbm_reference_follows_the_budget_year_with_the_year_rules_of_tim_a():
    crab = SimpleNamespace(parse_tahun=lambda value: int(str(value)[-4:]) if value else 0,
                           resolve_tahun_sbm=lambda year: 2026 if year <= 2026 else 2027,
                           SBM_CONFIG={2026: {"dasar": "PMK 32/2025"}, 2027: {"dasar": "KMK 296/2026"}})
    fake = SimpleNamespace(crab=crab)

    assert tima.detail_references(fake, {"metadata": {"tahun_anggaran": "TA 2027"}})["IV.C"] == "Standar Biaya Masukan TA 2027 (KMK 296/2026)"
    assert tima.detail_references(fake, {"metadata": {"tahun_anggaran": 2025}})["IV.D"] == "Standar Biaya Masukan TA 2026 (PMK 32/2025)"
    assert tima.detail_references(fake, {"metadata": {}}) == {"IV.B": tima._BAS_REFERENCE, "IV.C": None, "IV.D": None}
    assert tima.detail_references(fake, None)["IV.B"] == tima._BAS_REFERENCE == "Kepdirjen Perbendaharaan Nomor KEP-331/PB/2021"


def test_format_check_gives_the_detail_to_rab_rows_and_keeps_the_contract():
    result = tima.format_check(None, [row("IV.B.1", detail_headers=IV_B_HEADERS, detail_rows=[])], "v-uji", references=REFERENCES)

    assert result["items"][0]["rincian"]["reference"] == REFERENCES["IV.B"]
    assert parse_format_check(result).items[0].rincian == result["items"][0]["rincian"]


def test_the_tor_identity_comes_from_the_fields_that_are_present_and_filled():
    fields = {"fields": {
        "I.C": {"present": True, "value": " Program Komunikasi Publik "}, "I.F": {"present": False, "value": "dibuang"},
        "I.I": {"present": True, "value": ""}, "I.J": {"present": True, "value": "Konferensi Pers"}, "I.K": {"present": True, "value": 12},
        "I.L": "rusak", "I.A": {"present": True, "value": "bukan identitas RO"},
    }}

    assert tima.identity_from(fields) == {"program": "Program Komunikasi Publik", "rincian_output": "Konferensi Pers", "volume": "12"}
    assert tima.identity_from({"fields": {"I.C": {"present": False, "value": "x"}}}) is None
    assert tima.identity_from(None) is None


# --- penggabungan bagian TOR -------------------------------------------------------------------------

def test_raw_sections_already_represented_by_a_canonical_one_are_dropped_and_the_rest_are_kept():
    canonical = [{"section_title": "Latar Belakang", "context": "isi kanonik"}, {"section_title": "Dasar Hukum", "context": "UU 14"}]
    records = [
        {"section_title": "KERANGKA ACUAN KERJA", "context": "Kegiatan : Pemantauan", "type": "paragraph"},  # judul tak dikenali: ikut
        {"section_title": "A. Latar Belakang", "context": "isi mentah", "type": "paragraph"},  # terwakili: dibuang
        {"section_title": "1. Dasar Hukum", "context": "UU 14", "type": "paragraph"},
        {"section_title": "F. Cost Benefit Analysis :", "context": "| a | b |", "type": "table"},  # belum terwakili: ikut
        {"section_title": "G. Lain", "context": "   ", "type": "paragraph"},  # kosong: dibuang
    ]

    result = tima.tor_sections(canonical, records)

    assert [section["section_title"] for section in result] == ["Latar Belakang", "Dasar Hukum", "KERANGKA ACUAN KERJA", "F. Cost Benefit Analysis :"]
    assert result[0]["context"] == "isi kanonik"


# --- kode Tim A yang sungguhan -----------------------------------------------------------------------

pytest.importorskip("pdfplumber", reason="dependensi Tim A (requirements.txt) belum terpasang")


def test_the_rule_results_for_the_example_rab_go_through_the_whole_contract():
    tima_modules = tima._load()
    rows = tima_modules.crab.evaluate_document(json.loads((EXAMPLES / "rab.example.json").read_text(encoding="utf-8")), "rab.example.json")

    rab = json.loads((EXAMPLES / "rab.example.json").read_text(encoding="utf-8"))
    check = tima.format_check(None, rows, "uji", references=tima.detail_references(tima_modules, rab))
    parsed = parse_format_check(check)
    codes = {item.item_code for item in parsed.items}

    assert {"III.A.1", "III.K.1", "IV.B.1", "IV.C.1", "IV.D.1"} <= codes  # termasuk BAS, SBM, dan batas biaya pendukung
    assert all(code.startswith(("III", "IV")) for code in codes)
    wanted = [{"item_id": code, "display_code": code} for code in sorted(codes)]
    results = {result["item_id"]: result for result in run_format_check(parsed, wanted)}
    assert len(results) == len(codes)
    # Tabel rincian Tim A sampai ke hasil butir IV.B-D, tanpa kolom teknis dan dengan istilah aplikasi.
    for code in ("IV.B.1", "IV.C.1", "IV.D.1"):
        detail = results[code]["detail_table"]
        assert detail["tables"] and all("Lokasi" not in table["headers"] for table in detail["tables"])
    bas = results["IV.B.1"]["detail_table"]
    assert bas["reference"] == tima._BAS_REFERENCE and bas["tables"][0]["rows"]
    assert {row[bas["tables"][0]["headers"].index("Hasil")] for row in bas["tables"][0]["rows"]} <= {"Sesuai", "Tidak sesuai", "Periksa manual"}
    assert [table["title"] for table in results["IV.D.1"]["detail_table"]["tables"]] == list(tima._IV_D_TABLES)
    assert "detail_table" not in results["III.A.1"]


def test_the_signer_and_nip_of_a_parsed_rab_reach_the_checklist():
    """``parse_rab`` menaruh penanda tangan di ``penandatangan``; checklist membacanya dari ``metadata.penanggung_jawab``."""
    modules = tima._load()
    compact = json.loads((EXAMPLES / "rab.example.json").read_text(encoding="utf-8"))
    parsed = {**compact, "metadata": {key: value for key, value in compact["metadata"].items() if key != "penanggung_jawab"}, "penandatangan": {
        "nama": "[MASKED NAMA PEJABAT]", "jabatan": "Sekretaris", "tanda_tangan": {"detected": True, "confidence": "tinggi"},
        "tanda_tangan_elektronik": {"ada_pernyataan": False},
        "nip": {"ada_label": True, "nilai": "199205042099121654", "nilai_status": "terbaca_valid", "teks_baris": "NIP. 199205042099121654"}}}

    def signer_status(document):
        rows = modules.crab.evaluate_document(document, "rab.pdf")
        return {row["kriteria_kode"]: row["status"] for row in rows if row["kriteria_kode"] in ("III.K.1", "III.L.1")}

    assert signer_status(parsed) == {"III.K.1": "TIDAK", "III.L.1": "TIDAK"}  # bentuk yang dulu dikirim aplikasi
    assert signer_status(tima._checklist_input(modules, parsed)) == {"III.K.1": "LOLOS", "III.L.1": "LOLOS"}



def test_a_rab_nip_that_is_not_18_digits_fails_iii_l_1_saying_so():
    modules = tima._load()
    compact = json.loads((EXAMPLES / "rab.example.json").read_text(encoding="utf-8"))
    parsed = {**compact, "metadata": {key: value for key, value in compact["metadata"].items() if key != "penanggung_jawab"}, "penandatangan": {
        "nama": "[MASKED NAMA PEJABAT]", "jabatan": "Sekretaris", "tanda_tangan": {"detected": True, "confidence": "tinggi"},
        "tanda_tangan_elektronik": {"ada_pernyataan": False},
        "nip": {"ada_label": True, "nilai": "19920504209912165", "nilai_status": "terbaca_tidak_valid", "teks_baris": "NIP. 19920504209912165"}}}

    row = next(row for row in modules.crab.evaluate_document(tima._checklist_input(modules, parsed), "rab.pdf") if row["kriteria_kode"] == "III.L.1")

    assert row["status"] == "TIDAK"
    assert "17 digit" in row["alasan"] and "kurang dari 18 digit" in row["alasan"]
    assert "NIP harus berisi 18 digit" in row["feedback"]

KRO_IDENTITY = {"kro": "Layanan Dukungan Manajemen Internal"}


def _identity_row(code: str, metadata_changes: dict, rule=None) -> dict:
    """Baris ``code`` dari ``checklist_rab`` Tim A yang asli untuk RAB contoh; ``rule`` (bawaan: aturan identitas aplikasi)."""
    modules = tima._load()
    rab = json.loads((EXAMPLES / "rab.example.json").read_text(encoding="utf-8"))
    rab["metadata"] = {**rab["metadata"], **metadata_changes}
    rows = modules.crab.evaluate_document(rab, "rab.pdf")
    rows = (rule or tima.require_identity_fields)(rows, rab, modules.crab)
    return next(row for row in rows if row["kriteria_kode"] == code)


@pytest.mark.parametrize(("code", "identity"), [("III.F.1", KRO_IDENTITY), ("III.G.1", {})])
def test_a_kro_or_ro_in_the_rab_identity_meets_its_item(code, identity):
    assert _identity_row(code, identity)["status"] == "LOLOS"


TABLE_ONLY = {
    "III.F.1": ({"kro": None, "kode_kegiatan": "4489", "kode_kro": "EBD", "kro_tabel": "4489.EBD Layanan Dukungan Manajemen Internal"},
                "Klasifikasi Rincian Output tidak dicantumkan di bagian identitas RAB; KRO 4489.EBD Layanan Dukungan Manajemen Internal "
                "hanya tercantum di tabel anggaran.", "Tambahkan informasi Klasifikasi Rincian Output yang dipilih sesuai dengan dokumen KRO"),
    "III.G.1": ({"ro": None, "kode_ro": "955", "kode_ro_lengkap": "4489.EBD.955", "ro_tabel": "4489.EBD.955 Layanan Manajemen Keuangan"},
                "Rincian Output tidak dicantumkan di bagian identitas RAB; RO 4489.EBD.955 Layanan Manajemen Keuangan "
                "hanya tercantum di tabel anggaran.", "Tambahkan informasi Rincian Output yang berupa barang atau jasa riil"),
}


@pytest.mark.parametrize("code", sorted(TABLE_ONLY))
def test_a_kro_or_ro_only_in_the_budget_table_does_not_meet_its_item(code):
    table, alasan, saran = TABLE_ONLY[code]
    assert _identity_row(code, table, rule=lambda rows, rab, crab: rows)["status"] == "LOLOS"  # checklist_rab sendiri menerima kode tabel

    item = tima.format_item(_identity_row(code, table))

    assert item["status"] == tima._STATUS["TIDAK"]
    assert item["alasan"] == alasan
    assert item["saran"].startswith(saran)  # teks baku checklist
    assert item["bukti"] == []  # kode dari tabel bukan bukti informasi di identitas


@pytest.mark.parametrize(("code", "missing"), [
    ("III.F.1", {"kro": "", "kode_kro": None, "kro_tabel": None}),
    ("III.G.1", {"ro": "", "kode_ro": None, "kode_ro_lengkap": None, "ro_tabel": None}),
])
def test_a_rab_without_any_kro_or_ro_keeps_the_reason_of_tim_a(code, missing):
    row = _identity_row(code, missing)
    assert row["status"] == "TIDAK" and "tabel anggaran" not in row["alasan"]


@pytest.mark.parametrize(("code", "table", "named"), [
    ("III.G.1", {"ro": "  ", "kode_ro": "955", "kode_ro_lengkap": "4489.EBD.955", "ro_tabel": None}, "RO 4489.EBD.955 hanya tercantum"),
    ("III.F.1", {"kro": " ", "kode_kegiatan": "4489", "kode_kro": "EBD", "kro_tabel": None}, "KRO 4489.EBD hanya tercantum"),
    ("III.F.1", {"kro": None, "kode_kegiatan": None, "kode_kro": "EBD", "kro_tabel": None}, "KRO EBD hanya tercantum"),
])
def test_a_code_only_in_the_table_without_its_name_is_named_by_its_code(code, table, named):
    row = _identity_row(code, table)
    assert row["status"] == "TIDAK" and named in row["alasan"]


def test_only_passing_kro_and_ro_rows_are_touched_by_the_identity_rule():
    rows = [{"kriteria_kode": "III.E.1", "status": "LOLOS"}, {"kriteria_kode": "III.H.1", "status": "LOLOS"},
            {"kriteria_kode": "III.F.1", "status": "MANUAL"}, {"kriteria_kode": "III.G.1", "status": "TIDAK"}]
    assert tima.require_identity_fields([dict(row) for row in rows], {"metadata": {}}, SimpleNamespace()) == rows


def test_without_the_rules_of_tim_a_the_advice_still_asks_for_the_field_in_the_identity():
    [row] = tima.require_identity_fields([{"kriteria_kode": "III.F.1", "status": "LOLOS"}], {"metadata": {}}, SimpleNamespace())
    assert row["feedback"] == "Tambahkan informasi Klasifikasi Rincian Output pada bagian identitas RAB."


def test_the_rab_rule_rows_go_through_the_identity_rule(tmp_path, monkeypatch):
    seen = []
    crab = SimpleNamespace(_KURS={}, evaluate_document=lambda document, name: [{"kriteria_kode": "III.G.1", "status": "LOLOS"}])
    fake = SimpleNamespace(rab=SimpleNamespace(parse_rab=lambda path, detect_sig: {"metadata": {"kode_ro": "955"}}, compact_rab=lambda result: {}),
                           crab=crab, refine=tima._load().refine)
    monkeypatch.setattr(tima, "require_identity_fields", lambda rows, result, module: seen.append(result) or [{"kriteria_kode": "III.G.1", "status": "TIDAK"}])

    _, rows = tima._extract_rab(fake, str(tmp_path / "rab.pdf"), [])

    assert [result["metadata"] for result in seen] == [{"kode_ro": "955"}] and rows == [{"kriteria_kode": "III.G.1", "status": "TIDAK"}]


def test_the_exchange_rate_of_the_rab_checklist_is_fetched_again_for_every_rab(tmp_path):
    """``checklist_rab`` menyimpan kurs USD/IDR sekali per proses; worker yang hidup lama harus mengambilnya lagi per RAB."""
    seen = []
    crab = SimpleNamespace(_KURS={"data": {"nilai": 15000.0, "waktu": "kemarin"}})
    crab.evaluate_document = lambda document, name: seen.append(dict(crab._KURS)) or [{"kriteria_kode": "III.A.1", "status": "LOLOS"}]
    fake = SimpleNamespace(rab=SimpleNamespace(parse_rab=lambda path, detect_sig: {"metadata": {}}, compact_rab=lambda result: {}), crab=crab,
                           refine=tima._load().refine)

    for _ in range(2):
        crab._KURS["data"] = None  # kegagalan jaringan sebelumnya
        result, rows = tima._extract_rab(fake, str(tmp_path / "rab.pdf"), [])
        assert rows == [{"kriteria_kode": "III.A.1", "status": "LOLOS"}]

    assert seen == [{}, {}]
    assert isinstance(tima._load().crab._KURS, dict)  # nama simpanan kurs di checklist_rab Tim A masih sama
    tima.fresh_exchange_rate(SimpleNamespace())  # versi tanpa simpanan kurs: tidak apa-apa


def test_a_real_pdf_is_extracted_into_the_contract_and_gets_a_rule_check():
    result = tima.extract_documents(str(TOR_PDF), str(TOR_PDF))  # PDF yang sama dipakai sebagai RAB: RAB-nya tidak akan terbaca

    extraction = parse_extraction(result)  # bentuk keluaran sesuai kontrak v2.0
    titles = [section.title for section in extraction.tor.sections]
    assert any("Latar Belakang" in title for title in titles) and any("Biaya" in title for title in titles)
    assert any("Rp. 437.750.000" in section.text for section in extraction.tor.sections)
    items = {item.item_code: item for item in extraction.format_check.items}
    assert items["I.F.1"].status == SESUAI  # blok identitas "Kegiatan : ..." terbaca
    assert items["I.F.1"].alasan == "Informasi ini ditemukan di TOR."
    assert [entry["bagian"] for entry in items["I.F.1"].bukti] == ["Kegiatan"]  # label isian, bukan $.fields.I.F
    assert not any(code.startswith("I.M") for code in items)  # butir LLM bukan bagian Lapis A
    assert result["extraction_path"] == "team1" and result["schema_version"] == "2.0"
    assert result["identitas"]["rincian_output"] == "Konferensi Pers Bulanan"  # identitas RO menurut TOR
    assert dict(extraction.identity.values)["rincian_output"] == "Konferensi Pers Bulanan"
    assert [page["halaman"] for page in result["tor_halaman"]][0] == 1  # teks per halaman dari blok ekstraktor
    assert extraction.tor.page_of("Rp. 437.750.000") is not None  # kutipan bukti bisa ditemukan halamannya
    assert tima.pdf_page_texts(str(TOR_PDF))[1].strip()  # teks asli halaman dari lapisan teks PDF
    assert result["rab_halaman"][0]["halaman"] == 1  # teks per halaman PDF yang dibaca sebagai RAB
    assert items["I.F.1"].bukti and "halaman" not in items["I.F.1"].bukti[0]  # halaman TOR dicari aplikasi, bukan Tim A
    # bahan Tim A I.M-I.R: pesan user persis tor_rab_checklist (tanpa baris "Rincian Output:" tambahan ekstraktor)
    material = extraction.tor.tim_a
    unit_m = material.unit_for(["I.M.1"])
    assert unit_m.codes == ("I.M.2", "I.M.3", "I.M.1")
    assert "\n\nBagian: Latar Belakang\nKementerian perlu menyampaikan" in unit_m.message
    assert "Bagian: Strategi Pencapaian Keluaran\nTahapan dan Waktu Pelaksanaan\n| Kegiatan" in material.unit_for(["I.O.1"]).message
    assert not material.unit_for(["I.Q"]).message.endswith("RAB tidak dilampirkan)")  # blok RAB ditambahkan saat menilai
    assert material.tor_cost == 437750000 and material.field("I.M.2").judged


def _nip_row(nip: str) -> dict:
    """Baris I.T.1 dari ``checklist_tor`` Tim A yang asli, lalu aturan NIP 18 digit dari aturan gabungan Tim A."""
    fields = {"fields": {"I.T": {"label": "NIP", "present": True, "label_found": True, "value": nip}}}
    modules = tima._load()
    rows = tima.require_standard_nip(modules.ctor.evaluate_document(fields, "tor.pdf"), fields, modules.trc)
    return next(row for row in rows if row["kriteria_kode"] == "I.T.1")


@pytest.mark.parametrize("nip", ["199205042015121654", "Masked", "199205042015121654; Masked"])
def test_an_18_digit_or_masked_nip_meets_i_t_1(nip):
    assert _nip_row(nip)["status"] == "LOLOS"


@pytest.mark.parametrize(("nip", "bad"), [
    ("19920504201512165", "19920504201512165 (17 digit)"),
    ("1992050420151216540", "1992050420151216540 (19 digit)"),
    ("199205042015121654; 19920504 201512 1 65", "19920504 201512 1 65 (17 digit)"),
])
def test_a_nip_that_is_not_18_digits_does_not_meet_i_t_1_with_the_words_of_tim_a(nip, bad):
    row = _nip_row(nip)

    assert row["status"] == "TIDAK"
    assert row["alasan"] == f"Label NIP ditemukan, tetapi NIP tidak standar: {bad}. NIP harus 18 digit."
    assert row["feedback"] == "Periksa dan perbaiki NIP penanggung jawab agar berjumlah 18 digit."


def test_the_nip_rule_leaves_other_rows_and_a_missing_nip_alone():
    fields = {"fields": {"I.T": {"label": "NIP", "present": False, "label_found": False, "value": ""}}}
    modules = tima._load()
    rows = modules.ctor.evaluate_document(fields, "tor.pdf")

    assert tima.require_standard_nip([dict(row) for row in rows], fields, modules.trc) == rows
    bad = {"fields": {"I.T": {"label": "NIP", "present": True, "label_found": True, "value": "123"}}}
    other = [{"kriteria_kode": "I.A.1", "status": "LOLOS"}, {"kriteria_kode": "I.T.1", "status": "TIDAK", "alasan": "x"}]
    assert tima.require_standard_nip([dict(row) for row in other], bad, modules.trc) == other


def test_the_extractor_keeps_the_18_digits_of_a_nip_followed_by_a_page_number():
    assert tima._load().tor.nip_value("NIP. 199205042015121654 15") == "199205042015121654"


def test_the_tor_rule_rows_go_through_the_nip_rule(monkeypatch):
    seen = []

    def spy(rows, fields, trc):
        seen.append((fields, trc))
        return [dict(row, status="TIDAK") if row["kriteria_kode"] == "I.T.1" else row for row in rows]

    monkeypatch.setattr(tima, "require_standard_nip", spy)
    items = {item.item_code: item for item in parse_extraction(tima.extract_documents(str(TOR_PDF), str(TOR_PDF))).format_check.items}

    assert seen and "I.T" in seen[0][0]["fields"] and seen[0][1] is tima._load().trc
    assert items["I.T.1"].status != SESUAI and items["I.A.1"].status == SESUAI


def test_the_tor_rule_rows_go_through_the_label_rule(monkeypatch):
    seen = []

    def spy(rows, fields):
        seen.append(fields)
        return [dict(row, status="TIDAK") if row["kriteria_kode"] == "I.S.1" else row for row in rows]

    monkeypatch.setattr(tima, "require_labels", spy)
    items = {item.item_code: item for item in parse_extraction(tima.extract_documents(str(TOR_PDF), str(TOR_PDF))).format_check.items}

    assert seen and "I.S.2" in seen[0]["fields"]
    assert items["I.S.1"].status != SESUAI and items["I.A.1"].status == SESUAI


def test_a_read_rab_brings_its_page_texts_for_the_evidence_pages(monkeypatch):
    rab = {"parser_version": "1.19", "metadata": {}, "struktur": []}
    pages = [{"halaman": 1, "teks": "Kementerian/Lembaga : Kementerian Komunikasi dan Digital"}]
    seen = []
    monkeypatch.setattr(tima, "_extract_rab", lambda loaded, path, warnings: (rab, None))
    monkeypatch.setattr(tima, "rab_page_texts", lambda path: seen.append(path) or pages)

    result = tima.extract_documents(str(TOR_PDF), "rab.pdf")

    assert seen == ["rab.pdf"] and result["rab_halaman"] == pages
    assert parse_extraction(result).rab.page_of("Kementerian Komunikasi dan Digital") == 1


def test_one_document_failing_does_not_fail_the_other(tmp_path):
    broken = tmp_path / "rusak.pdf"
    broken.write_bytes(b"bukan pdf")

    result = tima.extract_documents(str(TOR_PDF), str(broken))

    assert result["tor"] and result["rab"] is None
    assert any(warning.startswith("RAB gagal diekstrak") for warning in result["warnings"])
    assert result["format_check"] is not None  # pemeriksaan TOR tetap ada


def tor_with_figure(path: Path) -> Path:
    image = Image.new("RGB", (780, 210), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=26)
    for x, title in ((30, "PERSIAPAN"), (285, "PELATIHAN"), (540, "EVALUASI")):
        draw.rounded_rectangle((x, 58, x + 205, 152), radius=12, fill="#dbe7d9", outline="#1d442c", width=4)
        draw.text((x + 17, 90), title, fill="black", font=font)
    for x in (235, 490):
        draw.line((x + 2, 105, x + 44, 105), fill="black", width=4)
        draw.polygon(((x + 44, 99), (x + 44, 111), (x + 49, 105)), fill="black")

    with pdfium.PdfDocument(TOR_PDF) as pdf, closing(pdfium.PdfBitmap.from_pil(image)) as bitmap:
        page = pdf[0]
        figure = pdfium.PdfImage.new(pdf)
        figure.set_bitmap(bitmap)
        figure.set_matrix(pdfium.PdfMatrix().scale(374, 101).translate(52, 48))
        page.insert_obj(figure)
        page.gen_content()
        pdf.save(path)
    return path


@pytest.mark.parametrize("available", [True, False])
def test_vlm_figure_reaches_tor_sections_and_an_unavailable_endpoint_keeps_native_text(tmp_path, monkeypatch, available):
    path = tor_with_figure(tmp_path / "tor-bergambar.pdf")
    endpoint = "https://vlm.example.test/v1/chat/completions"
    monkeypatch.setattr(tima.settings, "VLM_ENDPOINT_URL", endpoint)
    monkeypatch.setattr(tima.settings, "VLM_MODEL_ID", "Qwen3VL")
    requests = []

    def respond(request):
        requests.append(request)
        if not available:
            raise httpx.ConnectError("server offline", request=request)
        return httpx.Response(200, json={"choices": [{"message": {"content":
            "JENIS: bagan alur\nTEKS: PERSIAPAN | PELATIHAN | EVALUASI\n"
            "DESKRIPSI: Diagram menampilkan tiga tahapan simulasi."}}]})

    client = httpx.Client
    monkeypatch.setattr(tima.httpx, "Client", lambda **kwargs: client(transport=httpx.MockTransport(respond), **kwargs))

    result = extract(str(path), str(TOR_PDF))

    assert len(requests) == 1 and str(requests[0].url) == endpoint
    payload = json.loads(requests[0].content)
    image, prompt = payload["messages"][0]["content"]
    assert payload["model"] == "Qwen3VL" and image["image_url"]["url"].startswith("data:image/png;base64,")
    assert prompt["type"] == "text" and "DESKRIPSI" in prompt["text"]
    contexts = "\n".join(section["context"] for section in result["tor"])
    assert "Rp. 437.750.000" in contexts
    if available:
        assert "Diagram menampilkan tiga tahapan simulasi." in contexts
        assert parse_extraction(result).tor.page_of("Diagram menampilkan tiga tahapan simulasi.") == 1
    else:
        assert any("VLM tidak berhasil mendeskripsikan 1 gambar" in warning for warning in result["warnings"])


def test_both_documents_failing_raises(tmp_path):
    broken = tmp_path / "rusak.pdf"
    broken.write_bytes(b"bukan pdf")

    with pytest.raises(tima.ExtractionFailed, match="TOR gagal diekstrak"):
        tima.extract_documents(str(broken), str(broken))


def test_the_sft_endpoint_of_tim_a_is_never_configured():
    tima._load()

    assert tima._loaded.ctor.SFT_ENDPOINT_URL is None  # butir I.M-I.R hanya dinilai LLM aplikasi
