import ast
import logging
import re
from collections import Counter

import numpy as np
from llama_index.core.schema import MetadataMode

from app.core.config import settings
from app.services import embedding as embedding_service

logger = logging.getLogger(__name__)


class Embedder:

    def __init__(self):
        self.dim = settings.QDRANT_VECTOR_SIZE

    def passages(self, texts):
        return embedding_service.embed_passages(texts)

    def query(self, text):
        return embedding_service.embed_query(text)


MODES = ("dense", "bm25", "hybrid")


# Stopword Bahasa Indonesia untuk BM25: kata fungsi yang muncul di hampir semua chunk TOR/acuan dan hanya menambah
# kecocokan semu (mis. "dan", "yang", "dalam"). Angka dan istilah domain (tahun, nomor, pasal, anggaran) sengaja tidak
# dibuang karena membawa makna (nomor regulasi, tahun anggaran).
STOPWORDS_ID = frozenset("""
ada adalah adanya agar akan akan-akan akhirnya aku amat anda antar antara antaranya apa apabila apakah apalagi atas
atau ataupun bagai bagaimana bagi bahkan bahwa baik banyak baru begitu beberapa belum benar berbagai berada berikut
berkenaan bersama besar beserta biasa bila bilamana bisa boleh buah bukan bukanlah cara cukup daripada dahulu dalam
dan dapat dari demi demikian dengan depan di dia diri dirinya dll dsb dst dua guna hal hampir hanya harus hendak
hingga ia ialah ini inilah itu itulah jadi jangan jika jikalau juga justru kadang kalau kali kami kamu kan karena
kata ke kecuali kemudian kenapa kepada ketika khususnya kini kita lagi lain lainnya lalu lama lebih maka makin malah
mampu mana masih masing masing-masing mau melainkan melalui memang mengenai menjadi menurut mereka merupakan meski
meskipun misalnya mungkin namun nanti nya oleh pada padahal paling para pasti per perlu pernah pula pun saat saja
salah sama sambil sampai sang sangat satu saya se sebab sebagai sebagaimana sebelum sebelumnya sebuah secara sedang
sedangkan sehingga sejak sekali sekarang selain selalu selama seluruh semakin sementara semua sendiri seorang
seperti sepertinya serta sering setelah setiap siapa suatu sudah supaya tadi tak tanpa tapi telah tentang tentu
terdapat terhadap terlalu termasuk tersebut tetap tetapi tiap tidak toh untuk walau walaupun yaitu yakni yang
""".split())


def tokenize(text, stopwords=True):
    toks = re.findall(r"\w+", text.lower())
    return [t for t in toks if t not in STOPWORDS_ID] if stopwords else toks


def minmax(scores):
    if not scores:
        return {}
    lo, hi = min(scores.values()), max(scores.values())
    if hi == lo:
        return {k: 1.0 for k in scores}
    return {k: (v - lo) / (hi - lo) for k, v in scores.items()}


def weighted_fusion(dense, bm25, w_dense=0.75, w_bm25=0.25):
    nd, nb = minmax({i: s for i, _, s in dense}), minmax({i: s for i, _, s in bm25})
    fused = {i: w_dense * nd.get(i, 0.0) + w_bm25 * nb.get(i, 0.0) for i in set(nd) | set(nb)}
    return sorted(fused.items(), key=lambda kv: (-kv[1], str(kv[0])))


