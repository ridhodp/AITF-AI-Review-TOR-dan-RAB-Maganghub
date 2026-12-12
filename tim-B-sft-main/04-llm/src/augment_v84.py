"""Augmentasi tanpa panggilan model dari baris v8.4 yang sudah lolos gerbang (train dan val saja; test tetap asli).

  para   tukar pertanyaan asli <-> parafrase (evidence dan jawaban sama)
  acak   urutan blok T* diacak; id bukti dipetakan ulang
  alih   acak + 1-2 blok pengalih dari TOR lain di split yang sama (hanya baris lolos=true / S2, label tetap)

Sumber: dataset/sft_v84/{train,val}.jsonl dan perturb/{train,val}.jsonl. Hasil: dataset/sft_v84/augment/{train,val}.jsonl.
Setiap baris baru dicek ulang verifier v8.4, dedup pesan user, batas MAX_PER varian per baris sumber.
"""
import collections, hashlib, json, os, random, re, sys

sys.path.insert(0, os.path.dirname(__file__))
import prompt_v84 as P
import build_sft_v84 as SFT

SRC = SFT.OUT
OUT = os.path.join(SRC, "augment")
CK = {c["kode"]: c for c in SFT.S1}
MAX_PER = 3
rng = random.Random(84)


def load_src():
    rows = []
    for d in (SRC, os.path.join(SRC, "perturb")):
        for s in ("train", "val"):
            p = os.path.join(d, f"{s}.jsonl")
            if os.path.exists(p):
                rows += [json.loads(l) for l in open(p)]
    return rows


def load_jobs(ids):
    jobs = {}
    for p in (os.path.join(SRC, "jobs.jsonl"), os.path.join(SRC, "perturb", "jobs.jsonl")):
        for l in open(p):
            j = json.loads(l)
            if j["row_id"] in ids:
                jobs[j["row_id"]] = j
    return jobs


def remap(ans, kind, old2new):
    a = json.loads(json.dumps(ans))
    fix = lambda bs: [{**b, "id": old2new.get(b.get("id"), b.get("id"))} for b in bs]
    if kind == "S1":
        a["bukti"] = fix(a["bukti"])
    else:
        for c in a["ciri"].values():
            c["bukti"] = fix(c.get("bukti") or [])
    return a


def rebuild(j, ck, blocks_t, acuan, ans):
    """blocks_t: daftar evidence T lama (dengan id lama atau None untuk pengalih). Bangun evs baru + jawaban dengan id baru."""
    evs = P.evidence([{k: e[k] for k in ("bagian", "jenis", "teks")} for e in blocks_t], acuan if j["kind"] == "S1" else ())
    old2new = {e["id"]: n["id"] for e, n in zip(blocks_t, evs) if e.get("id")}
    old2new.update({f"R{i}": f"R{i}" for i in range(1, 10)})
    jd = tuple(j["jendela"]) if j["jendela"][1] > 1 else None
    msgs = P.msgs_s1(j["doc"], ck, evs, jd) if j["kind"] == "S1" else P.msgs_s2(j["doc"], SFT.S2, evs, jd)
    a = remap(ans, j["kind"], old2new)
    err = P.verify_s1(a, evs) if j["kind"] == "S1" else P.verify_s2(a, evs, SFT.S2)
    return (msgs, a) if not err else (None, None)


def main():
    src = load_src()
    jobs = load_jobs({r["meta"]["row_id"] for r in src})
    pool = collections.defaultdict(list)  # split -> blok pengalih (dari TOR lain)
    for j in jobs.values():
        for e in j["evs"]:
            if e["id"].startswith("T") and 200 < len(e["teks"]) < 1500:
                pool[j["split"]].append((j["doc"], {"bagian": e["bagian"], "jenis": e["jenis"], "teks": e["teks"]}))
    seen = {hashlib.md5(r["messages"][1]["content"].encode()).hexdigest() for r in src}
    out, n = collections.defaultdict(list), collections.Counter()
    for r in src:
        m = r["meta"]; j = jobs.get(m["row_id"])
        if j is None:
            n["tanpa_job"] += 1; continue
        ans = json.loads(r["messages"][-1]["content"])
        ck = j.get("ck")
        T = [e for e in j["evs"] if e["id"].startswith("T")]
        acuan = [{"dokumen": e["dokumen"], "bagian": e["sub"], "halaman": e.get("halaman", ""), "teks": e["teks"]} for e in j["evs"] if e["id"].startswith("R")]
        cand = []
        if m["kind"] == "S1" and m["kode"] in SFT.PARAFRASE and m["varian"] in ("asli", "para"):
            alt = dict(CK[m["kode"]])
            if m["varian"] == "asli":
                alt["pertanyaan"], alt["syarat_lolos"] = SFT.PARAFRASE[m["kode"]]
            cand.append(("para", alt, T))
        if len(T) > 1:
            acak = T[:]; rng.shuffle(acak)
            if acak != T:
                cand.append(("acak", ck, acak))
        lolos_like = m["kind"] == "S2" or ans.get("lolos") is True
        if lolos_like and pool[m["split"]]:
            alih = T[:]
            for _ in range(rng.choice((1, 2))):
                doc, b = rng.choice(pool[m["split"]])
                if doc != m["doc"]:
                    alih.insert(rng.randrange(len(alih) + 1), dict(b))
            if len(alih) > len(T):
                cand.append(("alih", ck, alih))
        for nama, c, blocks in cand[:MAX_PER]:
            jj = dict(j, kind=m["kind"], jendela=m["jendela"], doc=m["doc"])
            msgs, a = rebuild(jj, c, blocks, acuan, ans)
            if msgs is None:
                n["verifier"] += 1; continue
            key = hashlib.md5(msgs[1]["content"].encode()).hexdigest()
            if key in seen:
                n["duplikat"] += 1; continue
            seen.add(key)
            order = ["bukti", "alasan", "lolos", "saran"] if m["kind"] == "S1" else ["ciri", "alasan", "kategori"]
            out[m["split"]].append({"messages": msgs + [{"role": "assistant", "content": json.dumps({k: a.get(k) for k in order}, ensure_ascii=False)}],
                                    "meta": {**m, "row_id": m["row_id"] + "|aug_" + nama, "varian": f"aug_{nama}", "sumber_baris": m["row_id"]}})
            n[nama] += 1
    os.makedirs(OUT, exist_ok=True)
    for s, rs in out.items():
        with open(os.path.join(OUT, f"{s}.jsonl"), "w") as f:
            f.writelines(json.dumps(x, ensure_ascii=False) + "\n" for x in rs)
    rep = {"sumber": len(src), "baru": sum(len(v) for v in out.values()), "per_split": {s: len(v) for s, v in out.items()}, "rincian": dict(n)}
    json.dump(rep, open(os.path.join(OUT, "stats.json"), "w"), indent=1)
    print(json.dumps(rep, indent=1))


if __name__ == "__main__":
    main()
