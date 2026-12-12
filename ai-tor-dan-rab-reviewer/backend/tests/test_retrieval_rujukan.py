"""Retrieval Screening 1 versi recode: jalur rujukan II.A.1, batas per dokumen, dan skema 4 narasi + 1 rujukan.

Tanpa Qdrant sungguhan (in-memory) dan tanpa model embedding. TOR contoh disalin dari recode/kaggle_ablasi/tor_2;
``query_ii_a_1.json`` = teks query II.A.1 di hasil ablasi recode (format training).
"""
import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services.retrieval.chunking import build_tor_nodes, load_tor_blocks
from app.services.retrieval.config import CHECKLISTS_SCREENING1, SCREENING1, SCREENING2, Config
from app.services.retrieval.retrieval_engine import (
    RUJUKAN_SLOT,
    batasi_per_dokumen,
    build_plan,
    find_sections_judul,
    gabung_rujukan,
    run_acuan_search,
    with_cover,
)
from app.services.retrieval.rujukan_tor import cari_rujukan, item_rujukan, kalimat_dari, rujukan_kebijakan

FIXTURES = Path(__file__).parent / "fixtures" / "retrieval"


def _rows(name):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"), strict=False)


def _sections(rows):
    return [(r.get("section_title") or "", r.get("context") or "") for r in rows]


# --- deteksi rujukan -------------------------------------------------------------------------------------------------

def test_asta_cita_di_tor_test_dipetakan_ke_pn_7():
    found = rujukan_kebijakan(_sections(_rows("tor_test")))

    assert [(r["jenis"], r["pn"], r["section"]) for r in found] == [("asta_cita", 7, "Gambaran Umum")]
    assert "Asta Cita ke-7" in found[0]["kutipan"]


def test_singkatan_nomor_tidak_memotong_kalimat():
    teks = "Kegiatan ini melaksanakan Inpres No. 9 Tahun 2025 tentang percepatan transformasi digital pemerintah."

    assert kalimat_dari(teks) == [teks]
    (r,) = rujukan_kebijakan([("Gambaran Umum", teks)])
    assert (r["jenis"], r["regulasi_id"], r["kutipan"]) == ("direktif", "inpres:9:2025", teks)


def test_pernyataan_di_bawah_subjudul_dasar_hukum_diabaikan():
    teks = "Pembuka latar belakang kegiatan.\n## a. Dasar Hukum\nPeraturan Presiden Nomor 174 Tahun 2024 tentang Kementerian.\n"
    assert rujukan_kebijakan([("Latar Belakang", teks)]) == []

    # TOR AAG-001: Perpres 174/2024 hanya ada di Dasar Hukum; Perpres 59/2022 di Gambaran Umum tetap terdeteksi.
    found = rujukan_kebijakan(_sections(_rows("aag_001")))
    direktif = [r["regulasi_id"] for r in found if r["jenis"] == "direktif"]
    assert direktif == ["perpres:59:2022"]
    assert {r["jenis"] for r in found} == {"direktif", "tanpa_nomor"}


def test_alias_jenis_tidak_cocok_di_tengah_kata():
    assert [r["regulasi_id"] for r in cari_rujukan("UU 14/2008 dan PP 5/2024")] == ["uu:14:2008", "pp:5:2024"]
    assert cari_rujukan("kode SUPP 5/2024 dan RUU 14/2008") == []


def test_aturan_item_rujukan_satu_untuk_engine_references_dan_adaptor():
    from app.services.retrieval import adaptor_llm
    from app.services.review import references

    contoh = [({"peringkat_dense": None, "peringkat_bm25": None}, True),
              ({"peringkat_dense": 3, "peringkat_bm25": None}, False),
              ({"peringkat_dense": None, "peringkat_bm25": 2}, False),  # hasil BM25 saja = narasi
              ({}, False)]                                              # tanpa kunci peringkat = narasi
    for item, rujukan in contoh:
        assert item_rujukan(item) is adaptor_llm._slot_rujukan(item) is references._rujukan(item) is rujukan
    assert adaptor_llm.RUJUKAN_TOP == references.RUJUKAN_SLOT == RUJUKAN_SLOT


# --- rencana query II.A.1 --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["tor_test", "aag_001"])
def test_ii_a_1_memakai_gambaran_umum_dari_baris_asli(name):
    rows = _rows(name)
    expected = json.loads((FIXTURES / "query_ii_a_1.json").read_text(encoding="utf-8"))[name]
    cfg = replace(SCREENING1["cfg"], tor_file=name)
    blocks = load_tor_blocks(name, rows)
    nodes = build_tor_nodes(blocks, cfg)
    find_fn = with_cover(lambda q: find_sections_judul(nodes, q), nodes)

    (plan,) = build_plan({"II.A.1": CHECKLISTS_SCREENING1["II.A.1"]}, cfg, blocks, find_fn, rows=rows)

    assert plan["section_title"] == expected["judul"] == "Latar Belakang > Gambaran Umum"
    assert [c["teks"] for c in plan["query_chunks"]] == expected["query_chunks"]