class HybridRetriever:
    def __init__(self, embedder, nodes, dense_ids, vectors, payload_of, cfg):
        if cfg.search_mode not in MODES:
            raise ValueError(f"search_mode={cfg.search_mode!r}; pilihan: {MODES}")
        self.embedder, self.nodes, self.payload_of, self.cfg = embedder, nodes, payload_of, cfg
        self.dense_ids, self.vectors = list(dense_ids), np.asarray(vectors)
        self.mode = cfg.search_mode
        self.bm25 = None
        if self.mode != "dense":
            from rank_bm25 import BM25Okapi
            self.bm25 = BM25Okapi([tokenize(n.get_content(MetadataMode.EMBED), cfg.bm25_stopwords) for n in nodes])

    def _dense(self, text, limit):
        skor = self.vectors @ np.asarray(self.embedder.query(text))
        return [(self.dense_ids[j], self.payload_of(self.dense_ids[j], self.nodes[self.dense_ids[j]]), float(skor[j]))
                for j in np.argsort(-skor)[:limit]]

    def _bm25(self, text, limit):
        scores = self.bm25.get_scores(tokenize(text, self.cfg.bm25_stopwords))
        order = sorted(range(len(scores)), key=lambda i: -scores[i])[:limit]
        return [(i, self.payload_of(i, self.nodes[i]), float(scores[i])) for i in order if scores[i] > 0]

    def search(self, text, limit):
        if self.mode == "dense":
            dense, bm = self._dense(text, limit), []
        elif self.mode == "bm25":
            dense, bm = [], self._bm25(text, limit)
        else:
            # limit > *_candidates hanya terjadi saat pool dilebarkan (pool_k_maks); biasanya tetap 50/50
            dense, bm = (self._dense(text, max(self.cfg.dense_candidates, limit)),
                         self._bm25(text, max(self.cfg.bm25_candidates, limit)))

        rank_d = {i: r for r, (i, _, _) in enumerate(dense, 1)}
        rank_b = {i: r for r, (i, _, _) in enumerate(bm, 1)}
        raw_d = {i: s for i, _, s in dense}
        payloads = {**{i: p for i, p, _ in bm}, **{i: p for i, p, _ in dense}}

        if self.mode == "hybrid":
            fused = weighted_fusion(dense, bm, self.cfg.w_dense, self.cfg.w_bm25)
        else:
            fused = [(i, s) for i, _, s in (dense or bm)]
        return [{"payload": payloads[i], "skor": round(s, 4), "peringkat_dense": rank_d.get(i), "peringkat_bm25": rank_b.get(i),
                "skor_dense": round(raw_d[i], 4) if i in raw_d else None}
                for i, s in fused[:limit]]


def connect_qdrant(timeout=60):
    from qdrant_client import QdrantClient
    client = QdrantClient(url=settings.QDRANT_URL, api_key=settings.QDRANT_API_KEY or None, timeout=timeout)
    client.get_collections()
    logger.info("Qdrant terhubung")
    return client


def check_acuan_collection(client, cfg, embedder):
    names = [c.name for c in client.get_collections().collections]
    if cfg.acuan_collection not in names:
        raise RuntimeError(f"Collection {cfg.acuan_collection!r} tidak ada di Qdrant. Yang tersedia: {names}")
    vec = client.get_collection(cfg.acuan_collection).config.params.vectors
    if isinstance(vec, dict):
        if cfg.acuan_vector_name not in vec:
            raise RuntimeError(f"Collection memakai named vectors {list(vec)}; isi acuan_vector_name di Config.")
        size = vec[cfg.acuan_vector_name].size
    else:
        size = vec.size
    if size != embedder.dim:
        raise RuntimeError(f"Dimensi vektor collection ({size}) != model embedding ({embedder.dim}); "
                           "samakan EMBEDDING_MODEL_NAME dan QDRANT_VECTOR_SIZE dengan model yang dipakai pembuat collection.")


def verify_acuan_model(client, embedder, cfg, n=3):
    pts, _ = client.scroll(cfg.acuan_collection, limit=n, with_payload=True, with_vectors=True)
    for p in pts:
        stored = p.vector[cfg.acuan_vector_name] if isinstance(p.vector, dict) else p.vector
        new = embedder.passages([(p.payload or {}).get(cfg.acuan_fields["text"]) or ""])[0]
        cos = sum(a * b for a, b in zip(stored, new)) / ((sum(a * a for a in stored) ** .5) * (sum(b * b for b in new) ** .5))
        logger.info(f"titik {p.id}: cosine vektor tersimpan vs embedding ulang = {cos:.3f}")


