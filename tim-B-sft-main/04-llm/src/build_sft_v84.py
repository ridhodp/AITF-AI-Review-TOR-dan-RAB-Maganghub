"""Dataset SFT v8.4 (penilai S1 + S2) dari TOR sintetis v9 dan TOR asli extracted_v2.

  jobs     susun semua baris (evidence + prompt v8.4), Presidio per dokumen -> dataset/sft_v84/jobs.jsonl
  teach    jawaban guru lewat 9Router (resumable) -> dataset/sft_v84/raw.jsonl
  final    gerbang kualitas, seimbangkan, split per keluarga -> dataset/sft_v84/{train,val,test}.jsonl + REPORT.md

Gaya input: "peta" (pemetaan judul bab, fallback BM25) dan "ret" (BM25 Top-5, meniru retrieval) untuk ~40% butir.
Label: v9 dari manifest; TOR asli dan checklist tambahan memakai tanya dua kali (harus sepakat).
"""
import collections, glob, hashlib, json, os, random, re, sys, threading, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "dataset", "scripts"))
import prompt_v84 as P
from build_ablation_v4 import MAP, QUERY, split_chunks, acuan_corpus, tokre

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
V9, REAL = os.path.join(ROOT, "dataset", "v9"), os.path.join(ROOT, "dataset", "extracted_v2")
OUT = os.environ.get("SFT_OUT") or os.path.join(ROOT, "dataset", "sft_v84")
REG = json.load(open(os.path.join(ROOT, "04-llm", "kontrak", "checklist_v1.json")))
TOKJ = os.path.expanduser("~/.cache/huggingface/hub/models--Qwen--Qwen2.5-3B-Instruct/snapshots/aa8e72537993ba99e69dfaafa59ed015b17504d1/tokenizer.json")
MODEL = os.environ.get("SFT_MODEL", "cc/claude-sonnet-5-5")
B = 2000          # token evidence per jendela (median input dok. 21)
P_RET, P_PARA, N_EXTRA = float(os.environ.get("P_RET", .4)), float(os.environ.get("P_PARA", .3)), 3
RET_ONLY = os.environ.get("RET_ONLY") == "1"  # putaran baru: hanya gaya ret (tanpa peta/S2) agar input berbeda dari dataset lama

S1 = [c for c in REG["screening_1"] if c.get("pertanyaan") and c["aktif"]]
S2 = REG["screening_2"]
MAPKEY = {c["kode"]: "GEN-" + c["kode"] for c in S1}