def test_tanpa_urut_kata_kunci_rencana_tetap_seperti_sebelumnya():
    rows = _rows("tor_test")
    checklist = {**CHECKLISTS_SCREENING1["II.A.1"], "urut_kata_kunci": False}
    cfg = replace(SCREENING1["cfg"], tor_file="t")
    blocks = load_tor_blocks("t", rows)
    nodes = build_tor_nodes(blocks, cfg)

    (plan,) = build_plan({"II.A.1": checklist}, cfg, blocks, with_cover(lambda q: find_sections_judul(nodes, q), nodes))

    assert plan["section_title"] == "Latar Belakang"


# --- gabung_rujukan --------------------------------------------------------------------------------------------------

def _narasi(n, doc="Renstra"):
    return [{"peringkat": i, "skor": 1 - i / 10, "peringkat_dense": i, "peringkat_bm25": None, "skor_dense": 1 - i / 10,
             "id": f"n{i}", "dokumen": doc, "bagian": "", "halaman": 1, "pasal": None, "kategori": "renstra", "text": "x"}
            for i in range(1, n + 1)]


def _acuan(i, skor=0.5):
    return {"id": i, "dokumen": "PKPN", "kategori": "pkpn", "bagian": "PN 7", "halaman": "203-204", "text": "pn",
            "metode": "persis_pn+dense", "skor": skor, "skor_dense": skor}


def test_ada_rujukan_menjadi_empat_narasi_dan_satu_rujukan_di_slot_terakhir():
    out = gabung_rujukan(_narasi(5), [{"acuan": [_acuan("p1"), _acuan("p2")]}], 5)

    assert [k["id"] for k in out] == ["n1", "n2", "n3", "n4", "p1"]
    assert out[-1]["peringkat_dense"] is None and out[-1]["peringkat_bm25"] is None
    assert set(out[-1]) == set(out[0])  # format item sama dengan narasi (kontrak training)
    assert RUJUKAN_SLOT == 1


def test_tanpa_rujukan_lima_narasi():
    assert [k["id"] for k in gabung_rujukan(_narasi(5), [], 5)] == ["n1", "n2", "n3", "n4", "n5"]
    assert [k["id"] for k in gabung_rujukan(_narasi(5), [{"acuan": []}], 5)] == ["n1", "n2", "n3", "n4", "n5"]


def test_rujukan_yang_sudah_ada_di_narasi_tidak_digandakan():
    out = gabung_rujukan(_narasi(5), [{"acuan": [_acuan("n2"), _acuan("p1")]}], 5)

    assert [k["id"] for k in out] == ["n1", "n2", "n3", "n4", "p1"]
    assert len({k["id"] for k in out}) == len(out)
    # rujukan = narasi ke-5: pindah ke slot rujukan, tidak muncul dua kali
    out = gabung_rujukan(_narasi(5), [{"acuan": [_acuan("n5")]}], 5)
    assert [k["id"] for k in out] == ["n1", "n2", "n3", "n4", "n5"] and out[-1]["peringkat_dense"] is None


# --- batas per dokumen -----------------------------------------------------------------------------------------------

def test_batasi_per_dokumen_maks_tiga_dan_isi_sisa():
    items = [{"id": i, "dokumen": d} for i, d in enumerate("AAAAABBC")]

    assert [x["dokumen"] for x in batasi_per_dokumen(items, 3)] == list("AAABBC")
    assert [x["dokumen"] for x in batasi_per_dokumen(items, 3, isi_sisa=True)] == list("AAABBCAA")
    assert batasi_per_dokumen(items, 0) == items


class _Retriever:
    """Pool acuan berurutan: `docs` = judul dokumen per peringkat; menghormati limit seperti Qdrant."""

    def __init__(self, docs):
        self.docs, self.limits = docs, []

    def search(self, text, limit):
        self.limits.append(limit)
        return [{"payload": {"file": d, "section_title": f"b{i}", "chunk_index": f"c{i}", "page_start": 1, "page_end": 1,
                             "text": "t", "kategori": "renstra"},
                 "skor": 1 - i / 1000, "peringkat_dense": i + 1, "peringkat_bm25": None, "skor_dense": 1 - i / 1000}
                for i, d in enumerate(self.docs[:limit])]


def _top(docs, cfg=None):
    cfg = cfg or SCREENING1["cfg"]
    retriever = _Retriever(docs)
    (p,) = run_acuan_search(retriever, cfg, [{"query_chunks": [{"label": "900#1", "ukuran": 900, "teks": "q", "pages": [1]}]}])
    return [k["dokumen"] for k in p["hasil"][0]["top_k"]], retriever.limits