def inspect_acuan(client, name, n=2):
    """Lihat konfigurasi vektor dan contoh payload collection (untuk mengisi acuan_fields)."""
    info = client.get_collection(name)
    logger.info(f"{name} | titik: {info.points_count} | vektor: {info.config.params.vectors}")
    pts, _ = client.scroll(name, limit=n, with_payload=True, with_vectors=False)
    for p in pts:
        logger.info(f"id: {p.id}\n" + "\n".join(f"  {k}: {str(v)[:100]!r}" for k, v in (p.payload or {}).items()))


def _as_list(v):
    if isinstance(v, str):
        try:
            v = ast.literal_eval(v)
        except (ValueError, SyntaxError):
            return [v] if v else []
    return list(v) if isinstance(v, (list, tuple)) else ([] if v is None else [v])


def _inactive():
    """Kondisi chunk dokumen nonaktif. Dipakai di must_not agar chunk tanpa field status tetap ikut."""
    from qdrant_client import models
    return models.FieldCondition(key="doc_acuan_status", match=models.MatchValue(value="inactive"))


def scroll_acuan(client, cfg):
    from qdrant_client import models
    out, offset = [], None
    while True:
        pts, offset = client.scroll(cfg.acuan_collection, limit=10000, offset=offset, with_payload=True, with_vectors=False,
                                    scroll_filter=models.Filter(must_not=[_inactive()]))
        out += [(str(p.id), p.payload or {}) for p in pts]
        if offset is None:
            return out


class AcuanRetriever(HybridRetriever):

    def __init__(self, client, embedder, cfg, categories=None, points=None, fiscal_year=None):
        if cfg.search_mode not in MODES:
            raise ValueError(f"search_mode={cfg.search_mode!r}; pilihan: {MODES}")
        self.client, self.embedder, self.cfg, self.mode = client, embedder, cfg, cfg.search_mode
        self.collection, self.f, self.bm25 = cfg.acuan_collection, cfg.acuan_fields, None
        self.categories = list(categories) if categories else None
        self.fiscal_year = fiscal_year
        check_acuan_collection(client, cfg, embedder)
        if self.mode != "dense":
            from rank_bm25 import BM25Okapi
            self.points = [(i, pl) for i, pl in (points if points is not None else scroll_acuan(client, cfg)) if self._in_scope(pl)]
            if not self.points:
                raise RuntimeError(f"Tidak ada chunk acuan dengan {cfg.acuan_category_field} in {self.categories}")
            self.bm25 = BM25Okapi([tokenize(f"{pl.get(self.f['section_title']) or ''} {pl.get(self.f['text']) or ''}", cfg.bm25_stopwords)
                                   for _, pl in self.points])
            logger.info(f"BM25: {len(self.points)} chunk acuan dari {self.collection} (kategori {self.categories or 'semua'})")

    def _in_scope(self, pl):
        category = pl.get(self.cfg.acuan_category_field)
        if self.fiscal_year is not None and category == "sbm_bas" and pl.get("effective_year") not in (None, self.fiscal_year):
            return False
        return not self.categories or category in self.categories

    def _filter(self):
        from qdrant_client import models
        must = [models.FieldCondition(key=self.cfg.acuan_category_field, match=models.MatchAny(any=self.categories))] if self.categories else None
        if self.fiscal_year is not None:
            # SBM 2026 dan 2027 memuat butir yang sama dengan tarif berbeda; hanya SBM/BAS tahun lain yang dibuang.
            must = [*(must or []), models.Filter(should=[
                models.Filter(must_not=[models.FieldCondition(key=self.cfg.acuan_category_field, match=models.MatchValue(value="sbm_bas"))]),
                models.FieldCondition(key="effective_year", match=models.MatchValue(value=self.fiscal_year)),
                models.IsEmptyCondition(is_empty=models.PayloadField(key="effective_year")),
            ])]
        return models.Filter(must=must, must_not=[_inactive()])

    def _norm(self, pid, pl):
        f = self.f
        if f["text"] not in pl:
            raise KeyError(f"Field teks {f['text']!r} tidak ada di payload. Key yang ada: {sorted(pl)}")
        cid = pl.get(f["id"]) if f.get("id") else None
        pages = _as_list(pl.get(f["page_start"]))
        pasal = _as_list(pl.get(f["pasal"])) if f.get("pasal") else []
        return {"text": pl.get(f["text"]) or "", "file": pl.get(f["file"]), "pasal": ", ".join(map(str, pasal)) or None,
                "section_title": " > ".join(map(str, _as_list(pl.get(f["section_title"])))),
                "page_start": pages[0] if pages else None, "page_end": pages[-1] if pages else None,
                "chunk_index": cid if cid is not None else pid, "kategori": pl.get(self.cfg.acuan_category_field), "raw": pl}

    def _dense(self, text, limit):
        from qdrant_client import models
        # exact=True: brute force (koleksi kecil, hitungan ms). HNSW koleksi ini terbukti melewatkan tetangga terdekat
        # (mis. chunk PN 7 cosine 0.561 tidak muncul, hasil #1 HNSW 0.535) walau hnsw_ef dinaikkan.
        params = models.SearchParams(exact=True) if self.cfg.acuan_exact else None
        pts = self.client.query_points(self.collection, query=self.embedder.query(text), using=self.cfg.acuan_vector_name,
                                       query_filter=self._filter(), limit=limit, with_payload=True, search_params=params).points
        return [(str(p.id), self._norm(str(p.id), p.payload or {}), p.score) for p in pts]

    def _bm25(self, text, limit):
        scores = self.bm25.get_scores(tokenize(text, self.cfg.bm25_stopwords))
        order = sorted(range(len(scores)), key=lambda i: -scores[i])[:limit]
        return [(self.points[i][0], self._norm(*self.points[i]), float(scores[i])) for i in order if scores[i] > 0]


