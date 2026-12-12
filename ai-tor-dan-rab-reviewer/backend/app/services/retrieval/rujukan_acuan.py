"""Jalur rujukan II.A.1: rujukan kebijakan yang DISEBUT TOR -> acuan di koleksi.

    bernomor (PN N, Asta Cita N = PN N) -> pencocokan persis: chunk yang judul/awal teksnya "Prioritas Nasional N",
                                           lalu diurutkan dense (exact) terhadap kalimat rujukan
    direktif (Perpres/Inpres/Keppres/Kepmen nomor X) -> pencocokan persis regulasi_id (judul dokumen / isi daftar
                                           direktif), lalu diurutkan dense (exact)
    tanpa nomor (PKPN, klaster, program prioritas) -> query KALIMATNYA SAJA, hybrid (BM25 + dense) ke kategori rujukan

Hasil tiap rujukan: status "terverifikasi" (ada acuan) atau "tidak_tersedia_di_koleksi" (dokumen belum di-ingest; rujukan
spesifik di TOR tetap sah sebagai keterkaitan, lihat syarat lolos II.A.1 di registry_screening.json).
Dokumen nonaktif dibuang di semua jalur, termasuk indeks regulasi dan nama PN. SBM/BAS tahun lain hanya dibuang bila
``fiscal_year`` diberikan ke konstruktor; Screener.run (II.A.1) belum meneruskannya, sama seperti jalur narasinya, dan
kategori rujukan II.A.1 memang bukan SBM/BAS.
Detektor ada di rujukan_tor.py; dipakai oleh retrieval_engine.Screener bila checklist punya kunci "rujukan".
"""
import re
from dataclasses import replace

from app.services.retrieval.qdrant_acuan import AcuanRetriever, _as_list
from app.services.retrieval.rujukan_tor import cari_rujukan, regulasi_dari_judul, rujukan_kebijakan


def _pola_pn(n):
    return re.compile(rf"(Prioritas\s+Nasional\s*{n}\b|\bPN\s*{n}\b)", re.I)


def _qdrant_id(i):
    """ID titik lama berupa angka harus dikirim sebagai int, ID baru berupa UUID."""
    return int(i) if str(i).isdigit() else i