PARAFRASE = {  # pertanyaan/syarat ditulis ulang, makna sama (checklist dari admin tidak selalu sama kata)
    "II.A.1": ("Apakah RO dikaitkan dengan prioritas nasional, PKPN, Renstra, atau arahan Presiden/Menteri?",
               "Lolos bila TOR menyebut setidaknya satu kaitan yang spesifik: klaster PKPN, PN tertentu, sasaran/indikator Renstra, atau Inpres/Perpres/Keputusan Menteri tertentu. Pernyataan umum tanpa nama program atau indikator tidak cukup."),
    "II.B.1-WHAT": ("Apakah keluaran RO dijelaskan dengan jelas?", "Lolos bila ada nama keluaran beserta volume dan satuannya, atau bentuk keluaran diuraikan secara konkret."),
    "II.B.1-WHY": ("Apakah alasan perlunya RO dijelaskan?", "Lolos bila ada masalah, kebutuhan, atau tujuan yang spesifik untuk RO ini; kalimat normatif saja tidak cukup."),
    "II.B.1-WHO": ("Apakah pelaksana atau penerima manfaat RO disebut?", "Lolos bila pelaksana (unit kerja atau pihak ketiga) atau penerima manfaat disebut; masyarakat umum sudah cukup."),
    "II.B.1-WHEN": ("Apakah waktu pelaksanaan RO dirinci?", "Lolos bila ada bulan, triwulan, tanggal, atau jadwal per tahap; hanya menyebut tahun anggaran atau sesuai kebutuhan tidak cukup."),
    "II.B.1-WHERE": ("Apakah lokasi pelaksanaan RO dijelaskan?", "Lolos bila ada lokasi spesifik (kota, provinsi, gedung), cakupan wilayah, atau keterangan pelaksanaan daring."),
    "II.B.1-HOW": ("Apakah cara pelaksanaan RO dijelaskan?", "Lolos bila ada metode (swakelola atau kontraktual) dan tahapan kegiatan."),
    "II.B.2": ("Apakah TOR memuat risiko dan mitigasinya?", "Lolos bila ada risiko yang spesifik beserta strategi mitigasi untuk risiko itu."),
}
EXTRA = [  # checklist tambahan (generalisasi ke checklist baru admin); 3 terakhir hanya untuk test
    ("X-DASAR-HUKUM", "Apakah TOR mencantumkan dasar hukum pelaksanaan RO?", "Lolos bila ada minimal satu peraturan yang disebut nama atau nomornya.", "dasar hukum|landasan|yuridis|regulasi", "dasar hukum undang-undang peraturan"),
    ("X-INDIKATOR", "Apakah TOR menyebut indikator kinerja keluaran?", "Lolos bila ada indikator kinerja atau target yang terukur (angka atau persentase) untuk keluaran.", r"\bkpi\b|indikator|sasaran|target", "indikator kinerja target capaian"),
    ("X-BIAYA", "Apakah TOR menjelaskan biaya yang diperlukan?", "Lolos bila ada jumlah biaya atau rincian biaya per komponen; hanya menyebut sumber dana tidak cukup.", "biaya|anggaran|rab", "biaya anggaran rincian jumlah rupiah"),
    ("X-TUJUAN", "Apakah TOR menyebut maksud dan tujuan RO?", "Lolos bila ada tujuan yang spesifik untuk RO ini, bukan hanya tujuan umum organisasi.", "maksud|tujuan", "maksud tujuan kegiatan"),
    ("X-PENANGGUNG-JAWAB", "Apakah TOR menyebut penanggung jawab kegiatan?", "Lolos bila ada jabatan atau unit yang bertanggung jawab atas RO.", "penanggung jawab|pelaksana|penutup|sampul", "penanggung jawab kepala direktur pejabat"),
    ("X-RUANG-LINGKUP", "Apakah ruang lingkup kegiatan dijelaskan?", "Lolos bila ada batasan cakupan kegiatan (komponen, wilayah, atau sasaran).", "ruang lingkup|coverage|cakupan", "ruang lingkup cakupan komponen"),
    ("X-MANFAAT", "Apakah TOR menjelaskan manfaat RO?", "Lolos bila ada manfaat yang spesifik bagi penerima atau organisasi.", "manfaat", "manfaat dampak hasil"),
    ("X-KELUARAN-VOLUME", "Apakah volume keluaran sama dengan satuan yang jelas?", "Lolos bila volume keluaran berupa angka dengan satuan (misalnya 500 Orang, 1 Layanan).", "sampul|rincian output|keluaran", "volume satuan keluaran output"),
    ("X-SUMBER-DANA", "Apakah sumber dana RO disebut?", "Lolos bila ada sumber dana (misalnya APBN, PNBP, DIPA satker).", "sumber dana|biaya|anggaran|penutup", "sumber dana APBN DIPA PNBP"),
]
EXTRA_TEST = {e[0] for e in EXTRA[-3:]}
_lock = threading.Lock()


def h(s, mod=100):
    return int(hashlib.md5(s.encode()).hexdigest(), 16) % mod


def split_of(fam):
    x = h("split" + fam)
    return "test" if x < 10 else "val" if x < 15 else "train"


def load_docs():
    man = {json.loads(l)["document_id"]: json.loads(l) for l in open(os.path.join(V9, "manifest.jsonl"))}
    docs = []
    for p in sorted(glob.glob(os.path.join(V9, "docs", "*.json"))):
        d = json.load(open(p)); m = man.get(d["document_id"])
        if m:
            docs.append((d, m["family"], m["label"]))
    for p in sorted(glob.glob(os.path.join(REAL, "*.json"))):
        d = json.load(open(p)); d["document_id"] = os.path.basename(p)[:-5]
        docs.append((d, "R-" + d["document_id"].split("__")[0], None))
    return docs


