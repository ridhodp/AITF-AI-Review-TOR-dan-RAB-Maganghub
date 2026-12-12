#!/usr/bin/env python3
"""Audit BUTA bagian "benar" sebelum dipakai: satu atau beberapa model menilai tiap bagian TANPA diberi tahu
labelnya. Mode ketat (default): bagian ditandai bila SALAH SATU model menilai tidak logis.

  python audit_benar.py --sections kelompok_out/sections.jsonl --out audit_kelompok.jsonl \\
      --models anthropic/claude-haiku-5.5 google/gemini-3.5-flash-lite --limit 20
  python audit_benar.py --sections kelompok_out/sections.jsonl --out audit_kelompok.jsonl \\
      --models anthropic/claude-haiku-5.5 google/gemini-3.5-flash-lite
  -> audit_kelompok.jsonl (semua penilaian) + audit_review_kelompok.csv (bagian yang ditandai)

Isi kolom "keputusan" di CSV: "simpan" = bagian memang logis (tetap dipakai); kosong/"buang" = dibuang.
Lalu: python build_sft_kelompok.py plan ... --audit audit_review.csv audit_review_kelompok.csv

Bisa dilanjutkan: pasangan (bagian, model) yang sudah dinilai tidak dikirim lagi; keputusan di CSV dipertahankan.
Memakai dua model dari keluarga berbeda mengurangi bias: model cenderung setuju dengan teks buatannya sendiri.
"""
import argparse
import csv
import json
import os
import sys
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

from gen_alasan_perunsur import DEFAULT_MODEL, parse

PRICE = {"anthropic/claude-haiku-5.5": (0.10, 0.50), "google/gemini-3.5-flash-lite": (0.30, 2.50)}


def judge(client, model, sec, effort, retries=2):
    msgs = [{"role": "system", "content": sec["system"]}, {"role": "user", "content": sec["user"]}]
    usage, last = [0, 0], "tidak ada jawaban"
    for att in range(1, retries + 2):
        try:
            kw = {"model": model, "messages": msgs, "max_tokens": 1500}
            if effort != "none":
                kw["extra_body"] = {"reasoning": {"effort": effort}}
            r = client.chat.completions.create(**kw)
        except Exception as e:  # noqa: BLE001
            last = f"API error: {e}"
            time.sleep(min(30, 3 * att))
            continue
        if getattr(r, "usage", None):
            usage[0] += r.usage.prompt_tokens or 0
            usage[1] += r.usage.completion_tokens or 0
        txt = r.choices[0].message.content or ""
        ans = parse(txt)
        if isinstance(ans, dict) and isinstance(ans.get("logis"), bool):
            body = sec["user"].split("\nBagian: ", 1)[-1].split("\n", 1)[-1]
            return {"sec_key": sec["sec_key"], "model": model, "ok": True, "logis": ans["logis"],
                    "alasan": str(ans.get("alasan", "")), "tor_asal": sec["tor_asal"], "unsur": sec["unsur"],
                    "sumber": sec.get("sumber", ""), "cuplikan": body[:400].replace("\n", " / "), "tokens": usage}
        last = "format jawaban tidak valid"
        msgs = msgs + [{"role": "assistant", "content": txt},
                       {"role": "user", "content": "Balas HANYA dengan satu objek JSON sesuai format."}]
    return {"sec_key": sec["sec_key"], "model": model, "ok": False, "issue": last, "tokens": usage}


def read_csv(path):
    raw = open(path, encoding="utf-8-sig").read()
    head = raw.split("\n", 1)[0]
    delim = ";" if head.count(";") > head.count(",") else ","
    return list(csv.DictReader(raw.splitlines(), delimiter=delim))


