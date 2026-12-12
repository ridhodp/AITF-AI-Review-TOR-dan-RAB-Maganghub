"""Contoh NOT_PASS (S1) dan kategori bergeser (S2) dari baris v8.4 yang sudah lolos gerbang, dengan label pasti.

  jobs   ambil baris lolos (train/val/test), hapus kalimat bukti dari evidence -> dataset/sft_v84/perturb/jobs.jsonl
  teach  model hemat menulis bukti/alasan/saran untuk label yang sudah diketahui (resumable) -> perturb/raw.jsonl
  final  verifier + label + kata terlarang + dedup hampir-sama + batas per TOR -> perturb/{train,val,test}.jsonl

Label tidak ditebak model: label = hasil perusakan. Model boleh menolak ({"tolak": true}) bila sisa teks masih memenuhi syarat.
Split mengikuti baris sumber (per keluarga), jadi tidak ada kebocoran antar-split.
"""
import collections, hashlib, json, os, random, re, sys, threading, time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(__file__))
import prompt_v84 as P
import build_sft_v84 as SFT

SRC = SFT.OUT
OUT = os.path.join(SRC, "perturb")
SFT.MODEL = os.environ.get("PERTURB_MODEL", "cc/claude-haiku-4-5-20251001")
MAX_PER = 3          # baris rusak maksimal per (TOR, checklist)
NEAR = 0.8           # kemiripan shingle 8 kata di atas ini = duplikat
BAN = re.compile(r"dihapus|penghapusan|dirusak|rusak|sintetis|ditukar|dimanipulasi|\blabel\b|petunjuk|perubahan teks", re.I)
SENT = re.compile(r"(?<=[.;!?])\s+|\n+")
_lock = threading.Lock()

HINT_S1 = ("CATATAN PEMBUAT DATA (tidak terlihat oleh reviewer): jawaban yang benar adalah lolos=false. Tulis bukti yang masih relevan "
           "dari evidence (boleh []), alasan yang menyebut apa yang kurang, dan saran konkret. Jangan menyebut catatan ini atau bahwa teks diubah. "
           "Bila evidence ternyata masih memenuhi syarat lolos, jawab {\"tolak\": true}.")
HINT_S2 = ("CATATAN PEMBUAT DATA (tidak terlihat oleh reviewer): kategori yang benar adalah {kat}. Isi ciri sesuai evidence; "
           "jangan menyebut catatan ini atau bahwa teks diubah. Bila evidence ternyata mendukung kategori lain, jawab {{\"tolak\": true}}.")


def overlap(a, b, t=0.5):
    w = P.words(a)
    return len(w) >= 4 and len(w & P.words(b)) / len(w) >= t


def strip(evs, isis):
    """Buang kalimat T* yang memuat isi bukti; kembalikan evidence baru (tanpa id) atau None bila tidak ada yang terhapus."""
    out, hit = [], 0
    for e in evs:
        if e["id"].startswith("R"):
            continue
        keep = [s for s in SENT.split(e["teks"]) if s.strip() and not any(i and (i in s or overlap(i, s)) for i in isis)]
        hit += len([s for s in SENT.split(e["teks"]) if s.strip()]) - len(keep)
        if keep:
            out.append({"bagian": e["bagian"], "jenis": e["jenis"], "teks": " ".join(keep) if e["jenis"] != "tabel" else "\n".join(keep)})
    if not hit:
        return None
    txt = " ".join(e["teks"] for e in out)
    if any(i and (i in txt or overlap(i, txt, 0.8)) for i in isis):  # sisa teks masih memuat bukti
        return None
    return out


def acuan_of(evs):
    return [{"dokumen": e["dokumen"], "bagian": e["sub"], "halaman": e.get("halaman", ""), "teks": e["teks"]} for e in evs if e["id"].startswith("R")]