def cmd_jobs():
    from tokenizers import Tokenizer
    from rank_bm25 import BM25Okapi
    import pii_mask
    tok = Tokenizer.from_file(TOKJ); n_tok = lambda s: len(tok.encode(s).ids)
    corpus, _ = acuan_corpus(); bm_ac = BM25Okapi([tokre(c["text"]) for c in corpus])
    os.makedirs(OUT, exist_ok=True)
    done = set()
    jp = os.path.join(OUT, "jobs.jsonl")
    if os.path.exists(jp):
        done = {json.loads(l)["doc"] for l in open(jp)}
    out = open(jp, "a")
    pii = collections.Counter()
    docs = load_docs()
    if os.environ.get("ONLY"):
        docs = [x for x in docs if x[0]["document_id"] in os.environ["ONLY"].split(",")]
    for d, fam, lab in docs:
        if d["document_id"] in done:
            continue
        rng = random.Random(d["document_id"])
        masker = pii_mask.DocMasker()
        secs = []
        for s in d["sections"]:
            jenis = "tabel" if set(s.get("jenis") or []) & {"table", "schedule"} else "teks"
            for c in split_chunks(s["teks"], n_tok):
                m = masker.mask(c)
                secs.append({"bagian": s["bagian"], "jenis": jenis, "teks": m, "n": n_tok(m)})
        pii.update({k: v for k, v in masker.count.items()})
        if not secs:
            continue
        bm = BM25Okapi([tokre(c["teks"]) for c in secs])
        top5 = lambda q: [secs[i] for i in sorted(sorted(range(len(secs)), key=lambda i: -bm.get_scores(tokre(q))[i])[:5])]
        peta = lambda pats, q: [c for c in secs if any(re.search(p, c["bagian"].lower()) for p in pats)] or top5(q)

        def wins(ev):
            w, cur, n = [], [], 0
            for e in ev:
                if cur and n + e["n"] > B:
                    w.append(cur); cur, n = [], 0
                cur.append(e); n += e["n"]
            return w + [cur] if cur else [[]]

        def emit(kode, kind, ck, ev, gaya, label, varian, acuan=()):
            ws = wins(ev)
            for i, w in enumerate(ws, 1):
                evs = P.evidence([{k: c[k] for k in ("bagian", "jenis", "teks")} for c in w], acuan if kind == "S1" else ())
                jd = (i, len(ws)) if len(ws) > 1 else None
                msgs = P.msgs_s1(d["document_id"], ck, evs, jd) if kind == "S1" else P.msgs_s2(d["document_id"], S2, evs, jd)
                rid = f"{d['document_id']}|{kode}|{gaya}|{varian}|{i}"
                out.write(json.dumps({"row_id": rid, "doc": d["document_id"], "family": fam, "kode": kode, "kind": kind, "gaya": gaya,
                                      "varian": varian, "jendela": [i, len(ws)], "label": label, "evs": evs, "ck": ck if kind == "S1" else None,
                                      "messages": msgs, "split": "test" if kode in EXTRA_TEST else split_of(fam)}, ensure_ascii=False) + "\n")

        for ck in S1:
            key = MAPKEY[ck["kode"]]
            label = None if lab is None else lab.get(key) == "PASS"
            use = dict(ck)
            varian = "asli"
            if rng.random() < P_PARA:
                use["pertanyaan"], use["syarat_lolos"] = PARAFRASE[ck["kode"]]; varian = "para"
            ev = peta(MAP[key], QUERY[key])
            acuan = []
            if ck["kode"] == "II.A.1":
                sc = bm_ac.get_scores(tokre(" ".join(c["teks"] for c in ev)[:6000]))
                acuan = [{"dokumen": corpus[i]["dokumen"], "bagian": corpus[i]["bagian"], "teks": corpus[i]["text"]} for i in sorted(range(len(corpus)), key=lambda i: -sc[i])[:3]]
            if not RET_ONLY:
                emit(ck["kode"], "S1", use, ev, "peta", label, varian, acuan)
            if rng.random() < P_RET:
                emit(ck["kode"], "S1", use, top5(QUERY[key]), "ret", label, varian, acuan)
        s2ev = list({id(c): c for k in ("KAT-K1", "KAT-K2", "KAT-K3") for c in peta(MAP[k], QUERY[k])}.values())
        s2ev.sort(key=lambda c: secs.index(c))
        if not RET_ONLY and os.environ.get("NO_S2") != "1":
            emit("S2", "S2", None, s2ev, "peta", None if lab is None else lab.get("kategori_akhir"), "asli")
        pool = [e for e in EXTRA if e[0] not in EXTRA_TEST] if split_of(fam) != "test" else EXTRA
        for kode, q, syarat, pats, query in rng.sample(pool, N_EXTRA):
            emit(kode, "S1", {"kode": kode, "pertanyaan": q, "syarat_lolos": syarat}, top5(query) if RET_ONLY else peta([pats], query), "ret" if RET_ONLY else "peta", None, "tambahan")
        out.flush()
        print(d["document_id"], len(secs), flush=True)
    json.dump(dict(pii), open(os.path.join(OUT, "presidio_jobs.json"), "w"), indent=1)


