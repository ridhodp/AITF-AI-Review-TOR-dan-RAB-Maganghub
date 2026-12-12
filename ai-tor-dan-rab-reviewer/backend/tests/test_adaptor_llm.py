"""Adaptor output retrieval -> request LLM."""
from __future__ import annotations

import pytest

from app.services.retrieval.adaptor_llm import build_request, load_registry, split_evidence


def _entry(query_id: str, judul: str, text: str, top_k: list | None = None) -> dict:
    chunk = {"id": "900#1", "text": f"{judul}\n{text}", **({"top_k": top_k} if top_k is not None else {})}
    return {"query_id": query_id, "section": {"judul": judul}, "chunk_tor": [chunk]}


def _hit(chunk_id: str, skor: float, dokumen: str | None = None) -> dict:
    return {"id": chunk_id, "skor": skor, "peringkat_dense": 1, "peringkat_bm25": None, "skor_dense": skor,
            "dokumen": dokumen or f"Dok {chunk_id}", "bagian": "Bab", "halaman": [2, 3], "text": "x" * 900}


def _rujukan(chunk_id: str) -> dict:
    """Item slot rujukan dari retrieval_engine.gabung_rujukan: tanpa peringkat dense maupun BM25."""
    return {"id": chunk_id, "skor": 0.3, "peringkat_dense": None, "peringkat_bm25": None, "skor_dense": 0.3,
            "dokumen": "Pendukung PKPN", "bagian": "PN 7", "halaman": "203-204", "text": "pn"}


def test_tabel_menjadi_evidence_tersendiri():
    parts = split_evidence("Jadwal", "Jadwal\nPembuka\n[table]\n| Kegiatan | Bulan |\n| --- | --- |\n| Rapat | 1 |\n[/table]")
    assert parts == [
        {"bagian": "Jadwal", "jenis": "teks", "teks": "Pembuka"},
        {"bagian": "Jadwal", "jenis": "tabel", "teks": "Kegiatan: Rapat; Bulan: 1"},
    ]


def test_request_memisahkan_anak_dan_memangkas_acuan():
    hits = [_hit("a", 0.2), _hit("b", 0.9), _hit("c", 0.5), _hit("d", 0.4)]
    s1 = {
        "II.A.1": {"tor": "T1", "hasil_per_chunk_tor": [_entry("II.A.1-klasifikasi", "Latar Belakang", "isi", hits)]},
        "II.B.1": {"tor": "T1", "hasil_per_chunk_tor": [_entry("II.B.1-WHO", "Penerima Manfaat", "pemda")]},
    }
    s2 = {"tor": "T1", "screening2": {"dicek": {"K1": {"hasil_per_chunk_tor": [_entry("K1-X", "Latar Belakang", "isi")]}}}}

    req = build_request(load_registry(), s1=s1, s2=s2)

    items = {item["kode"]: item for item in req["screening_1"]}
    assert [a["dokumen"] for a in items["II.A.1"]["acuan"]] == ["Dok b", "Dok c", "Dok d", "Dok a"]
    assert items["II.A.1"]["acuan"][0]["halaman"] == "2-3"
    assert len(items["II.A.1"]["acuan"][0]["teks"]) == 450
    assert [e["teks"] for e in items["II.B.1-WHO"]["evidence"]] == ["pemda"]
    assert items["II.B.1-WHAT"]["evidence"] == []
    assert "sumber" not in items["II.A.1"]
    assert req["screening_2"]["kode"] == "S2"
    assert [e["teks"] for e in req["screening_2"]["evidence"]] == ["isi"]


def test_retrieval_gagal_tidak_diteruskan_sebagai_bukti_kosong():
    s1 = {"II.A.1": {"tor": "T1", "error": "koleksi tidak ada"}}
    with pytest.raises(ValueError, match="II.A.1: koleksi tidak ada"):
        build_request(load_registry(), s1=s1)


def test_hasil_dari_tor_berbeda_ditolak():
    with pytest.raises(ValueError, match="TOR berbeda"):
        build_request(load_registry(), s1={"II.B.2": {"tor": "A"}}, s2={"tor": "B", "screening2": {"dicek": {}}})


def _acuan_ii_a_1(*chunks):
    s1 = {"II.A.1": {"tor": "T1", "hasil_per_chunk_tor": [_entry("II.A.1-klasifikasi", "Gambaran Umum", "isi", top)
                                                          for top in chunks]}}
    (item,) = [i for i in build_request(load_registry(), s1=s1)["screening_1"] if i["kode"] == "II.A.1"]
    return item["acuan"]


def test_acuan_ii_a_1_empat_narasi_dan_satu_rujukan_di_akhir():
    acuan = _acuan_ii_a_1([_hit("a", 0.9), _hit("b", 0.8), _hit("c", 0.7), _hit("d", 0.6), _rujukan("p")],
                          [_hit("e", 0.95), _hit("a", 0.5), _hit("f", 0.4), _hit("g", 0.3), _rujukan("p")])

    assert [a["dokumen"] for a in acuan] == ["Dok e", "Dok a", "Dok b", "Dok c", "Pendukung PKPN"]
    assert acuan[-1]["halaman"] == "203-204"


def test_acuan_ii_a_1_tanpa_rujukan_lima_narasi_maks_tiga_per_dokumen():
    acuan = _acuan_ii_a_1([_hit(f"a{i}", 0.9 - i / 100, "Renstra") for i in range(5)] + [_hit("b", 0.5), _hit("c", 0.4)])

    assert [a["dokumen"] for a in acuan] == ["Renstra"] * 3 + ["Dok b", "Dok c"]
