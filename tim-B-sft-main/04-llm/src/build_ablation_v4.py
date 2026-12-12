"""Bangun bundel ablation v4: pilih dokumen, ubah TOR ke format checklist (1 file per butir), label, acuan.

Format input = format checklist tim retrieval (dok. 18) dengan perluasan: satu query boleh membawa beberapa bagian
(`sections`), tiap chunk membawa `bagian` dan `jenis`, dan `fallback` menandai query tanpa bagian cocok (Top-5 BM25).
Bagian dipetakan dengan peta luas (dok. 21). Acuan II.A.1 = Top-3 BM25 dari acuan ringkas (PKPN, PN 2027, direktif,
Renstra); acuan S2 = definisi kategori Kepmen. Ini pengganti vector DB untuk ablation, bukan retrieval produksi.

Pemakaian: python build_ablation_v4.py <tokenizer.json> <out_dir>
"""
import glob, json, os, random, re, sys, collections
from tokenizers import Tokenizer
from rank_bm25 import BM25Okapi

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
V9 = os.path.join(ROOT, "dataset", "v9")
REAL = os.path.join(ROOT, "dataset", "extracted_v2")  # 2026-11-21: bab dipecah ulang (resection_extracted.py)
ACUAN_MD = os.path.join(ROOT, "06-docs", "llm-pipeline", "16-acuan-ringkas-tor-v9.md")
SMOKE = os.path.join(ROOT, "dataset", "v8_smoke")
CHUNK = 350
N_V9 = 12

MAP = {  # peta luas (dok. 21), WHO tanpa kata "manfaat" saja
    "GEN-II.A.1": ["sampul", "dasar hukum|landasan|yuridis|regulasi|pijakan", "gambaran umum|latar belakang$|pendahuluan|dasar pemikiran", r"\bkpi\b|indikator kinerja"],
    "GEN-II.B.1-WHAT": ["sampul", "gambaran umum|dasar pemikiran|pendahuluan", "ruang lingkup|coverage"],
    "GEN-II.B.1-WHY": ["dasar hukum|landasan|yuridis|regulasi|pijakan|latar belakang|dasar pemikiran|pendahuluan", "gambaran umum"],
    "GEN-II.B.1-WHO": ["penerima manfaat|sasaran penerima|kelompok sasaran|penerima|pengguna layanan"],
    "GEN-II.B.1-WHEN": ["timeline|workplan|kurun waktu|tahapan|jadwal|waktu pelaksanaan", "strategi pencapaian"],
    "GEN-II.B.1-WHERE": ["sampul", "gambaran umum|dasar pemikiran", "strategi pencapaian|metode", "ruang lingkup|coverage"],
    "GEN-II.B.1-HOW": ["strategi pencapaian|metode|mekanisme|pelaksanaan kegiatan|cara pelaksanaan|rencana pelaksanaan"],
    "GEN-II.B.2": ["risiko"],
    "KAT-K1": ["sampul", "dasar hukum|landasan|yuridis|regulasi|pijakan", "ruang lingkup|coverage", "biaya"],
    "KAT-K2": ["sampul", "dasar hukum|landasan|yuridis|regulasi|pijakan", "gambaran umum|dasar pemikiran", r"\bkpi\b|indikator kinerja", "biaya"],
    "KAT-K3": ["sampul", "gambaran umum|dasar pemikiran", "ruang lingkup|coverage", r"\bkpi\b|indikator kinerja"],
}
MAP["KAT-K4"] = MAP["KAT-K3"]
BUTIR = {"II.A.1": ["GEN-II.A.1"], "II.B.1": [f"GEN-II.B.1-{w}" for w in ("WHAT", "WHY", "WHO", "WHEN", "WHERE", "HOW")],
         "II.B.2": ["GEN-II.B.2"], "S2": ["KAT-K1", "KAT-K2", "KAT-K3", "KAT-K4"]}
QID_RETRIEVAL = {"GEN-II.A.1": "II.A.1-klasifikasi", "GEN-II.B.2": "II.B.2-RISIKO",
                 **{f"GEN-II.B.1-{w}": f"II.B.1-{w}" for w in ("WHAT", "WHY", "WHO", "WHEN", "WHERE", "HOW")},
                 **{f"KAT-K{k}": f"S2-K{k}" for k in range(1, 5)}}