def call(messages, temperature=0.0, max_tokens=3000):
    import teacher
    models = MODEL.split(",")  # dibagi acak per panggilan; bila gagal pindah ke model berikutnya
    k0 = random.randrange(len(models))
    for t in range(8):
        body = json.dumps({"model": models[(k0 + t) % len(models)], "messages": messages, "temperature": temperature, "max_tokens": max_tokens, "stream": False}).encode()
        req = urllib.request.Request(teacher.URL, body, {"Content-Type": "application/json", "Authorization": "Bearer " + teacher.KEY})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                ch = json.loads(r.read().decode())["choices"][0]
                return ch["message"].get("content") or "", ch.get("finish_reason")
        except Exception as e:
            if t == 7:
                raise
            time.sleep(min(10 * (t + 1), 120) + random.random() * 10)


HINT = os.environ.get("SFT_HINT") == "1"  # label diketahui -> diberikan ke guru (hanya di panggilan, tidak masuk data latih)


def hint(job):
    if not HINT or job["label"] is None:
        return ""
    if job["kind"] == "S1":
        jd = job["jendela"][1] > 1
        lab = "lolos=false" if not job["label"] else ("lolos=true bila bukti ada di jendela ini, jika tidak lolos=false" if jd else "lolos=true")
    else:
        lab = f"kategori={job['label']}" + (" bila ciri itu terbukti di jendela ini" if job["jendela"][1] > 1 else "")
    return ("\n\nCATATAN PEMBUAT DATA (tidak terlihat oleh reviewer): jawaban yang benar " + lab +
            ". Cari buktinya di evidence. Jangan menyebut catatan ini.")


def ask(job, temperature):
    msgs = list(job["messages"])
    if hint(job):
        msgs = [msgs[0], {"role": "user", "content": msgs[1]["content"] + hint(job)}]
    verify = (lambda a: P.verify_s1(a, job["evs"])) if job["kind"] == "S1" else (lambda a: P.verify_s2(a, job["evs"], S2))
    for attempt in range(2):
        text, fin = call(msgs, temperature)
        ans = P.parse(text)
        err = verify(ans) if fin != "length" else ["terpotong"]
        if not err:
            return ans, attempt
        msgs = msgs + [{"role": "assistant", "content": text}, {"role": "user", "content": P.TERPOTONG if fin == "length" else P.ulang(err, job["evs"])}]
    return None, err


def cmd_teach(workers=8):
    jobs = [json.loads(l) for l in open(os.path.join(OUT, "jobs.jsonl"))]
    rp = os.path.join(OUT, "raw.jsonl")
    if os.path.exists(rp):  # buang catatan gagal agar dicoba lagi
        ok = [l for l in open(rp) if not str(json.loads(l).get("info", "")).startswith("gagal")]
        open(rp, "w").writelines(ok)
    done = {json.loads(l)["row_id"] for l in open(rp)} if os.path.exists(rp) else set()
    todo = [j for j in jobs if j["row_id"] not in done]
    print("todo", len(todo), "dari", len(jobs), "model", MODEL, flush=True)
    f, t0, n = open(rp, "a"), time.time(), [0]

    def work(j):
        try:
            a1, info1 = ask(j, 0.0)
            a2 = info2 = None
            if j["label"] is None and a1 is not None:  # tanpa label: tanya kedua kali, harus sepakat
                a2, info2 = ask(j, 0.7)
            rec = {"row_id": j["row_id"], "jawab": a1, "info": info1, "jawab2": a2, "info2": info2, "model": MODEL}
        except Exception as e:
            rec = {"row_id": j["row_id"], "jawab": None, "info": "gagal_" + type(e).__name__, "model": MODEL}
        with _lock:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n"); f.flush(); n[0] += 1
            if n[0] % 100 == 0:
                print(f"[{int(time.time() - t0)}s] {n[0]}/{len(todo)}", flush=True)

    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(work, todo))
    print("TEACH_SELESAI", n[0], flush=True)


