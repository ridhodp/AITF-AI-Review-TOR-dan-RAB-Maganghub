"""Bagi ulang dataset kelompok (hasil dedup_kelompok.py) menjadi train/val/test ~80:10:10 tanpa kebocoran.

  python resplit_kelompok.py --inp kelompok_out_15k_dedup --out kelompok_out_15k_801010

Aturan:
  - Unit pemindahan = KOMPONEN TOR, bukan baris. Dua TOR dianggap satu komponen bila:
      a. tor_asal sama, atau
      b. topik sama persis setelah huruf kecil & tanda baca dibuang (TOR sintetis: Kegiatan; TOR asli:
         Kegiatan + Rincian Output, karena Kegiatan TOR asli adalah payung anggaran yang dipakai banyak TOR), atau
      c. berbagi >= --min_shared potongan teks 8 kata yang langka (muncul di <= 10 TOR). Ini menangkap
         bagian yang disalin antar-TOR, TOR yang sama beda tahun anggaran, dan kerusakan TUKAR_DOKUMEN
         (isi bagian diambil dari TOR lain).
    Semua baris satu komponen (versi LOLOS + REVISI) selalu berada di split yang sama.
  - Test lama (483 baris) TIDAK diubah: seluruh barisnya tetap di test (meta test_beku=true) dan juga ditulis
    terpisah ke test_beku*.jsonl untuk membandingkan 5 model lama. TOR train/val yang satu komponen dengan
    TOR test lama ikut dipindah ke test.
  - Sisa kuota test diisi komponen dari val; val diisi ulang dari train (komponen tanpa TOR asli lebih dulu).
  - Di akhir dicek ulang: tidak ada prompt, TOR, Kegiatan, atau teks bersama >= --min_shared yang melintasi split.
    Bila ada, skrip berhenti dengan error.
"""
import argparse
import collections
import itertools
import json
import random
import re
from pathlib import Path

SPLITS = ("train", "val", "test")
CODES = ["I.M.1", "I.M.2", "I.M.3", "I.N.1", "I.O.1", "I.O.2", "I.O.3", "I.P", "I.Q", "I.R"]


def load(p):
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]


def parts(row):
    u = row["prompt"][1]["content"]
    head = u.split("\n\nButir dinilai", 1)[0]
    keg = re.search(r"Kegiatan: (.*)", u)
    ro = re.search(r"Rincian Output: (.*)", u)
    body = u.split("\nBagian: ", 1)[1].split("\n", 1)[-1] if "\nBagian: " in u else u
    return head, (keg.group(1) if keg else head), (ro.group(1) if ro else ""), body


def norm(t):
    return " ".join(re.findall(r"\w+", t.lower()))


def shingles(t, n=8):
    w = re.findall(r"\w+", t.lower())
    return {" ".join(w[i:i + n]) for i in range(len(w) - n + 1)}


