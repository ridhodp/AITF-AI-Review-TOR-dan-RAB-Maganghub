"""Identitas RO untuk prompt LLM Tim B: dari Master RO, volume RAB, dan yang tertulis di TOR."""
import pytest

from app.services.review.documents import ExtractionFormatError, TorIdentity, parse_extraction, parse_identity, parse_rab
from app.services.review.identity import identity_block

SNAPSHOT = {"program_code": "059.WA", "program_name": "Program Dukungan Manajemen", "activity_code": "4492",
            "activity_name": "Pengelolaan BMN", "kro_code": "EBD", "kro_name": None, "ro_code": "001", "ro_name": " Layanan BMN "}


def rab(volume=4, unit="Dokumen"):
    return parse_rab({"parser_version": "1.0", "metadata": {"volume": volume, "satuan_ukur": unit}, "struktur": [], "peringatan": []})


def test_the_block_names_the_master_ro_the_rab_volume_and_what_the_tor_says():
    from_tor = TorIdentity((("kegiatan", "Pengelolaan Barang Milik Negara"), ("rincian_output", "Layanan BMN Pusat")))

    assert identity_block(SNAPSHOT, rab(), from_tor).splitlines() == [
        "IDENTITAS RO (Master RO)",
        "Program: 059.WA Program Dukungan Manajemen",
        "Kegiatan: 4492 Pengelolaan BMN",
        "KRO: EBD",  # nama kosong: kode saja
        "Rincian Output: 001 Layanan BMN",
        "Volume Rincian Output (RAB): 4 Dokumen",
        "IDENTITAS MENURUT TOR",
        "Kegiatan: Pengelolaan Barang Milik Negara",
        "Rincian Output: Layanan BMN Pusat",
    ]


def test_missing_values_say_not_found_and_the_tor_part_is_left_out_when_empty():
    block = identity_block(None, None, None)

    assert block.splitlines() == [
        "IDENTITAS RO (Master RO)", "Program: (tidak ditemukan)", "Kegiatan: (tidak ditemukan)", "KRO: (tidak ditemukan)",
        "Rincian Output: (tidak ditemukan)", "Volume Rincian Output (RAB): (tidak ditemukan)",
    ]
    assert identity_block({}, None, TorIdentity()) == block


def test_the_identity_of_an_extraction_is_read_and_cleaned():
    identity = parse_identity({"rincian_output": "  Layanan\n BMN  ", "volume": 12, "satuan": "", "program": True,
                               "kegiatan": None, "lain": "abaikan", "klasifikasi_rincian_output": "x" * 400})

    assert identity.values == (("klasifikasi_rincian_output", "x" * 300), ("rincian_output", "Layanan BMN"), ("volume", "12"))
    assert parse_identity(None) is None
    assert parse_identity({"satuan": "  ", "lain": "x"}) is None
    with pytest.raises(ExtractionFormatError, match="identitas harus berupa objek"):
        parse_identity(["bukan objek"])


def test_the_identity_is_optional_in_the_extraction_contract():
    base = {"schema_version": "2.0", "tor": [{"section_title": "Latar Belakang", "context": "isi"}], "rab": None,
            "format_check": None, "extraction_path": "team1", "warnings": []}

    assert parse_extraction(base).identity is None
    assert parse_extraction({**base, "identitas": {"rincian_output": "Layanan BMN"}}).identity.values == (("rincian_output", "Layanan BMN"),)