class RujukanAcuan:
    def __init__(self, client, embedder, cfg, points, kategori, top_kalimat=3, ambang_kalimat=0.0, fiscal_year=None):
        """points = [(id, payload)] seluruh koleksi (Screener.points). kategori = kategori acuan jalur rujukan."""
        self.cfg, self.kategori, self.top_kalimat, self.ambang = cfg, list(kategori), top_kalimat, ambang_kalimat
        self.client, self.embedder = client, embedder
        # Cakupan seluruh koleksi (tanpa filter kategori): direktif boleh berasal dari dokumen kategori lain, seperti recode.
        # Dipakai untuk _in_scope (tahun anggaran) dan filter Qdrant (dokumen nonaktif, tahun anggaran).
        self.semua = AcuanRetriever(client, embedder, replace(cfg, search_mode="dense"), fiscal_year=fiscal_year)
        points = [(i, pl) for i, pl in points if self.semua._in_scope(pl)]
        kat = cfg.acuan_category_field
        self.points = [(i, pl) for i, pl in points if pl.get(kat) in self.kategori]
        self.kepala = {i: " > ".join(map(str, _as_list(pl.get("headings")))) + " | " + (pl.get("chunk_text") or "")[:250]
                       for i, pl in self.points}
        # nama PN N dari koleksi (dokumen PN, "G. Prioritas Nasional 7:; Memperkuat ...")
        self.nama_pn = {}
        for _, pl in self.points:
            for m in re.finditer(r"Prioritas\s+Nasional\s*([1-8])\s*:;?\s*([^\n/;|]{10,200})", pl.get("chunk_text") or ""):
                self.nama_pn.setdefault(int(m[1]), m[2].strip())
        # regulasi_id -> titik (judul dokumen; isi daftar Direktif Presiden memuat banyak Perpres/Inpres)
        self.regulasi = {}
        for i, pl in points:
            rid = regulasi_dari_judul(pl.get("title"))
            if rid:
                self.regulasi.setdefault(rid, []).append(i)
            if pl.get(kat) == "direktif_presiden":
                for r in cari_rujukan(pl.get("chunk_text") or ""):
                    self.regulasi.setdefault(r["regulasi_id"], []).append(i)
        self.payload = dict(points)
        # rujukan tanpa nomor: kalimat pendek -> hybrid (BM25 kuat untuk kecocokan istilah persis di query pendek)
        self.retriever = AcuanRetriever(client, embedder, replace(cfg, search_mode="hybrid"), categories=self.kategori,
                                        points=self.points, fiscal_year=fiscal_year)

    def _ref(self, i, metode, skor=None):
        pl, f = self.payload[i], self.cfg.acuan_fields
        hal = _as_list(pl.get(f["page_start"]))  # payload lama menyimpan list sebagai string
        return {"id": i, "dokumen": pl.get(f["file"]), "kategori": pl.get(self.cfg.acuan_category_field),
                "bagian": " > ".join(map(str, _as_list(pl.get(f["section_title"]))))[:200],
                "halaman": f"{hal[0]}-{hal[-1]}" if len(hal) > 1 and hal[0] != hal[-1] else (str(hal[0]) if hal else None),
                "text": pl.get(f["text"]) or "", "metode": metode, "skor": skor}

    def cocok_pn(self, n, kalimat, maks=4):
        """Filter persis: chunk berjudul/berawal 'Prioritas Nasional N' (nomor pasti benar). Urutan di dalam filter:
        dense (exact) terhadap kalimat rujukan TOR, agar sub-bagian PN N yang paling dekat isinya didahulukan."""
        hits = [i for i, _ in self.points if _pola_pn(n).search(self.kepala[i])
                and re.search(rf"Prioritas\s+Nasional\s*{n}\s*:|PN\s*{n}\b", self.kepala[i], re.I)]
        return self._urut_dense(hits, kalimat, maks, "persis_pn+dense")

    def _urut_dense(self, hits, kalimat, maks, metode):
        """Chunk hasil pencocokan persis -> diurutkan dense (exact) terhadap kalimat rujukan TOR."""
        from qdrant_client import models
        if not hits:
            return []
        lingkup = self.semua._filter()   # dokumen nonaktif dan SBM/BAS tahun lain tetap dibuang
        query_filter = models.Filter(must=[models.HasIdCondition(has_id=[_qdrant_id(i) for i in dict.fromkeys(hits)]),
                                           *(lingkup.must or [])],
                                     must_not=lingkup.must_not)
        pts = self.client.query_points(self.cfg.acuan_collection, query=self.embedder.query(kalimat),
                                       using=self.cfg.acuan_vector_name, limit=maks, with_payload=False,
                                       query_filter=query_filter, search_params=models.SearchParams(exact=True)).points
        return [{**self._ref(str(p.id), metode, round(p.score, 4)), "skor_dense": round(p.score, 4)} for p in pts
                if str(p.id) in self.payload]

    def cari(self, sections, found=None):
        """sections [(judul, teks)] TOR -> list rujukan + acuan. found = hasil rujukan_kebijakan(sections) bila sudah ada."""
        out = []
        for r in (rujukan_kebijakan(sections) if found is None else found):
            if r["jenis"] in ("pn", "asta_cita"):
                n = r["pn"]
                acuan = self.cocok_pn(n, r["kutipan"])
                r["dipetakan_ke"] = f"PN {n}: {self.nama_pn.get(n, 'Prioritas Nasional ' + str(n))}"
            elif r["jenis"] == "direktif":
                # dokumen regulasi utuh (mis. Perpres 39/2019, 63 chunk) -> pasal yang paling dekat dengan kalimat TOR
                acuan = self._urut_dense(self.regulasi.get(r["regulasi_id"], []), r["kutipan"], 2, "persis_regulasi+dense")
            else:
                hits = self.retriever.search(r["kutipan"], self.top_kalimat)
                acuan = [{**self._ref(h["payload"]["chunk_index"], "kalimat_hybrid", round(h["skor"], 4)),
                          "skor_dense": h.get("skor_dense")} for h in hits
                         if (h.get("skor_dense") or 0) >= self.ambang]
            out.append({**r, "status": "terverifikasi" if acuan else "tidak_tersedia_di_koleksi", "acuan": acuan})
        return out
