import logging
import re
import threading
from dataclasses import dataclass, replace

from llama_index.core.schema import MetadataMode

from app.core.config import settings
from app.services.retrieval.chunking import build_tor_nodes, chunk_blocks, load_tor_blocks
from app.services.retrieval.qdrant_acuan import (
    AcuanRetriever,
    Embedder,
    HybridRetriever,
    acuan_hilang,
    build_acuan_retrievers,
    categories_of,
    connect_qdrant,
    scan_acuan,
)
from app.services.retrieval.rujukan_acuan import RujukanAcuan
from app.services.retrieval.rujukan_tor import RUJUKAN_SLOT, rujukan_kebijakan

logger = logging.getLogger(__name__)


_SECTION_KEYS = ("file", "section_id", "section_title", "tor_index", "tor_title", "type")


def tor_payload(i, n):
    return {"text": n.get_content(), "chunk_index": i, **{k: n.metadata[k] for k in _SECTION_KEYS}}


def index_tor(embedder, cfg, tor_nodes):
    logger.info(f"{len(tor_nodes)} chunk TOR di-embed (dense, di memori); mode {cfg.search_mode}")
    vectors = embedder.passages([n.get_content(MetadataMode.EMBED) for n in tor_nodes])
    return HybridRetriever(embedder, tor_nodes, list(range(len(tor_nodes))), vectors, tor_payload, cfg)


def find_sections(retriever, cfg, query):
    sections = {}
    for rank, h in enumerate(retriever.search(query, cfg.retrieve_chunks), 1):
        pl = h["payload"]
        key = (pl["tor_index"], pl["section_title"])
        if key not in sections:
            sections[key] = {"tor_index": key[0], "section_title": key[1], "section_id": pl["section_id"], "skor": h["skor"],
                             "peringkat_chunk": rank, "peringkat_dense": h["peringkat_dense"], "peringkat_bm25": h["peringkat_bm25"]}
    return list(sections.values())


def _judul_norm(t):
    return " ".join(re.findall(r"[a-z0-9]+", str(t).lower()))


def find_sections_judul(tor_nodes, query):
    kata = [k for k in (_judul_norm(x) for x in query.split(",")) if k]
    found = {}
    for n in tor_nodes:
        md = n.metadata
        key = (md["tor_index"], md["section_title"])
        if key in found:
            continue
        judul = f" {_judul_norm(md['section_title'] + ' ' + md.get('alias_judul', ''))} "
        hit = sum(1 for k in kata if f" {k} " in judul)
        if hit:
            found[key] = {"tor_index": key[0], "section_title": key[1], "section_id": md["section_id"], "skor": hit,
                          "peringkat_chunk": None, "peringkat_dense": None, "peringkat_bm25": None}
    out = sorted(found.values(), key=lambda s: -s["skor"])
    if not out:
        logger.info(f"  peringatan: tidak ada section TOR dengan judul cocok untuk {query!r}")
    return out


COVER_QUERIES = {"rincian output"}


def find_sections_cover(tor_nodes):
    covers = {}
    for n in tor_nodes:
        md = n.metadata
        if md["type"] == "cover":
            c = covers.setdefault(md["tor_index"], {"tor_index": md["tor_index"], "section_title": md["section_title"],
                                                    "section_id": md["section_id"], "skor": 1.0, "peringkat_chunk": None,
                                                    "peringkat_dense": None, "peringkat_bm25": None, "teks": [], "pages": []})
            c["teks"].append(n.get_content())
            c["pages"] += md["pages"]
    out = []
    for c in covers.values():
        teks = "\n".join(c.pop("teks"))
        pages = sorted(set(c.pop("pages")))
        out.append({**c, "query_chunks": [{"ukuran": "cover", "nomor": 1, "label": "cover#1", "teks": teks, "pages": pages}]})
    if not out:
        logger.info("  peringatan: TOR tidak punya cover (Program:/Kegiatan:); query RINCIAN_OUTPUT dilewati")
    return out


def with_cover(find_fn, tor_nodes):
    def f(q):
        return find_sections_cover(tor_nodes) if _judul_norm(q) in COVER_QUERIES else find_fn(q)
    return f


