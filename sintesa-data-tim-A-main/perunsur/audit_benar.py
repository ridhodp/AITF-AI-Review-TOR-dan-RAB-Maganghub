#!/usr/bin/env python3
"""Audit buta bagian "benar" sebelum dipakai: Haiku menilai tiap bagian TOR asli dengan system prompt
tim TANPA diberi tahu labelnya. Bagian yang dinilai tidak logis masuk audit_review.csv untuk dicek tim.

  1) python build_sft_perunsur.py plan ...            -> perunsur_out/sections.jsonl
  2) python audit_benar.py --sections perunsur_out/sections.jsonl --out audit.jsonl --limit 20
     python audit_benar.py --sections perunsur_out/sections.jsonl --out audit.jsonl
     -> audit.jsonl (semua penilaian) + audit_review.csv (hanya yang dinilai TIDAK logis)
  3) Buka audit_review.csv, isi kolom "keputusan":
       simpan  = Haiku keliru, bagian ini memang logis -> tetap dipakai
       (kosong / buang) = bagian dibuang dari kandidat benar
  4) python build_sft_perunsur.py plan ... --audit audit_review.csv   (gratis, tanpa API)
  5) lanjut gen_alasan_perunsur.py seperti biasa

Bisa dilanjutkan: sec_key yang sudah dinilai tidak dikirim lagi. Minta konfirmasi sebelum mengirim.
"""
import argparse
import csv
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from gen_alasan_perunsur import DEFAULT_MODEL, parse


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
            return {"sec_key": sec["sec_key"], "ok": True, "logis": ans["logis"], "tor_asal": sec["tor_asal"],
                    "unsur": sec["unsur"], "cuplikan": body[:400].replace("\n", " / "),
                    "alasan": str(ans.get("alasan", "")), "saran": str(ans.get("saran", "")), "tokens": usage}
        last = "format jawaban tidak valid"
        msgs = msgs + [{"role": "assistant", "content": txt},
                       {"role": "user", "content": "Balas HANYA dengan satu objek JSON sesuai format."}]
    return {"sec_key": sec["sec_key"], "ok": False, "issue": last, "tokens": usage}


def write_review(secs, results, path, old_review):
    prev = {}
    if old_review and os.path.exists(old_review):        # pertahankan keputusan yang sudah diisi
        raw = open(old_review, encoding="utf-8-sig").read()
        delim = ";" if raw.split("\n", 1)[0].count(";") > raw.split("\n", 1)[0].count(",") else ","
        for r in csv.DictReader(raw.splitlines(), delimiter=delim):
            prev[r["sec_key"]] = r.get("keputusan", "")
    rows = []
    for k, res in results.items():
        if res.get("ok") and res["logis"] is False:
            rows.append({"sec_key": k, "tor_asal": res["tor_asal"], "unsur": res["unsur"],
                         "alasan_haiku": res["alasan"], "cuplikan": res["cuplikan"], "keputusan": prev.get(k, "")})
    rows.sort(key=lambda r: (r["unsur"], r["tor_asal"]))
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["sec_key", "tor_asal", "unsur", "alasan_haiku", "cuplikan", "keputusan"],
                           delimiter=";")
        w.writeheader()
        w.writerows(rows)
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sections", required=True)
    ap.add_argument("--out", default="audit.jsonl")
    ap.add_argument("--review", default="audit_review.csv")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--effort", default="low", choices=["none", "low", "medium", "high"])
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()

    secs = [json.loads(l) for l in open(a.sections, encoding="utf-8")]
    results = {}
    if os.path.exists(a.out):
        for l in open(a.out, encoding="utf-8"):
            try:
                o = json.loads(l)
            except json.JSONDecodeError:
                continue
            if o.get("ok") or o["sec_key"] not in results:
                results[o["sec_key"]] = o
    todo = [s for s in secs if not results.get(s["sec_key"], {}).get("ok")]
    if a.limit:
        todo = todo[:a.limit]
    tin = sum(len(s["system"]) + len(s["user"]) for s in todo) / 3.3
    print(f"Bagian kandidat benar: {len(secs)}; sudah dinilai {len(secs) - len([s for s in secs if not results.get(s['sec_key'], {}).get('ok')])}; "
          f"AKAN DIKIRIM {len(todo)} (model {a.model}).")
    print(f"Perkiraan token: input ~{tin / 1e6:.2f} juta, output ~{400 * len(todo) / 1e6:.2f} juta.")
    if todo:
        if not a.yes and input("Lanjut kirim? [y/N] ").strip().lower() != "y":
            print("Dibatalkan, tidak ada yang dikirim.")
            todo = []
    if todo:
        key = os.environ.get("OPENROUTER_API_KEY")
        if not key:
            sys.exit("OPENROUTER_API_KEY belum di-set di environment.")
        from openai import OpenAI
        client = OpenAI(base_url="https://openrouter.ai/api/v1", api_key=key)
        lock, tok = threading.Lock(), [0, 0]
        with open(a.out, "a", encoding="utf-8") as f, ThreadPoolExecutor(a.workers) as ex:
            futs = [ex.submit(judge, client, a.model, s, a.effort) for s in todo]
            for i, fu in enumerate(as_completed(futs), 1):
                res = fu.result()
                with lock:
                    f.write(json.dumps(res, ensure_ascii=False) + "\n")
                    f.flush()
                    results[res["sec_key"]] = res
                    tok[0] += res["tokens"][0]
                    tok[1] += res["tokens"][1]
                if i % 25 == 0 or i == len(futs):
                    print(f"  {i}/{len(futs)}  token terpakai in {tok[0]:,} out {tok[1]:,}")
    rows = write_review(secs, results, a.review, a.review)
    done = [r for r in results.values() if r.get("ok")]
    from collections import Counter
    tot = Counter(r["unsur"] for r in done)
    neg = Counter(r["unsur"] for r in done if r["logis"] is False)
    print(f"\nDinilai {len(done)} bagian; Haiku menilai TIDAK logis: {sum(neg.values())}")
    for u in sorted(tot):
        print(f"   {u:34s} {neg[u]:4d} / {tot[u]:4d}")
    print(f"-> {a.review}: {len(rows)} baris untuk dicek (isi kolom keputusan: 'simpan' bila sebenarnya logis).")
    failed = sum(1 for r in results.values() if not r.get("ok"))
    if failed:
        print(f"{failed} bagian gagal dinilai; jalankan perintah yang sama untuk mencoba lagi.")


if __name__ == "__main__":
    main()