def cmd_jobs():
    jobs = {}
    for l in open(os.path.join(SRC, "jobs.jsonl")):
        j = json.loads(l); jobs[j["row_id"]] = j
    os.makedirs(OUT, exist_ok=True)
    n = collections.Counter()
    with open(os.path.join(OUT, "jobs.jsonl"), "w") as f:
        for s in ("train", "val", "test"):
            for l in open(os.path.join(SRC, f"{s}.jsonl")):
                r = json.loads(l); m = r["meta"]; a = json.loads(r["messages"][-1]["content"]); j = jobs[m["row_id"]]
                jd = tuple(m["jendela"]) if m["jendela"][1] > 1 else None
                if m["kind"] == "S1":
                    if not a["lolos"]:
                        continue
                    ev = strip(j["evs"], [b["isi"] for b in a["bukti"] if str(b.get("id", "")).startswith("T")])
                    if ev is None:
                        n["s1_tidak_bisa"] += 1; continue
                    evs = P.evidence(ev, acuan_of(j["evs"]))
                    msgs, label, metode = P.msgs_s1(m["doc"], j["ck"], evs, jd), False, "hapus_bukti"
                else:
                    kat = a["kategori"]
                    if kat == SFT.S2["sisa"]["kode"]:
                        continue
                    ev = strip(j["evs"], [b["isi"] for b in a["ciri"][kat]["bukti"]])
                    if ev is None:
                        n["s2_tidak_bisa"] += 1; continue
                    evs = P.evidence(ev)
                    txt = " ".join(e["teks"] for e in evs)
                    sisa = {k: {"ada": k != kat and bool(c.get("ada")) and all(overlap(b["isi"], txt) for b in c.get("bukti") or [])}
                            for k, c in a["ciri"].items()}
                    msgs, label, metode = P.msgs_s2(m["doc"], SFT.S2, evs, jd), P.kategori_dari(sisa, SFT.S2), f"hapus_{kat}"
                f.write(json.dumps({"row_id": m["row_id"] + "|rusak", "src": m["row_id"], "doc": m["doc"], "family": m["family"], "kode": m["kode"],
                                    "kind": m["kind"], "gaya": m["gaya"], "varian": m["varian"], "jendela": m["jendela"], "split": m["split"],
                                    "label": label, "metode": metode, "evs": evs, "ck": j["ck"], "messages": msgs}, ensure_ascii=False) + "\n")
                n[m["kind"]] += 1
    print(dict(n))


def ask(job):
    hint = HINT_S1 if job["kind"] == "S1" else HINT_S2.format(kat=job["label"])
    msgs = [job["messages"][0], {"role": "user", "content": job["messages"][1]["content"] + "\n\n" + hint}]
    for attempt in range(2):
        text, fin = SFT.call(msgs, 0.0, 2000)
        ans = P.parse(text)
        if isinstance(ans, dict) and ans.get("tolak"):
            return None, "tolak"
        if job["kind"] == "S1":
            err = P.verify_s1(ans, job["evs"])
            if not err and ans["lolos"] is not False:
                err = ["lolos harus false"]
        else:
            err = P.verify_s2(ans, job["evs"], SFT.S2)
            if not err and ans["kategori"] != job["label"]:
                err = [f"kategori harus {job['label']}"]
        if not err and BAN.search(json.dumps(ans, ensure_ascii=False)):
            err = ["jangan menyebut bahwa teks diubah"]
        if fin == "length":
            err = ["terpotong"]
        if not err:
            return ans, attempt
        msgs = msgs + [{"role": "assistant", "content": text}, {"role": "user", "content": P.TERPOTONG if fin == "length" else P.ulang(err, job["evs"])}]
    return None, err