def section_query_chunks(blocks, cfg, tor_index, section_title):
    sec_blocks = [b for b in blocks if b[0][1] == tor_index and b[0][2] == section_title]
    out = []
    for size, overlap in cfg.query_chunks:
        for i, n in enumerate(chunk_blocks(sec_blocks, size, overlap), 1):
            out.append({"ukuran": size, "nomor": i, "label": f"{size}#{i}", "teks": n.get_content(), "pages": n.metadata["pages"]})
    return out


def _subjudul_query(cfg, rows, kata, sec):
    """Section anak yang dibuang chunking sebagai duplikat (mis. 'Gambaran Umum' di dalam 'Latar Belakang', tersisa
    sebagai alias) -> (judul, query_chunks) dari baris aslinya, bila kata kunci prioritas cocok dengan alias, bukan
    judul induk. None = pakai section induk."""
    judul = f" {_judul_norm(sec['section_title'])} "
    for k in kata:
        if f" {k} " in judul:
            return None  # judul induk sendiri sudah cocok lebih dulu: pakai section induk
        for r in rows or []:
            if f" {k} " in f" {_judul_norm(r.get('section_title', ''))} " and (r.get("context") or "").strip():
                b = load_tor_blocks(cfg.tor_file, [r])
                if b:
                    return r["section_title"], section_query_chunks(b, cfg, b[0][0][1], b[0][0][2])
    return None


def _urutan_kata_kunci(kata, sec):
    """Posisi kata kunci pertama yang cocok dengan judul section (tidak cocok = paling belakang)."""
    judul = f" {_judul_norm(sec['section_title'])} "
    return min([i for i, k in enumerate(kata) if f" {k} " in judul] or [len(kata)])


def build_plan(checklists, cfg, blocks, find_sections_fn, rows=None):
    """`find_sections_fn(query) -> [section]` menentukan cara mencari section (embedding atau judul).
    rows = baris asli TOR (opsional): dipakai butir `urut_kata_kunci` untuk subjudul yang dilebur chunking."""
    plan = []
    for cid, ck in checklists.items():
        pakai = bool(ck.get("acuan", True))
        urut = ck.get("urut_kata_kunci")
        for qid, qtext in ck.get("queries", {}).items():
            secs = find_sections_fn(qtext)
            if urut:  # kata kunci pertama = prioritas (mis. "gambaran umum" sebelum "latar belakang")
                kata = [k for k in (_judul_norm(x) for x in qtext.split(",")) if k]
                secs = sorted(secs, key=lambda sec: _urutan_kata_kunci(kata, sec))
            for s in secs[:cfg.top_sections]:
                sub = _subjudul_query(cfg, rows, kata, s) if urut else None
                if sub:
                    s = {**s, "section_title": f"{s['section_title']} > {sub[0]}", "query_chunks": sub[1]}
                plan.append({"query_id": f"{cid}-{qid}", "butir": cid, "pakai_acuan": pakai and qid not in ck.get("tanpa_retrieval", ()),
                             "query": qtext, **s,
                             "query_chunks": s.get("query_chunks") or section_query_chunks(blocks, cfg, s["tor_index"], s["section_title"])})
    return plan


def lolos_ambang(cfg, skor_dense):
    if cfg.min_score <= 0 or cfg.search_mode == "bm25":
        return True
    return skor_dense is not None and skor_dense >= cfg.min_score


def kunci_batas(cfg):
    """Kunci pembatas: per judul dokumen, atau per kategori (Renstra induk + Lampiran = satu kategori 'renstra')."""
    if cfg.batas_per == "kategori":
        return lambda x: x.get("kategori") or x["dokumen"]
    return lambda x: x["dokumen"]


def batasi_per_dokumen(items, n, key=lambda x: x["dokumen"], isi_sisa=False):
    """Pertahankan urutan; buang item ke-(n+1) dst. dari dokumen yang sama. n <= 0 = tanpa batas.
    isi_sisa=True: item yang terbuang ditaruh di belakang (urut skor), sehingga slot top_k/final_k tetap penuh
    bila memang hanya 1-2 dokumen/kategori yang relevan (batas = preferensi keragaman, bukan pemotong)."""
    if n <= 0:
        return list(items)
    hitung, out, sisa = {}, [], []
    for it in items:
        d = key(it)
        if hitung.get(d, 0) < n:
            hitung[d] = hitung.get(d, 0) + 1
            out.append(it)
        else:
            sisa.append(it)
    return out + sisa if isi_sisa else out