def write_review(results, path, models, mode):
    prev = {}
    if os.path.exists(path):
        for r in read_csv(path):
            prev[r["sec_key"]] = r.get("keputusan", "")
    by = defaultdict(dict)
    for (k, m), res in results.items():
        if res.get("ok") and m in models:
            by[k][m] = res
    rows = []
    for k, d in by.items():
        neg = [m for m, res in d.items() if res["logis"] is False]
        flag = bool(neg) if mode == "salah-satu" else (len(neg) == len(models) and len(d) == len(models))
        if not flag:
            continue
        any_res = next(iter(d.values()))
        row = {"sec_key": k, "sumber": any_res.get("sumber", ""), "tor_asal": any_res["tor_asal"],
               "unsur": any_res["unsur"], "tidak_logis_menurut": ", ".join(m.split("/")[-1] for m in neg)}
        for m in models:
            row[f"alasan_{m.split('/')[-1]}"] = d[m]["alasan"] if m in d else ""
        row["cuplikan"] = any_res["cuplikan"]
        row["keputusan"] = prev.get(k, "")
        rows.append(row)
    rows.sort(key=lambda r: (r["unsur"], -r["tidak_logis_menurut"].count(",") , r["tor_asal"]))
    fields = ["sec_key", "sumber", "tor_asal", "unsur", "tidak_logis_menurut"] + \
             [f"alasan_{m.split('/')[-1]}" for m in models] + ["cuplikan", "keputusan"]
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, delimiter=";")
        w.writeheader()
        w.writerows(rows)
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sections", required=True)
    ap.add_argument("--out", default="audit.jsonl")
    ap.add_argument("--review", help="CSV hasil (default: audit_review_<nama sections>.csv)")
    ap.add_argument("--models", nargs="+", default=[DEFAULT_MODEL])
    ap.add_argument("--model", help="(lama) sama dengan --models satu model")
    ap.add_argument("--mode", choices=["salah-satu", "semua"], default="salah-satu",
                    help="salah-satu (ketat): ditandai bila ada model yang menilai tidak logis")
    ap.add_argument("--effort", default="low", choices=["none", "low", "medium", "high"])
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()
    models = [a.model] if a.model else a.models
    review = a.review or ("audit_review_kelompok.csv" if "kelompok" in a.sections else "audit_review.csv")

    secs = [json.loads(l) for l in open(a.sections, encoding="utf-8")]
    results = {}
    if os.path.exists(a.out):
        for l in open(a.out, encoding="utf-8"):
            try:
                o = json.loads(l)
            except json.JSONDecodeError:
                continue
            k = (o["sec_key"], o.get("model", DEFAULT_MODEL))
            if o.get("ok") or k not in results:
                results[k] = o
    # urut per bagian lalu per model -> uji --limit kecil sudah mencoba SEMUA model
    todo = [(s, m) for s in secs for m in models if not results.get((s["sec_key"], m), {}).get("ok")]
    if a.limit:
        todo = todo[:a.limit]
    print(f"Bagian kandidat benar: {len(secs)} x {len(models)} model; AKAN DIKIRIM {len(todo)} penilaian.")
    cost = 0.0
    for m in models:
        n = sum(1 for _, mm in todo if mm == m)
        tin = sum(len(s["system"]) + len(s["user"]) for s, mm in todo if mm == m) / 3.3
        pi, po = PRICE.get(m, (0.3, 2.5))
        c = tin / 1e6 * pi + n * 300 / 1e6 * po
        cost += c
        print(f"  {m}: {n} request, input ~{tin / 1e6:.2f} juta token, perkiraan ~${c:.2f}")
    print(f"  total perkiraan ~${cost:.2f} (cek harga terbaru di openrouter.ai/models)")
    if todo and not a.yes and input("Lanjut kirim? [y/N] ").strip().lower() != "y":
        print("Dibatalkan, tidak ada yang dikirim.")
        todo = []
    if todo:
        key = os.environ.get("OPENROUTER_API_KEY")
        if not key:
            sys.exit("OPENROUTER_API_KEY belum di-set di environment.")
        from openai import OpenAI
        client = OpenAI(base_url="https://openrouter.ai/api/v1", api_key=key)
        lock, tok = threading.Lock(), Counter()
        ex = ThreadPoolExecutor(a.workers)
        f = open(a.out, "a", encoding="utf-8")
        try:
            futs = [ex.submit(judge, client, m, s, a.effort) for s, m in todo]
            for i, fu in enumerate(as_completed(futs), 1):
                res = fu.result()
                with lock:
                    f.write(json.dumps(res, ensure_ascii=False) + "\n")
                    f.flush()
                    results[(res["sec_key"], res["model"])] = res
                    tok["in"] += res["tokens"][0]
                    tok["out"] += res["tokens"][1]
                if i % 50 == 0 or i == len(futs):
                    print(f"  {i}/{len(futs)}  token in {tok['in']:,} out {tok['out']:,}")
        except KeyboardInterrupt:
            print("\nDihentikan (Ctrl+C). Penilaian yang sudah selesai tersimpan; jalankan perintah yang sama untuk melanjutkan.")
            ex.shutdown(wait=False, cancel_futures=True)
            f.close()
            os._exit(0)
        ex.shutdown(wait=True)
        f.close()
    rows = write_review(results, review, models, a.mode)
    print("\nDinilai TIDAK logis (per model):")
    for m in models:
        done = [r for (k, mm), r in results.items() if mm == m and r.get("ok")]
        neg = Counter(r["unsur"] for r in done if r["logis"] is False)
        tot = Counter(r["unsur"] for r in done)
        print(f"  {m}: {sum(neg.values())} / {len(done)}")
        for u in sorted(tot):
            print(f"     {u:34s} {neg[u]:4d} / {tot[u]:4d}")
    print(f"-> {review}: {len(rows)} bagian ditandai (mode {a.mode}). Kolom keputusan: 'simpan' bila sebenarnya logis.")
    failed = sum(1 for r in results.values() if not r.get("ok"))
    if failed:
        print(f"{failed} penilaian gagal; jalankan perintah yang sama untuk mencoba lagi.")


if __name__ == "__main__":
    main()