def test_top_k_maks_tiga_per_dokumen_dan_tetap_lima():
    docs, limits = _top(list("AAAAAABBC") + list("D" * 20))

    assert docs == list("AAABB")
    assert limits == [20]


def test_pool_dilebarkan_bila_dokumen_lain_di_luar_pool_k():
    docs, limits = _top(["A"] * 30 + ["B", "C"])

    assert docs == ["A", "A", "A", "B", "C"]
    assert limits == [20, 40]


def test_satu_dokumen_saja_tetap_lima_dari_sisa_pool():
    docs, limits = _top(["A"] * 300)

    assert docs == ["A"] * 5
    assert limits == [20, 40, 80, 160, 200]


def test_profil_akhir_dense_maks_tiga_per_dokumen_top_lima():
    for profil, maks in ((SCREENING1, 3), (SCREENING2, 0)):  # S2 tanpa batas per dokumen sampai diablasi
        cfg = profil["cfg"]
        assert (cfg.search_mode, cfg.max_per_dokumen, cfg.batas_per, cfg.top_k, cfg.final_k) == ("dense", maks, "dokumen", 5, 5)
        assert (cfg.pool_k, cfg.pool_k_maks, cfg.acuan_exact) == (20, 200, True)
    assert (SCREENING2["cfg"].min_score, SCREENING2["cfg"].dedupe_bagian) == (0.45, True)
    assert CHECKLISTS_SCREENING1["II.A.1"]["rujukan"] == {"kategori": ["pn", "pkpn", "renstra", "direktif_presiden"], "top_kalimat": 3}
    assert Config().max_per_dokumen == 0  # bawaan Config tanpa batas; profil yang memasang


# --- Screener + RujukanAcuan dengan Qdrant in-memory ----------------------------------------------------------------

def _koleksi(points):
    from qdrant_client import QdrantClient, models

    cfg = Config()
    client = QdrantClient(":memory:")
    client.create_collection(cfg.acuan_collection, vectors_config=models.VectorParams(size=2, distance=models.Distance.COSINE))
    client.upsert(cfg.acuan_collection, points=[
        models.PointStruct(id=i, vector=vec, payload={"chunk_text": text, "title": title, "category": cat, "headings": heads,
                                                      "page_numbers": pages, **extra})
        for i, (vec, title, cat, heads, text, pages, extra) in enumerate(points, start=1)])
    embedder = SimpleNamespace(dim=2, query=lambda _: [1.0, 0.0], passages=lambda texts: [[1.0, 0.0] for _ in texts])
    return client, embedder


PN7 = "G. Prioritas Nasional 7:; Memperkuat reformasi politik, hukum, dan birokrasi serta memperkuat pencegahan korupsi"


def test_screener_ii_a_1_menghasilkan_empat_narasi_dan_satu_rujukan_pn():
    from app.services.retrieval.retrieval_screening1 import screening1

    # Renstra A paling dekat dengan query ([1, 0]), Renstra B sedikit lebih jauh, PKPN tegak lurus
    narasi = [([1.0, 0.0] if d == "A" else [1.0, 0.1], f"Renstra {d}", "renstra", ["Bab"], f"isi {d}{i}", [5], {}) for d, i in
              [("A", 1), ("A", 2), ("A", 3), ("A", 4), ("B", 1), ("B", 2)]]
    pn = [([0.0, 1.0], "Pendukung PKPN", "pkpn", ["Prioritas Nasional 7"], PN7, [203, 204], {}),
          ([0.0, 1.0], "Pendukung PKPN (lama)", "pkpn", ["Prioritas Nasional 7"], PN7, [9], {"doc_acuan_status": "inactive"}),
          # kategori II.A.1 lain harus ada di koleksi (acuan_hilang); tidak cocok dengan rujukan TOR
          ([0.0, 1.0], "RPJMN", "pn", ["Bab I"], "pendahuluan", [1], {}),
          ([0.0, 1.0], "Direktif Presiden", "direktif_presiden", ["Bab I"], "arahan", [1], {})]
    client, embedder = _koleksi(narasi + pn)
    screener = screening1(checklists={"II.A.1": CHECKLISTS_SCREENING1["II.A.1"]}, client=client, embedder=embedder)
    rows = _rows("tor_test")

    hasil = screener.run(screener.prepare(rows, "Tor test"))["II.A.1"]

    assert "rujukan" not in hasil
    (query,) = hasil["hasil_per_chunk_tor"]
    assert query["section"]["judul"] == "Latar Belakang > Gambaran Umum"
    top = query["chunk_tor"][0]["top_k"]
    assert [k["dokumen"] for k in top] == ["Renstra A", "Renstra A", "Renstra A", "Renstra B", "Pendukung PKPN"]
    assert (top[-1]["peringkat_dense"], top[-1]["peringkat_bm25"], top[-1]["halaman"]) == (None, None, "203-204")
    assert len({k["id"] for k in top}) == 5
    assert hasil["pengaturan"]["max_per_dokumen"] == 3

    # Item ROCAN (Screener.search) tidak menjalankan jalur rujukan; batas 3 per dokumen tetap berlaku.
    found = screener.search("t", rows, categories=["renstra", "pkpn"], limit=5)
    assert [h["payload"]["title"] for h in found] == ["Renstra A"] * 3 + ["Renstra B"] * 2