QUERY = {  # teks query BM25 (fallback) per pertanyaan
    "GEN-II.A.1": "keterkaitan PKPN prioritas nasional Renstra direktif Presiden Menteri", "GEN-II.B.1-WHAT": "rincian output keluaran volume satuan",
    "GEN-II.B.1-WHY": "latar belakang alasan kebutuhan dasar hukum", "GEN-II.B.1-WHO": "penerima manfaat sasaran pengguna",
    "GEN-II.B.1-WHEN": "jadwal waktu pelaksanaan bulan tahapan", "GEN-II.B.1-WHERE": "lokasi tempat wilayah pelaksanaan",
    "GEN-II.B.1-HOW": "metode pelaksanaan swakelola kontraktual tahapan", "GEN-II.B.2": "risiko mitigasi antisipasi",
    "KAT-K1": "wajib operasional pemeliharaan PNBP layanan esensial", "KAT-K2": "prioritas Menteri tahun jamak Perpres Inpres",
    "KAT-K3": "Renstra dukungan manajemen", "KAT-K4": "tugas fungsi satker sasaran strategis"}
tokre = lambda s: re.findall(r"\w+", s.lower())


def split_chunks(text, n_tok, cap=CHUNK):
    """Baris berurutan digabung sampai <= cap token; baris tabel tidak dipotong kecuali satu baris > cap."""
    out, cur, cur_n = [], [], 0
    for line in [l for l in text.split("\n") if l.strip()]:
        n = n_tok(line)
        pieces = [line] if n <= cap else re.split(r"(?<=[.;])\s+", line)
        for p in pieces:
            k = n_tok(p)
            if cur and cur_n + k > cap:
                out.append("\n".join(cur)); cur, cur_n = [], 0
            cur.append(p); cur_n += k
    if cur:
        out.append("\n".join(cur))
    return out


def acuan_corpus():
    md = open(ACUAN_MD, encoding="utf-8").read().split("\n")
    heads = [(i, l) for i, l in enumerate(md) if l.startswith("## ")]
    corpus, kat = [], {}
    for j, (i, h) in enumerate(heads):
        end = heads[j + 1][0] if j + 1 < len(heads) else len(md)
        body = [l for l in md[i + 1:end] if l.strip()]
        num = int(re.match(r"## (\d+)", h).group(1))
        if num == 3:
            txt = "\n".join(body)
            for k in range(1, 5):
                m = re.search(rf"Kategori {k} \(K{k}\).*?(?=Kategori {k + 1} \(K{k + 1}\)|Catatan Tambahan|$)", txt, re.S)
                kat[f"KAT-K{k}"] = m.group(0).strip()
        if num in (6, 7, 8, 9):
            dok = {6: "PKPN 8 klaster", 7: "Prioritas Nasional 2027", 8: "Direktif Presiden", 9: "Renstra Komdigi"}[num]
            buf = []
            for l in body:
                buf.append(l)
                if len(" ".join(buf).split()) > 120:
                    corpus.append({"dokumen": dok, "bagian": h[3:].strip(), "text": "\n".join(buf)}); buf = []
            if buf:
                corpus.append({"dokumen": dok, "bagian": h[3:].strip(), "text": "\n".join(buf)})
    return corpus, kat


def pick_v9(rng):
    man = [json.loads(l) for l in open(os.path.join(V9, "manifest.jsonl"))]
    have = {os.path.basename(p)[:-5] for p in glob.glob(os.path.join(V9, "docs", "*.json"))}
    man = [m for m in man if m["document_id"] in have]
    need = collections.Counter({**{k: 2 for k in MAP if k.startswith("GEN")}, "K1": 2, "K2": 2, "K3": 2, "K4": 2, "sangat_panjang": 2})
    chosen, fams = [], set()
    def gain(m):
        g = sum(need[k] > 0 for k, v in m["label"].items() if k.startswith("GEN") and v == "NOT_PASS")
        g += need[m["label"]["kategori_akhir"]] > 0 if m["label"]["kategori_akhir"] in need else 0
        g += need["sangat_panjang"] > 0 if m["panjang"] == "sangat_panjang" else 0
        return g
    pool = man[:]; rng.shuffle(pool)
    while len(chosen) < N_V9:
        best = max((m for m in pool if m["family"] not in fams), key=lambda m: (gain(m), m["struktur"] not in {c["struktur"] for c in chosen}))
        chosen.append(best); fams.add(best["family"])
        for k, v in best["label"].items():
            if k.startswith("GEN") and v == "NOT_PASS":
                need[k] -= 1
        need[best["label"]["kategori_akhir"]] -= 1
        if best["panjang"] == "sangat_panjang":
            need["sangat_panjang"] -= 1
    return chosen