def search_acuan(retriever, cfg, text, k=None):
    hits = retriever.search(text, k or cfg.top_k)
    return [{"peringkat": r, "skor": h["skor"], "dokumen": h["payload"]["file"], "bagian": h["payload"]["section_title"],
             "chunk_index": h["payload"]["chunk_index"], "halaman": [h["payload"]["page_start"], h["payload"]["page_end"]],
             "pasal": h["payload"].get("pasal"), "kategori": h["payload"].get("kategori"),
             "teks": h["payload"]["text"], "peringkat_dense": h["peringkat_dense"], "peringkat_bm25": h["peringkat_bm25"],
             "skor_dense": h.get("skor_dense")}
            for r, h in enumerate(hits, 1)]


def run_acuan_search(retriever, cfg, plan):
    """Isi `p['hasil']` di tiap entri plan, satu per chunk TOR: `pool` (cfg.pool_k kandidat, urut skor retrieval)
    dan `top_k` (maks cfg.max_per_dokumen per dokumen). Entri tanpa dokumen acuan mendapat pool kosong."""
    kunci = kunci_batas(cfg)
    for p in plan:
        p["hasil"] = []
        pakai = p.get("pakai_acuan", True)
        for c in p["query_chunks"]:
            k = max(cfg.pool_k, cfg.top_k)
            pool = search_acuan(retriever, cfg, c["teks"], k=k) if pakai else []
            top = batasi_per_dokumen(pool, cfg.max_per_dokumen, kunci)[:cfg.top_k]
            # top_k belum penuh karena max_per_dokumen (pool didominasi 1-2 dokumen): lebarkan pool di luar pool_k
            while pakai and cfg.max_per_dokumen > 0 and len(top) < cfg.top_k and len(pool) >= k and k < cfg.pool_k_maks:
                k = min(k * 2, cfg.pool_k_maks)
                pool = search_acuan(retriever, cfg, c["teks"], k=k)
                top = batasi_per_dokumen(pool, cfg.max_per_dokumen, kunci)[:cfg.top_k]
            if len(top) < cfg.top_k:  # pool sudah dilebarkan tapi tetap satu dokumen/kategori: penuhi top_k dari sisa pool
                top = batasi_per_dokumen(pool, cfg.max_per_dokumen, kunci, isi_sisa=True)[:cfg.top_k]
            p["hasil"].append({"query_chunk": c["label"], "ukuran": c["ukuran"], "teks_query": c["teks"],
                               "pages": c["pages"], "pool": pool, "pool_k_dipakai": k, "top_k": top})
    return plan


def search_all(plan, cfg, retrievers, query_retrievers):
    for p in plan:
        retriever = query_retrievers.get(p["query_id"], retrievers.get(p["butir"]))
        run_acuan_search(retriever, cfg, [p])
    return plan


def build_candidates(hasil):
    cands = {}
    for h in hasil:
        for k in h["pool"]:
            c = cands.setdefault(k["chunk_index"], {**{x: k[x] for x in ("chunk_index", "dokumen", "bagian", "halaman", "pasal", "teks")},
                                                     "kategori": k.get("kategori"), "dari_query": []})
            c["dari_query"].append({"query_id": h["query_id"], "query_chunk": h["query_chunk"], "ukuran": h["ukuran"],
                                    "teks_query": h["teks_query"], "skor_retrieval": k["skor"], "skor_dense": k.get("skor_dense")})
    return list(cands.values())


