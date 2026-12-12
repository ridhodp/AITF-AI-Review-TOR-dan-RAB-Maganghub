"""Nomor butir SBM lokal (``a``, ``1``) dilengkapi dengan nomor induknya untuk kolom No SBM IV.C."""
import json

import pytest

from app.services.reference_tables import sbm_numbers
from app.services.reference_tables.builtin import RULES_DIR


@pytest.mark.parametrize(("parent", "number", "expected"), [
    ("31.1", "a", "31.1.a"), ("28.1", "1", "28.1.1"), ("11.3.9", "b.", "11.3.9.b"), ("9.1", "2)", "9.1.2"),
    ("31.1.a", "1", "31.1.a.1"), ("28", "12", "28.12"),
    ("25.1", "25.1.12", "25.1.12"),   # sudah lengkap
    ("31", "32.1", "32.1"),           # bernomor sendiri walau salah letak
    ("", "9", "9"),                   # butir teratas
    ("A", "1", "1"),                  # di bawah lampiran berhuruf
    ("9.1", "ab", "ab"), ("9.1", "", ""),
])
def test_a_short_number_gets_its_numbered_parent(parent, number, expected):
    assert sbm_numbers.full_number(parent, number) == expected


def test_numbers_are_completed_down_the_tree_and_table_row_codes_are_kept():
    data = {"lampiran": [{"no": "A", "sub_bagian": [{"no": "31", "sub_bagian": [{"no": "31.1", "sub_bagian": [
        {"no": "a", "judul": "Menteri", "rincian": [{"kode": "1", "provinsi": "ACEH", "besaran": 1}],
         "sub_bagian": [{"no": "1", "besaran": 2}]},
        {"no": "b", "judul": "Eselon I"}]}]}]}]}

    assert sbm_numbers.with_full_numbers(data) == 3
    menteri = data["lampiran"][0]["sub_bagian"][0]["sub_bagian"][0]["sub_bagian"][0]
    assert menteri["no"] == "31.1.a" and menteri["sub_bagian"][0]["no"] == "31.1.a.1"
    assert menteri["rincian"][0] == {"kode": "1", "provinsi": "ACEH", "besaran": 1}
    assert data["lampiran"][0]["sub_bagian"][0]["sub_bagian"][0]["sub_bagian"][1]["no"] == "31.1.b"


def test_the_copy_is_made_once_per_content_and_the_source_is_untouched(tmp_path):
    source = tmp_path / "sbm.json"
    source.write_text(json.dumps({"lampiran": [{"no": "9", "sub_bagian": [{"no": "9.1", "sub_bagian": [{"no": "b"}]}]}]}))
    before = source.read_bytes()

    copy = sbm_numbers.numbered_copy(source, tmp_path / "cache")

    assert copy != source and copy.parent == tmp_path / "cache" and source.read_bytes() == before
    assert json.loads(copy.read_text())["lampiran"][0]["sub_bagian"][0]["sub_bagian"][0]["no"] == "9.1.b"
    copy.write_text("dipakai ulang")
    assert sbm_numbers.numbered_copy(source, tmp_path / "cache") == copy and copy.read_text() == "dipakai ulang"
    source.write_text(json.dumps({"lampiran": [{"no": "9", "sub_bagian": [{"no": "c"}]}]}))
    assert sbm_numbers.numbered_copy(source, tmp_path / "cache") != copy  # isi berganti -> salinan baru


def test_a_table_that_is_already_fully_numbered_is_used_as_it_is(tmp_path):
    source = tmp_path / "sbm.json"
    source.write_text(json.dumps({"lampiran": [{"no": "A", "sub_bagian": [{"no": "1", "sub_bagian": [{"no": "1.1"}]}]}]}))

    assert sbm_numbers.numbered_copy(source, tmp_path / "cache") == source
    assert not (tmp_path / "cache").exists()


def test_sbm_2026_gets_full_numbers_and_sbm_2027_is_already_complete():
    sbm_2026 = json.loads((RULES_DIR / "sbm_2026.json").read_text(encoding="utf-8-sig"))
    sbm_2027 = json.loads((RULES_DIR / "sbm_2027.json").read_text(encoding="utf-8-sig"))

    assert sbm_numbers.with_full_numbers(sbm_2026) > 100   # PMK 32/2025 menomori butir secara lokal
    assert sbm_numbers.with_full_numbers(sbm_2027) == 0    # KMK 296/2026 sudah mencetak nomor lengkap