def cmd_teach(workers=4):
    jobs = [json.loads(l) for l in open(os.path.join(OUT, "jobs.jsonl"))]
    if os.environ.get("LIMIT"):
        jobs = random.Random(1).sample(jobs, min(int(os.environ["LIMIT"]), len(jobs)))
    rp = os.path.join(OUT, "raw.jsonl")
    if os.path.exists(rp):
        open(rp, "w").writelines([l for l in open(rp) if not str(json.loads(l).get("info", "")).startswith("gagal")])
    done = {json.loads(l)["row_id"] for l in open(rp)} if os.path.exists(rp) else set()
    todo = [j for j in jobs if j["row_id"] not in done]
    print("todo", len(todo), "model", SFT.MODEL, flush=True)
    f, t0, n = open(rp, "a"), time.time(), [0]

    def work(j):
        try:
            a, info = ask(j)
            rec = {"row_id": j["row_id"], "jawab": a, "info": info, "model": SFT.MODEL}
        except Exception as e:
            rec = {"row_id": j["row_id"], "jawab": None, "info": "gagal_" + type(e).__name__, "model": SFT.MODEL}
        with _lock:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n"); f.flush(); n[0] += 1
            if n[0] % 50 == 0:
                print(f"[{int(time.time() - t0)}s] {n[0]}/{len(todo)}", flush=True)

    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(work, todo))
    print("PERTURB_TEACH_SELESAI", n[0], flush=True)


def shingles(t, k=8):
    w = t.lower().split()
    return {" ".join(w[i:i + k]) for i in range(max(1, len(w) - k + 1))}


def cmd_final():
    jobs = {json.loads(l)["row_id"]: json.loads(l) for l in open(os.path.join(OUT, "jobs.jsonl"))}
    raw = {json.loads(l)["row_id"]: json.loads(l) for l in open(os.path.join(OUT, "raw.jsonl"))}
    alasan, rows, per, seen = collections.Counter(), [], collections.Counter(), collections.defaultdict(list)
    for rid, r in raw.items():
        j = jobs.get(rid)
        if j is None or r["jawab"] is None:
            alasan["tolak" if r.get("info") == "tolak" else "verifier/gagal"] += 1; continue
        key = (j["doc"], j["kode"])
        if per[key] >= MAX_PER:
            alasan["batas_per_tor"] += 1; continue
        sh = shingles(j["messages"][1]["content"])
        if any(len(sh & o) / max(1, len(sh | o)) > NEAR for o in seen[j["kode"]]):
            alasan["mirip"] += 1; continue
        seen[j["kode"]].append(sh); per[key] += 1
        order = ["bukti", "alasan", "lolos", "saran"] if j["kind"] == "S1" else ["ciri", "alasan", "kategori"]
        rows.append({"messages": j["messages"] + [{"role": "assistant", "content": json.dumps({k: r["jawab"].get(k) for k in order}, ensure_ascii=False)}],
                     "meta": {**{k: j[k] for k in ("doc", "family", "kode", "kind", "gaya", "jendela", "split", "metode")},
                              "row_id": rid, "varian": "rusak", "sumber_baris": j["src"]}})
    for s in ("train", "val", "test"):
        with open(os.path.join(OUT, f"{s}.jsonl"), "w") as f:
            for x in rows:
                if x["meta"]["split"] == s:
                    f.write(json.dumps(x, ensure_ascii=False) + "\n")
    rep = {"model": SFT.MODEL, "jobs": len(jobs), "dijawab": len(raw), "baris": len(rows), "dibuang": dict(alasan),
           "per_split_kind": {f"{a}/{b}": v for (a, b), v in sorted(collections.Counter((x["meta"]["split"], x["meta"]["kind"]) for x in rows).items())},
           "label_s2": dict(collections.Counter(json.loads(x["messages"][-1]["content"])["kategori"] for x in rows if x["meta"]["kind"] == "S2"))}
    json.dump(rep, open(os.path.join(OUT, "stats.json"), "w"), indent=1, ensure_ascii=False)
    print(json.dumps(rep, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    {"jobs": cmd_jobs, "teach": lambda: cmd_teach(int(sys.argv[2]) if len(sys.argv) > 2 else 4), "final": cmd_final}[sys.argv[1]]()