def categories_of(ck):
    return ck["acuan"] if isinstance(ck.get("acuan"), list) else None


def required_categories(ck):
    return (categories_of(ck) or []) + [c for cats in ck.get("acuan_query", {}).values() for c in cats]


def build_acuan_retrievers(client, cfg, embedder, checklists, points):
    acuan_embedder = embedder
    pts = points if cfg.search_mode != "dense" else None
    per_butir = {cid: AcuanRetriever(client, acuan_embedder, cfg, categories=categories_of(ck), points=pts)
                 for cid, ck in checklists.items() if ck.get("acuan")}
    per_query = {f"{cid}-{qid}": AcuanRetriever(client, acuan_embedder, cfg, categories=cats, points=pts)
                 for cid, ck in checklists.items() for qid, cats in ck.get("acuan_query", {}).items()}
    verify_acuan_model(client, acuan_embedder, cfg)
    return per_butir, per_query


def scan_acuan(client, cfg, checklists):
    names = [c.name for c in client.get_collections().collections]
    logger.info(f"collection di Qdrant: {names}")
    if cfg.acuan_collection not in names:
        raise RuntimeError(f"acuan_collection={cfg.acuan_collection!r} tidak ada di Qdrant (re-embed korpus dulu). Tersedia: {names}")
    inspect_acuan(client, cfg.acuan_collection)
    points = scroll_acuan(client, cfg)   # sekali saja; dibagi ke semua retriever
    ada = Counter(pl.get(cfg.acuan_category_field) for _, pl in points)
    logger.info(f"\njumlah chunk per {cfg.acuan_category_field}:\n" + "\n".join(f"{k}: {v}" for k, v in ada.most_common()))
    return points


def acuan_hilang(points, cfg, checklists):
    """{id butir: pesan} untuk butir yang kategori acuannya tidak ada di koleksi; butir lain tidak terpengaruh."""
    ada = {pl.get(cfg.acuan_category_field) for _, pl in points}
    out = {}
    for cid, ck in checklists.items():
        hilang = [c for c in required_categories(ck) if c not in ada]
        if hilang:
            out[cid] = f"category {hilang} tidak ada di {cfg.acuan_collection}; tersedia: {sorted(map(str, ada))}"
            logger.warning(f"{cid}: {out[cid]}")
    return out