def shared_pairs(tor_sh, max_df):
    df = collections.Counter(x for v in tor_sh.values() for x in v)
    inv = collections.defaultdict(list)
    for t, v in tor_sh.items():
        for x in v:
            if 2 <= df[x] <= max_df:
                inv[x].append(t)
    pair = collections.Counter()
    for ts in inv.values():
        for a, b in itertools.combinations(sorted(ts), 2):
            pair[(a, b)] += 1
    return pair


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--inp", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--ratio", default="0.8,0.1,0.1")
    ap.add_argument("--min_shared", type=int, default=30)
    ap.add_argument("--max_df", type=int, default=10)
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    inp, out = Path(a.inp), Path(a.out)

    rows = []                                   # (split_asal, row, meta, tor_key, kegiatan, body)
    for s in SPLITS:
        for r, m in zip(load(inp / f"{s}.jsonl"), load(inp / f"{s}_meta.jsonl")):
            head, keg, ro, body = parts(r)
            # TOR asli: "Kegiatan" = payung anggaran yang dipakai banyak TOR satu unit -> pakai Kegiatan + RO.
            # TOR sintetis: Kegiatan = topik TOR itu sendiri.
            topik = norm(keg) + ("|" + norm(ro) if m.get("sumber") == "asli" else "")
            rows.append({"s0": s, "row": r, "meta": m, "tor": m["tor_asal"] + "||" + head, "keg": topik,
                         "body": body})
    tors = sorted({x["tor"] for x in rows})
    print(f"Masuk: {len(rows)} baris, {len(tors)} TOR | " +
          ", ".join(f"{s} {sum(x['s0'] == s for x in rows)}" for s in SPLITS))

    # ---------- union-find
    par = {t: t for t in tors}

    def find(x):
        while par[x] != x:
            par[x] = par[par[x]]
            x = par[x]
        return x

    def union(x, y, why):
        rx, ry = find(x), find(y)
        if rx != ry:
            par[rx] = ry
            alasan[why] += 1

    alasan = collections.Counter()
    by = collections.defaultdict(set)
    for x in rows:
        by[("asal", x["meta"]["tor_asal"])].add(x["tor"])
        by[("keg", x["keg"])].add(x["tor"])
    for (kind, _), ts in by.items():
        ts = sorted(ts)
        for t in ts[1:]:
            union(ts[0], t, "tor_asal sama" if kind == "asal" else "topik sama")
    tor_sh = collections.defaultdict(set)
    for x in rows:
        tor_sh[x["tor"]] |= shingles(x["body"])
    pair = shared_pairs(tor_sh, a.max_df)
    for (t1, t2), c in pair.items():
        if c >= a.min_shared:
            union(t1, t2, f"teks bersama >= {a.min_shared} potongan")
    comp = collections.defaultdict(list)
    for x in rows:
        comp[find(x["tor"])].append(x)
    print(f"Komponen: {len(comp)} | sambungan dibuat: " + ", ".join(f"{k} {v}" for k, v in alasan.items()))
    lintas = collections.Counter()
    for c in comp.values():
        ss = {x["s0"] for x in c}
        if len(ss) > 1:
            lintas["+".join(s for s in SPLITS if s in ss)] += 1
    print("Komponen yang SEBELUMNYA melintasi split (kebocoran lama): " +
          (", ".join(f"{k} {v}" for k, v in sorted(lintas.items())) if lintas else "tidak ada"))

    # ---------- alokasi
    ratio = [float(v) for v in a.ratio.split(",")]
    n = len(rows)
    target = {s: round(n * r / sum(ratio)) for s, r in zip(SPLITS, ratio)}
    rng = random.Random(a.seed)
    keys = sorted(comp, key=lambda k: min(x["tor"] for x in comp[k]))
    rng.shuffle(keys)
    dest, cnt = {}, collections.Counter()
    for k in keys:                                          # 1. test lama + komponennya
        if any(x["s0"] == "test" for x in comp[k]):
            dest[k] = "test"
            cnt["test"] += len(comp[k])
    locked = set(dest)
    pulled = collections.Counter(x["s0"] for k in locked for x in comp[k] if x["s0"] != "test")
    asli = lambda k: any(x["meta"].get("sumber") == "asli" for x in comp[k])   # noqa: E731

    def fill(split, sources, prefer_sint):
        cand = [k for k in keys if k not in dest and {x["s0"] for x in comp[k]} <= set(sources)]
        if prefer_sint:
            cand.sort(key=asli)                              # stabil: urutan acak tetap, tanpa-asli dulu
        for k in cand:
            if cnt[split] >= target[split]:
                break
            if cnt[split] + len(comp[k]) <= target[split] + 15:
                dest[k] = split
                cnt[split] += len(comp[k])

    fill("test", ["val"], False)                             # 2. test dari val
    fill("test", ["val", "train"], True)                     #    (bila val tidak cukup)
    fill("val", ["val"], False)                              # 3. val: sisa val dulu
    fill("val", ["val", "train"], True)                      #    lalu dari train (TOR sintetis dulu)
    for k in keys:
        dest.setdefault(k, "train")
        if dest[k] == "train":
            cnt["train"] += len(comp[k])

    # ---------- tulis
    out.mkdir(parents=True, exist_ok=True)
    res = {s: [] for s in SPLITS}
    for k in keys:
        for x in comp[k]:
            m = dict(x["meta"])
            m.setdefault("docs", [{"doc_id": m["doc_id"], "doc_status": m["doc_status"]}])
            m["split_asal"] = x["s0"]
            m["test_beku"] = x["s0"] == "test"
            res[dest[k]].append((x, m))
    for s in SPLITS:
        res[s].sort(key=lambda xm: (xm[1]["doc_id"], xm[1]["group"]))
        with open(out / f"{s}.jsonl", "w", encoding="utf-8") as fr, \
                open(out / f"{s}_meta.jsonl", "w", encoding="utf-8") as fm:
            for x, m in res[s]:
                fr.write(json.dumps(x["row"], ensure_ascii=False) + "\n")
                fm.write(json.dumps(m, ensure_ascii=False) + "\n")
    with open(out / "test_beku.jsonl", "w", encoding="utf-8") as fr, \
            open(out / "test_beku_meta.jsonl", "w", encoding="utf-8") as fm:
        for x, m in res["test"]:
            if m["test_beku"]:
                fr.write(json.dumps(x["row"], ensure_ascii=False) + "\n")
                fm.write(json.dumps(m, ensure_ascii=False) + "\n")

    # ---------- laporan
    print(f"\nTarget per split: " + ", ".join(f"{s} {target[s]}" for s in SPLITS))
    ikut = {x["meta"]["tor_asal"] for k in locked for x in comp[k] if x["s0"] != "test"}
    print(f"TOR train/val yang ikut ke test karena satu komponen dengan test lama: {len(ikut)} TOR "
          f"({sum(pulled.values())} baris: " + (", ".join(f"dari {s} {v}" for s, v in pulled.items()) or "-") + ")")
    for s in SPLITS:
        xs = res[s]
        tor_s = {m["tor_asal"] for _, m in xs}
        n_asli = len({m["tor_asal"] for _, m in xs if m.get("sumber") == "asli"})
        dari = collections.Counter(m["split_asal"] for _, m in xs)
        print(f"\n{s:5s}: {len(xs):6d} baris ({len(xs) / n:.1%}) | {len(tor_s)} TOR (asli {n_asli}) | asal: "
              + ", ".join(f"{k} {v}" for k, v in sorted(dari.items())))
        lab = collections.defaultdict(lambda: [0, 0])
        for _, m in xs:
            for c, v in m["labels"].items():
                lab[c][0 if v else 1] += 1
        print("       label benar/salah per butir: " + "  ".join(f"{c}:{lab[c][0]}/{lab[c][1]}" for c in CODES if c in lab))

    # ---------- cek kebocoran (ulang dari nol pada hasil akhir)
    print("\nCEK KEBOCORAN (harus semua 0):")
    sp_of = {}
    for s in SPLITS:
        for x, _ in res[s]:
            sp_of.setdefault(x["tor"], set()).add(s)
    fail = []

    def lap(nama, val):
        print(f"  {nama:62s}: {val}")
        if val:
            fail.append(nama)

    for nama, keyf in (("prompt sama di dua split", lambda x: json.dumps(x["row"]["prompt"], ensure_ascii=False)),
                       ("TOR (tor_asal + identitas) di dua split", lambda x: x["tor"]),
                       ("tor_asal di dua split", lambda x: x["meta"]["tor_asal"]),
                       ("topik (Kegiatan; TOR asli: Kegiatan+RO) sama di dua split", lambda x: x["keg"])):
        seen = collections.defaultdict(set)
        for s in SPLITS:
            for x, _ in res[s]:
                seen[keyf(x)].add(s)
        lap(nama, sum(len(v) > 1 for v in seen.values()))
    seen, seen_rusak = collections.defaultdict(set), collections.defaultdict(set)
    for s in SPLITS:
        for x, m in res[s]:
            if len(x["body"]) >= 150:
                b = re.sub(r"\s+", " ", x["body"]).strip()
                (seen if all(m["labels"].values()) else seen_rusak)[b].add(s)
    lap("isi bagian ASLI (>=150 karakter) identik di dua split", sum(len(v) > 1 for v in seen.values()))
    print(f"  (info, bukan kebocoran: {sum(len(v) > 1 for v in seen_rusak.values())} isi hasil kerusakan identik "
          f"lintas split, mis. tabel risiko kosong / kalimat biaya tanpa angka dari TOR berbeda)")
    sp1 = {t: next(iter(v)) for t, v in sp_of.items()}
    cross = sorted(((c, t1, t2) for (t1, t2), c in pair.items() if sp1[t1] != sp1[t2]), reverse=True)
    lap(f"pasangan TOR lintas split berbagi >= {a.min_shared} potongan teks",
        sum(c >= a.min_shared for c, _, _ in cross))
    print(f"  (teks bersama terbanyak antar-split: {cross[0][0] if cross else 0} potongan 8 kata; "
          f"di dalam split yang sama bisa sampai {max(pair.values()) if pair else 0})")
    if fail:
        raise SystemExit("GAGAL: masih ada kebocoran -> " + "; ".join(fail))
    print(f"\nOK. Hasil di {out}/ (train/val/test + test_beku untuk pembanding model lama).")


if __name__ == "__main__":
    main()