class EvidenceAggregator:

    def __init__(self, cfg):
        self.cfg = cfg

    def rank(self, hasil):
        cands = build_candidates(hasil)
        for c in cands:
            c["skor_retrieval"] = max(q["skor_retrieval"] for q in c["dari_query"])
            dense = [q["skor_dense"] for q in c["dari_query"] if q.get("skor_dense") is not None]
            c["skor_dense"] = max(dense) if dense else None
        ranked = sorted((c for c in cands if lolos_ambang(self.cfg, c["skor_dense"])),
                        key=lambda c: (-c["skor_retrieval"], str(c["chunk_index"])))
        if self.cfg.dedupe_bagian:
            seen, uniq = set(), []
            for c in ranked:
                key = (c["dokumen"], c["bagian"])
                if key not in seen:
                    seen.add(key)
                    uniq.append(c)
            ranked = uniq
        ranked = batasi_per_dokumen(ranked, self.cfg.max_per_dokumen, kunci_batas(self.cfg), isi_sisa=True)
        out = [{"peringkat": r, "skor": round(c["skor_retrieval"], 4), "skor_dense": c["skor_dense"], "muncul_di_n_query": len(c["dari_query"]),
                "ukuran_query": sorted({str(q["ukuran"]) for q in c["dari_query"]}),
                "dokumen": c["dokumen"], "bagian": c["bagian"], "chunk_index": c["chunk_index"], "halaman": c["halaman"], "pasal": c.get("pasal"),
                "teks": c["teks"], "dari_query": c["dari_query"]} for r, c in enumerate(ranked[:self.cfg.final_k], 1)]
        return out, len(ranked)

    def evidence_per_butir(self, plan):
        by_butir = {}
        for p in plan:
            by_butir.setdefault(p["butir"], []).append(p)
        evidence = {}
        for butir, ps in by_butir.items():
            ps = [p for p in ps if p.get("pakai_acuan", True)]
            if not ps:
                continue
            hasil = [{"query_id": p["query_id"], **h} for p in ps for h in p["hasil"]]
            top, n_kand = self.rank(hasil)
            evidence[butir] = {"n_hasil": sum(len(h["pool"]) for h in hasil), "n_kandidat": n_kand, "evidence": top}
        logger.info(f"fusi {self.cfg.w_dense}/{self.cfg.w_bm25} (min-max), tanpa reranker")
        return by_butir, evidence


def _halaman(h):
    return h[0] if h and h[0] == h[1] else h


def evidence_kriteria(checklists, cfg, retrievers):
    out = {}
    for cid, ck in checklists.items():
        retr = retrievers.get(cid)
        queries = {k: ck[k] for k in ("contoh", "teks") if ck.get(k)}
        if retr is None or "contoh" not in queries:
            continue
        cands = {}
        for label, text in queries.items():
            for h in search_acuan(retr, cfg, text, k=max(cfg.pool_k, cfg.top_k)):
                if not lolos_ambang(cfg, h["skor_dense"]):
                    continue
                c = cands.setdefault(h["chunk_index"], {**h, "dari": {}})
                c["dari"][label] = h["skor"]
        ranked = sorted(cands.values(), key=lambda c: (-max(c["dari"].values()), str(c["chunk_index"])))
        if cfg.dedupe_bagian:
            seen, uniq = set(), []
            for c in ranked:
                if (c["dokumen"], c["bagian"]) not in seen:
                    seen.add((c["dokumen"], c["bagian"]))
                    uniq.append(c)
            ranked = uniq
        out[cid] = [{"peringkat": i, "skor": round(max(c["dari"].values()), 4), "dari_query": c["dari"],
                     "id": c["chunk_index"], "dokumen": c["dokumen"], "bagian": c["bagian"],
                     "halaman": _halaman(c["halaman"]), "pasal": c.get("pasal"), "text": c["teks"]}
                    for i, c in enumerate(ranked[:cfg.final_k], 1)]
    return out


def _bagian(b):
    return " > ".join(map(str, b)) if isinstance(b, list) else (b or "")


def _ref(k):
    return {"peringkat": k["peringkat"], "skor": k["skor"], **{x: k[x] for x in ("peringkat_dense", "peringkat_bm25", "skor_dense") if x in k},
            "id": k["chunk_index"], "dokumen": k["dokumen"], "bagian": _bagian(k["bagian"]),
            "halaman": _halaman(k["halaman"]), "pasal": k.get("pasal"), "kategori": k.get("kategori"), "text": k["teks"]}


