"""Bundel ablation S2 (2026-11-21): input kategorisasi RO meniru pipeline II.A.1 (bagian TOR + acuan dari "vector DB").

Per TOR: bagian TOR terpetakan untuk K1, K2, K3 (peta luas) dan gabungannya, dipotong per baris <= 350 token;
acuan per kategori = Top-3 BM25 dari acuan ringkas dengan filter kategori seperti tim retrieval
(K1: PKPN, PN, direktif Presiden; K2: direktif Presiden/Perpres; K3: Renstra), query = teks TOR terpetakan;
definisi Kepmen K1-K4. Distribusi token (tokenizer Qwen2.5) ditulis ke stats.json, termasuk B = median input TOR.

python build_s2_bundle.py <tokenizer.json> <out_dir>
"""
import glob, json, math, os, re, statistics, sys
from tokenizers import Tokenizer
from rank_bm25 import BM25Okapi
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_ablation_v4 import MAP, split_chunks, acuan_corpus, tokre, ROOT

V9 = os.path.join(ROOT, "dataset", "v9")
REAL = os.path.join(ROOT, "dataset", "extracted_v2")
SMOKE_LAB = {"7440.RDS.002__2027__1059b23e": "K1", "4492.EBD.002__2026__9cd63f8a": "K3"}  # label guru (silver); CAA.001 REVIEW
FILTER = {"K1": {"PKPN 8 klaster", "Prioritas Nasional 2027", "Direktif Presiden"}, "K2": {"Direktif Presiden"}, "K3": {"Renstra Komdigi"}}
KS = ("K1", "K2", "K3")


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, max(0, math.ceil(p / 100 * len(xs)) - 1))]


def ringkas(xs):
    return {"n": len(xs), "min": min(xs), "median": int(statistics.median(xs)), "p75": pct(xs, 75), "p90": pct(xs, 90), "p95": pct(xs, 95), "maks": max(xs)}


def main():
    tok = Tokenizer.from_file(sys.argv[1]); out = sys.argv[2]
    n_tok = lambda s: len(tok.encode(s).ids)
    corpus, kat = acuan_corpus()
    idx = {k: [i for i, c in enumerate(corpus) if c["dokumen"] in FILTER[k]] for k in KS}
    bm = {k: BM25Okapi([tokre(corpus[i]["text"]) for i in idx[k]]) for k in KS}
    man = {json.loads(l)["document_id"]: json.loads(l) for l in open(os.path.join(V9, "manifest.jsonl"))}
    sumber = [(p, man[os.path.basename(p)[:-5]]["label"]["kategori_akhir"], "sintetis v9") for p in sorted(glob.glob(os.path.join(V9, "docs", "*.json")))]
    sumber += [(p, SMOKE_LAB.get(os.path.basename(p)[:-5]), "TOR asli") for p in sorted(glob.glob(os.path.join(REAL, "*.json")))]
    os.makedirs(os.path.join(out, "inputs"), exist_ok=True)
    stat = {"tor_total": {"sintetis v9": [], "TOR asli": []}, "tor_s2": {k: [] for k in (*KS, "gabungan")}, "acuan": {k: [] for k in KS}, "ukuran": {k: [] for k in (*KS, "gabungan")}}
    labels = {}
    for p, lab, jenis in sumber:
        d = json.load(open(p)); did = os.path.basename(p)[:-5]
        chunks, n = {}, 0
        for si, s in enumerate(d["sections"]):
            jen = "tabel" if set(s.get("jenis", [])) & {"table", "schedule"} else "teks"
            for ci, c in enumerate(split_chunks(s["teks"], n_tok), 1):
                chunks[f"s{si}#{ci}"] = {"id": f"s{si}#{ci}", "bagian": s["bagian"], "jenis": jen, "ukuran": n_tok(c), "text": c}
        stat["tor_total"][jenis].append(sum(c["ukuran"] for c in chunks.values()))
        peta = {k: [i for i, c in chunks.items() if any(re.search(pt, c["bagian"].lower()) for pt in MAP[f"KAT-{k}"])] for k in KS}
        peta["gabungan"] = [i for i in chunks if any(i in peta[k] for k in KS)]
        for k, ids in peta.items():
            stat["tor_s2"][k].append(sum(chunks[i]["ukuran"] for i in ids)); stat["ukuran"][k].append([chunks[i]["ukuran"] for i in ids])
        acuan = {}
        for k in KS:
            q = tokre(" ".join(chunks[i]["text"] for i in peta[k])[:8000])
            sc = bm[k].get_scores(q) if q else [0] * len(idx[k])
            top = sorted(range(len(idx[k])), key=lambda j: -sc[j])[:3]
            acuan[k] = [{**corpus[idx[k][j]], "halaman": "", "skor": round(float(sc[j]), 2)} for j in top]
            stat["acuan"][k].append(sum(n_tok(a["text"]) for a in acuan[k]))
        if lab is None or lab == "REVIEW":
            continue  # hanya TOR berlabel yang masuk set uji; TOR lain tetap dihitung di distribusi
        labels[did] = {"kategori": lab, "jenis": jenis}
        json.dump({"doc": did, "chunks": chunks, "peta": peta, "acuan": acuan, "kepmen": kat}, open(os.path.join(out, "inputs", did + ".json"), "w"), ensure_ascii=False)
    ringkasan = {g: {k: ringkas(v) for k, v in grp.items() if v} for g, grp in stat.items() if g != "ukuran"}
    B = {k: ringkasan["tor_s2"][k]["median"] for k in (*KS, "gabungan")}
    def jendela(sizes, b):  # sama dengan ablation_core.windows
        n, cur = 0, 0
        for x in sizes:
            if cur and cur + x > b:
                n, cur = n + 1, 0
            cur += x
        return n + (1 if cur else 0) or 1
    calls = {}
    for k in (*KS, "gabungan"):
        ws = [jendela(sz, B[k]) for sz in stat["ukuran"][k]]
        calls[k] = {"B": B[k], "rata": round(statistics.mean(ws), 2), "1 call %": round(100 * sum(w == 1 for w in ws) / len(ws), 1),
                    "2 call %": round(100 * sum(w == 2 for w in ws) / len(ws), 1), ">=3 call %": round(100 * sum(w >= 3 for w in ws) / len(ws), 1), "maks": max(ws)}
    ringkasan["call_pada_B_median"] = calls
    json.dump({"ringkasan": ringkasan, "B_median": B, "mentah": stat}, open(os.path.join(out, "stats.json"), "w"))
    json.dump(labels, open(os.path.join(out, "labels.json"), "w"), indent=1)
    print("set uji:", len(labels), {k: sum(1 for v in labels.values() if v["kategori"] == k) for k in ("K1", "K2", "K3", "K4")})
    for g, grp in ringkasan.items():
        for k, v in grp.items():
            print(f"{g:19} {k:12} {v}")
    print("B = median input TOR S2:", B)


if __name__ == "__main__":
    main()