def cmd_final():
    jobs = {json.loads(l)["row_id"]: json.loads(l) for l in open(os.path.join(OUT, "jobs.jsonl"))}
    raw = {}
    for l in open(os.path.join(OUT, "raw.jsonl")):
        r = json.loads(l); raw[r["row_id"]] = r
    alasan = collections.Counter()
    hasil = lambda a, j: a["lolos"] if j["kind"] == "S1" else a["kategori"]
    groups = collections.defaultdict(list)  # (doc,kode,gaya,varian) -> jendela
    for rid, j in jobs.items():
        groups[rid.rsplit("|", 1)[0]].append(j)
    keep = []
    for g, js in groups.items():
        rs = [raw.get(j["row_id"]) for j in js]
        if any(r is None or r["jawab"] is None for r in rs):
            alasan["verifier/gagal"] += 1; continue
        j0 = js[0]
        if j0["kind"] == "S1":
            gabung = any(r["jawab"]["lolos"] for r in rs)
        else:
            ada = {k["kode"]: any(r["jawab"]["ciri"].get(k["kode"], {}).get("ada") for r in rs) for k in S2["kategori"]}
            gabung = P.kategori_dari({k: {"ada": v} for k, v in ada.items()}, S2)
        if j0["label"] is not None:
            if gabung != j0["label"]:
                alasan["beda_label"] += 1; continue
        elif any(r.get("jawab2") is None or hasil(r["jawab2"], j) != hasil(r["jawab"], j) for r, j in zip(rs, js)):
            alasan["tanya2_tidak_sepakat"] += 1; continue
        for r, j in zip(rs, js):
            keep.append((j, r["jawab"]))
    # dedup pesan user identik
    seen, rows = set(), []
    for j, a in keep:
        key = hashlib.md5(j["messages"][1]["content"].encode()).hexdigest()
        if key in seen:
            alasan["duplikat"] += 1; continue
        if re.search(r"catatan pembuat|pembuat data|\blabel\b|sintetis", json.dumps(a, ensure_ascii=False), re.I):
            alasan["bocor_petunjuk"] += 1; continue
        seen.add(key)
        order = ["bukti", "alasan", "lolos", "saran"] if j["kind"] == "S1" else ["ciri", "alasan", "kategori"]
        rows.append({"messages": j["messages"] + [{"role": "assistant", "content": json.dumps({k: a.get(k) for k in order}, ensure_ascii=False)}],
                     "meta": {k: j[k] for k in ("row_id", "doc", "family", "kode", "kind", "gaya", "varian", "jendela", "split")}})
    # seimbangkan S1 train: PASS paling banyak 60% (dinonaktifkan jika NO_BALANCE=1)
    if os.environ.get("NO_BALANCE") != "1":
        rng = random.Random(22)
        tr = [r for r in rows if r["meta"]["split"] == "train" and r["meta"]["kind"] == "S1"]
        pos = [r for r in tr if json.loads(r["messages"][-1]["content"])["lolos"]]
        neg = len(tr) - len(pos)
        lebih = len(pos) - int(neg * 60 / 40)
        if lebih > 0:
            buang = {id(r) for r in rng.sample(pos, lebih)}
            rows = [r for r in rows if id(r) not in buang]; alasan["seimbang_pass"] += lebih
    # sisa PII (Presidio) pada teks akhir
    import pii_mask
    sisa = collections.Counter()
    for r in rows:
        for hit in pii_mask.find(r["messages"][1]["content"]):
            sisa[hit.entity_type] += 1
    for s in ("train", "val", "test"):
        with open(os.path.join(OUT, f"{s}.jsonl"), "w") as f:
            for r in rows:
                if r["meta"]["split"] == s:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
    st = collections.Counter((r["meta"]["split"], r["meta"]["kind"]) for r in rows)
    lab = collections.Counter((r["meta"]["kind"], str(json.loads(r["messages"][-1]["content"]).get("lolos", json.loads(r["messages"][-1]["content"]).get("kategori")))) for r in rows)
    rep = {"model_guru": MODEL, "prompt": P.PROMPT_VERSI, "jobs": len(jobs), "baris": len(rows), "per_split_kind": {f"{a}/{b}": v for (a, b), v in sorted(st.items())},
           "label": {f"{a}/{b}": v for (a, b), v in sorted(lab.items())}, "dibuang": dict(alasan), "presidio_sisa": dict(sisa),
           "gaya": dict(collections.Counter(r["meta"]["gaya"] for r in rows)), "varian": dict(collections.Counter(r["meta"]["varian"] for r in rows)),
           "dokumen": len({r["meta"]["doc"] for r in rows})}
    json.dump(rep, open(os.path.join(OUT, "stats.json"), "w"), indent=1, ensure_ascii=False)
    print(json.dumps(rep, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    {"jobs": cmd_jobs, "teach": lambda: cmd_teach(int(sys.argv[2]) if len(sys.argv) > 2 else 8), "final": cmd_final}[sys.argv[1]]()