def gabung_rujukan(top_k, rujukan, total, slot=RUJUKAN_SLOT):
    """top_k narasi (dense) + acuan rujukan -> top_k final berukuran `total`: narasi dulu (urut skor), `slot` terakhir
    untuk rujukan; yang sudah ada di narasi dilewati. Dengan slot=1 (RUJUKAN_SLOT, sesuai data training recode) hanya
    acuan teratas dari rujukan PERTAMA yang punya acuan (urutan kemunculan di TOR) yang masuk; rujukan berikutnya tidak
    ikut. Bergiliran antar rujukan baru berlaku bila slot > 1. Format item SAMA dengan hasil narasi
    (kontrak data training); item rujukan dikenali dari peringkat_dense = peringkat_bm25 = None (tidak berasal dari
    pencarian). Tanpa acuan rujukan -> top_k narasi apa adanya."""
    kecuali = {k["id"] for k in top_k[:total - slot]}
    antre = [[k for k in r.get("acuan", []) if k["id"] not in kecuali][:slot] for r in rujukan or []]
    ruj, seen = [], set(kecuali)
    for putaran in range(slot):
        for daftar in antre:
            if putaran < len(daftar) and daftar[putaran]["id"] not in seen and len(ruj) < slot:
                seen.add(daftar[putaran]["id"])
                ruj.append(daftar[putaran])
    narasi = [k for k in top_k if k["id"] not in seen - kecuali][:total - len(ruj)]
    return narasi + [{"peringkat": len(narasi) + i, "skor": k.get("skor_dense"), "peringkat_dense": None, "peringkat_bm25": None,
                      "skor_dense": k.get("skor_dense"), "id": k["id"], "dokumen": k["dokumen"], "bagian": k["bagian"],
                      "halaman": k["halaman"], "pasal": None, "kategori": k["kategori"], "text": k["text"]}
                     for i, k in enumerate(ruj, 1)]


def export_checklist(cfg, tor_name, checklist_id, checklist, plan, pakai_acuan=True, kategori=None, info=None, extra=None):
    info = info or {}
    plan = [p for p in plan if p["butir"] == checklist_id]
    acuan_setting = {"koleksi": cfg.acuan_collection, "embedding": settings.EMBEDDING_MODEL_NAME,
                     "filter": {cfg.acuan_category_field: kategori}}
    if info.get("acuan_query"):
        acuan_setting["filter_per_query"] = info["acuan_query"]

    out = {
        "tor": tor_name,
        "checklist": {"id": checklist_id, "teks": checklist, **info},
        "pengaturan": {
            "embedding_tor": settings.EMBEDDING_MODEL_NAME, "prefix": [settings.EMBEDDING_PASSAGE_PREFIX, settings.EMBEDDING_QUERY_PREFIX],
            "acuan": acuan_setting,
            "chunking": {"tor": {"strategi": "section", "ukuran": cfg.tor_chunk[0], "overlap": cfg.tor_chunk[1]},
                         "query": {"strategi": "section", "ukuran": [s for s, _ in cfg.query_chunks]}},
            "pencarian": {"mode": cfg.search_mode, "fusi": cfg.fusion, "w_dense": cfg.w_dense, "w_bm25": cfg.w_bm25,
                          "dense_candidates": cfg.dense_candidates, "bm25_candidates": cfg.bm25_candidates},
            "pool_k": cfg.pool_k, "top_k": cfg.top_k, "max_per_dokumen": cfg.max_per_dokumen, "reranker": None,
            "final_k": cfg.final_k,
            "query": "section TOR (Docling)",
        },
        "hasil_per_chunk_tor": [{
            "query_id": p["query_id"], "query": p["query"],
            "section": {"judul": p["section_title"], "section_id": p.get("section_id"), "skor": p.get("skor"), "peringkat_chunk": p.get("peringkat_chunk")},
            "chunk_tor": [{
                "id": h["query_chunk"], "ukuran": h["ukuran"],
                           "halaman": _halaman([h["pages"][0], h["pages"][-1]]) if h["pages"] else None, "text": h["teks_query"],
                **({"top_k": [_ref(k) for k in h["top_k"]]} if pakai_acuan else {}),
            } for h in p["hasil"]],
        } for p in plan],
        **{k: v for k, v in (extra or {}).items() if k != "rujukan"},  # rujukan tidak diekspor (kontrak training)
    }
    if pakai_acuan and (extra or {}).get("rujukan"):  # top_k final = narasi + slot rujukan (lihat gabung_rujukan)
        for p in out["hasil_per_chunk_tor"]:
            for c in p["chunk_tor"]:
                c["top_k"] = gabung_rujukan(c.get("top_k", []), extra["rujukan"], cfg.final_k)
    if not pakai_acuan:
        for key in ("acuan", "pool_k", "top_k", "max_per_dokumen", "reranker", "final_k"):
            out["pengaturan"].pop(key, None)
    return out