def test_rujukan_acuan_menghormati_dokumen_nonaktif_dan_tahun_anggaran():
    from app.services.retrieval.qdrant_acuan import scroll_acuan
    from app.services.retrieval.rujukan_acuan import RujukanAcuan

    points = [([1.0, 0.0], "Pendukung PKPN", "pkpn", ["Prioritas Nasional 7"], PN7, [203], {}),
              ([1.0, 0.0], "PKPN lama", "pkpn", ["Prioritas Nasional 7"], PN7, [9], {"doc_acuan_status": "inactive"}),
              ([1.0, 0.0], "Instruksi Presiden Nomor 9 Tahun 2025", "direktif_presiden", ["Diktum"], "isi inpres", [1], {}),
              ([1.0, 0.0], "SBM 2026 mengacu Inpres Nomor 9 Tahun 2025", "sbm_bas", ["Bab"], "tarif", [1], {"effective_year": 2026})]
    client, embedder = _koleksi(points)
    cfg = Config()
    ruj = RujukanAcuan(client, embedder, cfg, scroll_acuan(client, cfg), kategori=["pkpn", "direktif_presiden"],
                       fiscal_year=2027)

    assert sorted(ruj.regulasi["inpres:9:2025"]) == ["3"]  # SBM tahun lain tidak masuk indeks regulasi
    assert ruj.nama_pn[7].startswith("Memperkuat reformasi politik")
    found = ruj.cari([("Gambaran Umum", "Mendukung Asta Cita ke-7 dan Inpres No. 9 Tahun 2025 tentang transformasi digital.")])
    assert [(r["jenis"], r["status"]) for r in found] == [("asta_cita", "terverifikasi"), ("direktif", "terverifikasi")]
    assert [a["dokumen"] for a in found[0]["acuan"]] == ["Pendukung PKPN"]  # versi nonaktif tidak ikut
    assert [a["id"] for a in found[1]["acuan"]] == ["3"]


def _screener_pn():
    from app.services.retrieval.retrieval_screening1 import screening1

    narasi = [([1.0, 0.0], "Renstra A", "renstra", ["Bab"], f"isi A{i}", [5], {}) for i in range(1, 7)]
    lain = [([0.0, 1.0], "Pendukung PKPN", "pkpn", ["Prioritas Nasional 7"], PN7, [203, 204], {}),
            ([0.0, 1.0], "RPJMN", "pn", ["Bab I"], "pendahuluan", [1], {}),
            ([0.0, 1.0], "Direktif Presiden", "direktif_presiden", ["Bab I"], "arahan", [1], {})]
    client, embedder = _koleksi(narasi + lain)
    return screening1(checklists={"II.A.1": CHECKLISTS_SCREENING1["II.A.1"]}, client=client, embedder=embedder)


def _top_ii_a_1(screener, rows):
    return screener.run(screener.prepare(rows, "TOR"))["II.A.1"]["hasil_per_chunk_tor"][0]["chunk_tor"][0]["top_k"]


def test_jalur_rujukan_gagal_butir_tetap_jalan_dengan_lima_narasi(monkeypatch, caplog):
    from app.services.retrieval import rujukan_acuan

    def rusak(self, sections, found=None):
        raise RuntimeError("qdrant mati")

    monkeypatch.setattr(rujukan_acuan.RujukanAcuan, "cari", rusak)
    screener = _screener_pn()

    top = _top_ii_a_1(screener, _rows("tor_test"))

    assert len(top) == 5 and not any(item_rujukan(k) for k in top)  # 5 narasi, tanpa slot rujukan
    assert [k["dokumen"] for k in top[:3]] == ["Renstra A"] * 3
    assert "jalur rujukan II.A.1 gagal" in caplog.text


def test_rujukan_acuan_hanya_dibuat_bila_tor_memuat_rujukan():
    screener = _screener_pn()
    rows = [{**r, "context": r["context"].replace("Asta Cita ke-7", "program kerja")} for r in _rows("tor_test")]

    _top_ii_a_1(screener, rows)
    assert screener.rujukan == {}

    top = _top_ii_a_1(screener, _rows("tor_test"))
    assert list(screener.rujukan) == ["II.A.1"] and top[-1]["dokumen"] == "Pendukung PKPN"