def build_doc(doc, n_tok, corpus, bm_acuan, kat, out_dir):
    secs = []
    for si, s in enumerate(doc["sections"]):
        jenis = "tabel" if set(s.get("jenis", [])) & {"table", "schedule"} else "teks"
        for ci, c in enumerate(split_chunks(s["teks"], n_tok), 1):
            secs.append({"id": f"s{si}#{ci}", "bagian": s["bagian"], "section_id": f"s{si}", "jenis": jenis, "ukuran": n_tok(c), "text": c})
    bm = BM25Okapi([tokre(c["text"]) for c in secs])
    files = {}
    for butir, items in BUTIR.items():
        hasil = []
        for it in items:
            ch = [c for c in secs if any(re.search(p, c["bagian"].lower()) for p in MAP[it])]
            fb = not ch
            if fb:
                sc = bm.get_scores(tokre(QUERY[it]))
                ch = [secs[i] for i in sorted(sorted(range(len(secs)), key=lambda i: -sc[i])[:5])]
            acuan = []
            if it == "GEN-II.A.1":
                q = tokre(" ".join(c["text"] for c in ch)[:6000])
                sc = bm_acuan.get_scores(q)
                acuan = [{**corpus[i], "skor": round(float(sc[i]), 3)} for i in sorted(range(len(corpus)), key=lambda i: -sc[i])[:3]]
            elif it.startswith("KAT-"):
                acuan = [{"dokumen": "Draft Kepmen v3 kategorisasi RO", "bagian": it[-2:], "skor": None, "text": kat[it]}]
            hasil.append({"query_id": QID_RETRIEVAL[it], "item": it, "query": QUERY[it], "fallback": fb,
                          "section": {"judul": ch[0]["bagian"] if not fb else "fallback BM25", "section_id": ch[0]["section_id"]},
                          "sections": list(dict.fromkeys(c["bagian"] for c in ch)), "chunk_tor": ch, "acuan": acuan})
        files[butir] = {"tor": doc["document_id"], "checklist": {"id": butir},
                        "pengaturan": {"sumber": "build_ablation_v4: pemetaan judul bab (peta luas), bukan retrieval produksi",
                                       "chunk_maks_token": CHUNK, "tokenizer": "Qwen2.5", "fallback": "BM25 Top-5"},
                        "hasil_per_chunk_tor": hasil}
    d = os.path.join(out_dir, "inputs", doc["document_id"]); os.makedirs(d, exist_ok=True)
    for b, f in files.items():
        json.dump(f, open(os.path.join(d, f"checklist_{b}.json"), "w"), ensure_ascii=False, indent=1)


def main():
    tok = Tokenizer.from_file(sys.argv[1]); out = sys.argv[2]; os.makedirs(out, exist_ok=True)
    n_tok = lambda s: len(tok.encode(s).ids)
    corpus, kat = acuan_corpus()
    bm_acuan = BM25Okapi([tokre(c["text"]) for c in corpus])
    rng = random.Random(20261120)
    tetap = os.environ.get("ABL_DOCS")  # daftar dokumen tetap (labels.json bundel lama) agar run bisa dibandingkan
    if tetap:
        ids = [d for d in json.load(open(tetap)) if d.startswith("V9-")]
        man = {json.loads(l)["document_id"]: json.loads(l) for l in open(os.path.join(V9, "manifest.jsonl"))}
        v9 = [man[d] for d in ids]
    else:
        v9 = pick_v9(rng)
    labels, meta = {}, {}
    for m in v9:
        doc = json.load(open(os.path.join(V9, "docs", m["document_id"] + ".json")))
        build_doc(doc, n_tok, corpus, bm_acuan, kat, out)
        labels[m["document_id"]] = {"sumber": "manifest v9 (label dirancang)", **m["label"]}
        meta[m["document_id"]] = {"jenis": "sintetis v9", **{k: m[k] for k in ("jenis_ro", "struktur", "panjang", "skala", "tahun", "what", "why", "who", "when", "where", "how", "risk", "a1", "kategori")}}
    teach = collections.defaultdict(dict)
    for l in open(os.path.join(SMOKE, "teacher_v8.jsonl")):
        r = json.loads(l); teach[r["review_id"]][r["item"]] = r["status"]
    for rid, lab in teach.items():
        doc = json.load(open(os.path.join(REAL, rid + ".json")))
        doc["document_id"] = rid
        build_doc(doc, n_tok, corpus, bm_acuan, kat, out)
        cat = next((k[-2:] for k in ("KAT-K1", "KAT-K2", "KAT-K3", "KAT-K4") if lab.get(k) == "MATCH"), "REVIEW")
        labels[rid] = {"sumber": "label guru Gemini v8.1 (silver)", **lab, "kategori_akhir": cat}
        meta[rid] = {"jenis": "TOR asli (masking)"}
    json.dump(labels, open(os.path.join(out, "labels.json"), "w"), ensure_ascii=False, indent=1)
    json.dump(meta, open(os.path.join(out, "meta.json"), "w"), ensure_ascii=False, indent=1)
    print("dokumen:", len(labels), [k for k in labels])


if __name__ == "__main__":
    main()
