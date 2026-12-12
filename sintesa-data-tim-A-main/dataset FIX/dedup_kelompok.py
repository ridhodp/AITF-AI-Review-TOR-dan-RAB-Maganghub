"""Hapus baris duplikat dari dataset format kelompok (keluaran build_sft_kelompok.py assemble).

Kenapa ada duplikat:
  val/test disusun per VERSI TOR utuh. Satu TOR asal punya beberapa versi (LOLOS + beberapa REVISI),
  dan di versi REVISI hanya 1-3 butir yang dirusak. Kelompok yang tidak disentuh (mis. Penerima Manfaat)
  menghasilkan prompt yang PERSIS SAMA di setiap versi -> baris yang sama muncul 2-6 kali.
  Di train, baris utuh diambil dari beberapa versi LOLOS TOR yang sama, jadi sebagian kecil juga kembar.

Yang dilakukan:
  train : satu baris per prompt (system+user). Baris pertama yang dipertahankan.
  val/test : satu baris per prompt; meta baris unik mendapat field "docs" = daftar
             {"doc_id", "doc_status"} semua versi TOR yang memuat prompt itu, dan "n_dup".
             Evaluasi per butir dihitung sekali per prompt unik; evaluasi per dokumen
             tetap lengkap dengan memetakan prediksi ke semua versi lewat "docs".
  --drop_test_tor : buang TOR asal tertentu dari test (mis. TOR kembar beda tahun yang ada di train).

Pemakaian:
  python dedup_kelompok.py --inp kelompok_out_15k --out kelompok_out_15k_dedup --test_dari kelompok_out \
      --drop_test_tor "059.WA.4513.EBA.969 TOR 2026 - Layanan Bantuan Hukum"
"""
import argparse
import json
from collections import Counter, OrderedDict
from pathlib import Path


def load(p):
    with open(p, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def key(row):
    return json.dumps(row["prompt"], ensure_ascii=False, sort_keys=True)


def label_counts(metas):
    c = Counter()
    for m in metas:
        for k, v in m["labels"].items():
            c[(k, v)] += 1
    return "  ".join(f"{k}:{c[(k, True)]}/{c[(k, False)]}" for k in sorted({k for k, _ in c}))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inp", default="kelompok_out")
    ap.add_argument("--out", default="kelompok_out_dedup")
    ap.add_argument("--drop_test_tor", nargs="*", default=[])
    ap.add_argument("--test_dari", help="ambil test.jsonl/test_meta.jsonl dari folder ini (test lama yang dibekukan)")
    a = ap.parse_args()
    inp, out = Path(a.inp), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    seen_all = {}
    for split in ("train", "val", "test"):
        src = Path(a.test_dari) if split == "test" and a.test_dari else inp
        rows, metas = load(src / f"{split}.jsonl"), load(src / f"{split}_meta.jsonl")
        assert len(rows) == len(metas), f"{split}: jumlah baris data dan meta berbeda"
        n0, ndoc0 = len(rows), len({m["doc_id"] for m in metas})
        dropped_tor = 0
        if split == "test" and a.drop_test_tor:
            keep = [i for i, m in enumerate(metas) if m["tor_asal"] not in a.drop_test_tor]
            dropped_tor = len(rows) - len(keep)
            rows, metas = [rows[i] for i in keep], [metas[i] for i in keep]
        uniq = OrderedDict()
        for r, m in zip(rows, metas):
            k = key(r)
            if k not in uniq:
                m = dict(m)
                if split != "train":
                    m["docs"] = []
                uniq[k] = [r, m]
            else:
                m0 = uniq[k][1]
                if m0["labels"] != m["labels"] or m0["metode"] != m["metode"]:
                    raise SystemExit(f"{split}: prompt sama tapi label/metode berbeda ({m0['doc_id']} vs {m['doc_id']})")
            if split != "train":
                uniq[k][1]["docs"].append({"doc_id": m["doc_id"], "doc_status": m["doc_status"]})
        items = list(uniq.values())
        for _, m in items:
            if split != "train":
                m["n_dup"] = len(m["docs"])
        with open(out / f"{split}.jsonl", "w", encoding="utf-8") as f, \
                open(out / f"{split}_meta.jsonl", "w", encoding="utf-8") as g:
            for r, m in items:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
                g.write(json.dumps(m, ensure_ascii=False) + "\n")
        seen_all[split] = set(uniq)
        ndoc = len({d["doc_id"] for _, m in items for d in m.get("docs", [{"doc_id": m["doc_id"]}])})
        print(f"{split:5s}: {n0} -> {len(items)} baris (duplikat dibuang {n0 - dropped_tor - len(items)}"
              + (f", baris TOR dibuang {dropped_tor}" if dropped_tor else "") + f") | versi TOR {ndoc0} -> {ndoc}")
        print("       label benar/salah per butir:", label_counts([m for _, m in items]))
    for x, y in (("train", "val"), ("train", "test"), ("val", "test")):
        n = len(seen_all[x] & seen_all[y])
        print(f"prompt yang sama di {x} & {y}: {n}")


if __name__ == "__main__":
    main()