def export_all(cfg, checklists, plan, evidence, categories_of, with_info=False, extra=None):
    results = {}
    for cid, ck in checklists.items():
        pakai = ck.get("acuan", True)
        if pakai and cid not in evidence and not (extra or {}).get(cid):
            logger.info(f"lewati {cid} (belum ada evidence)")
            continue
        info = {"kategori": ck.get("kategori"), "acuan": ck.get("acuan"), "acuan_query": ck.get("acuan_query")} if with_info else None
        results[cid] = export_checklist(cfg, cfg.tor_file, cid, ck.get("teks", cid), plan,
                         pakai_acuan=bool(pakai), kategori=categories_of(ck), info=info, extra=(extra or {}).get(cid))
    return results


def categories_in_order(checklists):
    """Urutan = urutan entri di config. Kategori terakhir (K4) adalah fallback."""
    return list(checklists)


@dataclass
class TorContext:
    name: str
    cfg: object
    blocks: list
    tor_nodes: list
    find_fn: object
    rows: list = None  # baris asli ekstraktor (dipakai urut_kata_kunci dan jalur rujukan II.A.1)


class Screener:

    def __init__(self, cfg, checklists, finder="judul", with_info=False, embedder=None, client=None):
        if finder not in ("judul", "embedding"):
            raise ValueError(f"finder={finder!r}; pilihan: 'judul', 'embedding'")
        self.cfg, self.checklists, self.finder, self.with_info = cfg, checklists, finder, with_info
        self._lock = threading.Lock()
        self.client = client or connect_qdrant()
        self.embedder = embedder or Embedder()
        self.points = scan_acuan(self.client, cfg, checklists)
        # Butir yang acuannya tidak ada di Qdrant ditandai error saat run(); butir lain tetap jalan.
        self.error_acuan = acuan_hilang(self.points, cfg, checklists)
        siap = {c: ck for c, ck in checklists.items() if c not in self.error_acuan}
        self.retrievers, self.query_retrievers = build_acuan_retrievers(self.client, cfg, self.embedder, siap, self.points)
        # Jalur rujukan (II.A.1): rujukan kebijakan yang disebut TOR -> acuan persis / kalimat (lihat rujukan_acuan.py).
        # RujukanAcuan dibuat saat pertama dibutuhkan (TOR memuat rujukan), karena membangun indeks BM25 dan regex.
        self.rujukan_cfg = {cid: ck["rujukan"] for cid, ck in siap.items() if ck.get("rujukan")}
        self.rujukan = {}

    def _rujukan_tor(self, cid, rows):
        """Rujukan kebijakan TOR + acuannya untuk butir `cid`. Gagal (mis. Qdrant) -> [] dan dicatat di log:
        butir tetap jalan dengan acuan narasi saja."""
        sections = [(r.get("section_title") or "", r.get("context") or "") for r in rows]
        try:
            found = rujukan_kebijakan(sections)
            if not found:
                return []
            if cid not in self.rujukan:
                self.rujukan[cid] = RujukanAcuan(self.client, self.embedder, self.cfg, self.points, **self.rujukan_cfg[cid])
            return self.rujukan[cid].cari(sections, found=found)
        except Exception:
            logger.exception(f"jalur rujukan {cid} gagal; dilanjutkan tanpa slot rujukan")
            return []

    def prepare(self, rows, name):
        cfg = replace(self.cfg, tor_file=name)
        blocks = load_tor_blocks(name, rows)
        tor_nodes = build_tor_nodes(blocks, cfg)
        if self.finder == "embedding":
            with self._lock:
                tor_retriever = index_tor(self.embedder, cfg, tor_nodes)
            def find_fn(q): return find_sections(tor_retriever, cfg, q)
        else:
            def find_fn(q): return find_sections_judul(tor_nodes, q)
        return TorContext(name, cfg, blocks, tor_nodes, with_cover(find_fn, tor_nodes), rows)

    def run(self, ctx, butir=None):
        unknown = set(butir or []) - set(self.checklists)
        if unknown:
            raise ValueError(f"butir tidak ada di checklist: {sorted(unknown)}; tersedia: {list(self.checklists)}")
        dipilih = {c: ck for c, ck in self.checklists.items() if butir is None or c in butir}
        gagal = {c: {"tor": ctx.name, "checklist": {"id": c, "teks": ck.get("teks", c)}, "error": self.error_acuan[c]}
                 for c, ck in dipilih.items() if c in self.error_acuan}
        checklists = {c: ck for c, ck in dipilih.items() if c not in gagal}
        cfg = ctx.cfg
        with self._lock:
            plan = build_plan(checklists, cfg, ctx.blocks, ctx.find_fn, rows=ctx.rows)
            search_all(plan, cfg, self.retrievers, self.query_retrievers)
            _, evidence = EvidenceAggregator(cfg).evidence_per_butir(plan)
            extra = {cid: {"evidence_kriteria": ev} for cid, ev in evidence_kriteria(checklists, cfg, self.retrievers).items()}
            for cid in checklists:
                if cid in self.rujukan_cfg and ctx.rows:
                    ruj = extra.setdefault(cid, {})["rujukan"] = self._rujukan_tor(cid, ctx.rows)
                    for r in ruj:  # jejak rujukan hanya di log (JSON mengikuti kontrak training)
                        a = r["acuan"][0] if r["acuan"] else {}
                        logger.info(f"  rujukan {cid}: {r['jenis']} {r.get('dipetakan_ke') or r.get('regulasi_id') or ''} "
                                    f"[{r['status']}] -> {a.get('dokumen', '-')} | {str(a.get('bagian', ''))[:60]} | hal {a.get('halaman')}")
            hasil = export_all(cfg, checklists, plan, evidence, categories_of, with_info=self.with_info, extra=extra)
        return {c: gagal[c] if c in gagal else hasil[c] for c in dipilih if c in gagal or c in hasil}

    def search(self, name, rows, categories=None, fiscal_year=None, limit=None):
        """Cari acuan untuk `rows` yang sudah dipilih pemanggil (tanpa pencarian section lewat judul).

        Chunking, ambang, dedupe, dan max_per_dokumen sama dengan `run` (slot yang dibuang batas per dokumen diisi
        dari sisa kandidat). Jalur rujukan II.A.1 tidak dijalankan di sini. `categories` None = semua jenis; tidak ada
        hasil bukan error.
        -> [{"chunk_id", "skor", "payload"}], satu per chunk acuan dengan skor tertinggi.
        """
        cfg = self.cfg
        size, overlap = cfg.query_chunks[0]
        queries = [n.get_content() for n in chunk_blocks(load_tor_blocks(name, rows), size, overlap)]
        if not queries:
            return []
        with self._lock:
            points = None
            if cfg.search_mode != "dense":
                points = scan_acuan(self.client, cfg, {})
                if categories:
                    points = [(i, pl) for i, pl in points if pl.get(cfg.acuan_category_field) in categories]
                if not points:
                    return []
            retriever = AcuanRetriever(self.client, self.embedder, cfg, categories=categories, points=points, fiscal_year=fiscal_year)
            if cfg.search_mode != "dense" and not retriever.points:
                return []
            best = {}
            for query in queries:
                for hit in retriever.search(query, max(cfg.pool_k, cfg.top_k)):
                    key = hit["payload"]["chunk_index"]
                    if lolos_ambang(cfg, hit.get("skor_dense")) and (key not in best or hit["skor"] > best[key]["skor"]):
                        best[key] = hit
        ranked = sorted(best.items(), key=lambda kv: (-kv[1]["skor"], str(kv[0])))
        if cfg.dedupe_bagian:
            unik = {}
            for key, hit in ranked:
                unik.setdefault((hit["payload"]["file"], hit["payload"]["section_title"]), (key, hit))
            ranked = list(unik.values())
        kunci = kunci_batas(cfg)
        ranked = batasi_per_dokumen(ranked, cfg.max_per_dokumen, isi_sisa=True,
                                    key=lambda kv: kunci({"dokumen": kv[1]["payload"]["file"], "kategori": kv[1]["payload"].get("kategori")}))
        return [{"chunk_id": str(key), "skor": hit["skor"], "payload": hit["payload"]["raw"]}
                for key, hit in ranked[:limit or cfg.final_k]]
