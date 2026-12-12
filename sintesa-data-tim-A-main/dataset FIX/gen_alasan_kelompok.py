#!/usr/bin/env python3
"""Tulis alasan + saran untuk dataset FORMAT KELOMPOK (beberapa butir per baris) dengan Claude Haiku via OpenRouter.

Label tiap butir sudah ditetapkan oleh build_sft_kelompok.py; Haiku hanya menulis alasan/saran.
Validasi per butir: kunci & urutan butir sesuai, logis sesuai label, kutipan bertanda petik tunggal '...'
persis ada di isi bagian, saran "" bila logis, satu kalimat bila tidak logis, tidak membocorkan proses.

  python gen_alasan_kelompok.py --requests kelompok_out/alasan_requests.jsonl --out alasan_kelompok.jsonl --limit 20
  python gen_alasan_kelompok.py --requests kelompok_out/alasan_requests.jsonl --out alasan_kelompok.jsonl
Bisa dilanjutkan; jawaban lama dicek ulang dengan aturan terbaru. Minta konfirmasi sebelum mengirim.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

DEFAULT_MODEL = "anthropic/claude-haiku-5.5"
BANNED = re.compile(r"dihapus|penghapusan|dirusak|sintetis|ditukar|dimanipulasi|disimulasikan|\blabel\b|petunjuk|"
                    r"catatan penulis|data latih|sudah ditetapkan|telah ditetapkan|temuan utama\s*:|kutipan bukti\s*:", re.I)
QUOTE = re.compile(r"(?<![A-Za-z])'([^']{3,220})'(?![A-Za-z])")
DQUOTE = re.compile(r"[\"“”]([^\"“”]{8,220})[\"“”]")
SARAN_AWAL = ["Cantumkan", "Lengkapi", "Uraikan", "Sebutkan", "Tambahkan", "Perjelas", "Sertakan", "Jelaskan", "Rinci",
              "Isi"]


def norm(s):
    s = s.replace("<br>", " ").replace("|", " ")
    s = re.sub(r"[\"'“”‘’]", "", s)
    return re.sub(r"\s+", " ", s).strip().lower().strip(" .,;:")


def nwords(s):
    return len(re.findall(r"[A-Za-z0-9]{2,}", s))


def sections(req):
    """isi per butir untuk cek kutipan: anak -> teks sub-bagiannya (perkiraan), induk/tunggal -> seluruh isi bagian"""
    body = req["user"].split("\nBagian: ", 1)[1].split("\n", 1)[1] if "\nBagian: " in req["user"] else req["user"]
    return body.split("\n\nData Pembanding RAB", 1)[0]          # blok pembanding RAB bukan isi TOR -> bukan sumber kutipan


_ENG_RX = re.compile(r"however|placeholder|heading|masking|therefore|because|although", re.I)
_OK_WORDS = {"tertera", "tertentu", "tertutup", "tertulis", "tertuju"}


def typo_words(text, body):
    """Kata janggal di alasan/saran yang tidak ada di isi TOR: huruf awal ganda (bbagian), suku kata berulang
    (terstersedia), atau kata Inggris umum."""
    src = set(re.findall(r"[a-z]+", body.lower()))
    bad = []
    for w in re.findall(r"[A-Za-z]+", text):
        lw = w.lower()
        if lw in src or w.isupper() or lw in _OK_WORDS:          # singkatan (PP, PPK, RRI) dan kata baku yang mirip pola
            continue
        if re.match(r"([b-df-hj-np-tv-z])\1", lw) or re.search(r"([a-z]{3,})\1", lw) or _ENG_RX.search(lw):
            bad.append(w)
    return bad


def check(ans, req):
    if not isinstance(ans, dict):
        return ["jawaban bukan objek JSON"]
    _body_typo = sections(req)
    _typo = [w for v in ans.values() if isinstance(v, dict)
             for w in typo_words(str(v.get("alasan", "")) + " " + str(v.get("saran", "")), _body_typo)]
    if _typo:
        return [f"ada salah ketik atau kata tidak baku: {', '.join(sorted(set(_typo)))}; tulis ulang dengan ejaan yang benar"]
    codes = list(req["labels"])
    iss = []
    if list(ans) != codes:
        iss.append(f"kunci JSON harus persis dan berurutan: {codes}")
    body = sections(req)
    nbody = norm(body)
    segs = [norm(x) for x in re.split(r"\n|\|", body) if x.strip()]
    meaningful = nwords(re.sub(r"[^\w\s]", " ", body)) >= 12
    for c in codes:
        it = ans.get(c)
        if not isinstance(it, dict):
            iss.append(f"{c}: harus objek {{logis, alasan, saran}}")
            continue
        lab = req["labels"][c]
        al, sr = it.get("alasan"), it.get("saran")
        if it.get("logis") is not lab:
            iss.append(f"{c}: logis harus {str(lab).lower()}")
        if not isinstance(al, str) or not 25 <= len(al) <= 700:
            iss.append(f"{c}: alasan 1-3 kalimat")
            continue
        if BANNED.search(al) or (isinstance(sr, str) and BANNED.search(sr)):
            iss.append(f"{c}: jangan menyebut proses pembuatan/pengubahan isi atau label")
        if DQUOTE.search(al):
            iss.append(f"{c}: kutipan pakai petik tunggal '...', bukan petik ganda")
        qs = QUOTE.findall(al)
        for q in qs:
            nq = norm(q)
            if nwords(q) < 2 or not nq:
                continue
            if nq not in nbody:
                iss.append(f"{c}: kutipan '{q[:50]}' tidak persis ada di isi bagian")
            elif not any(nq in sg for sg in segs):
                iss.append(f"{c}: kutipan '{q[:50]}' menggabungkan beberapa sel/baris")
        is_parent = req["metode"].get(c) == "INDUK"
        if not is_parent and lab and meaningful and not qs:
            iss.append(f"{c}: sertakan kutipan bukti 5-10 kata dalam petik tunggal '...'")
        if lab:
            if sr not in ("", None):
                iss.append(f"{c}: saran harus \"\" karena logis")
        elif not isinstance(sr, str) or not 15 <= len(sr) <= 320:
            iss.append(f"{c}: saran satu kalimat perbaikan")
        elif len(re.findall(r"[.!?](?:\s|$)", sr.strip())) > 1:
            iss.append(f"{c}: saran hanya satu kalimat")
    return iss


def build_messages(req):
    h = int(hashlib.sha1(req["key"].encode()).hexdigest(), 16)
    lines = ["", "--- Catatan untuk penulis jawaban (jangan disebut di jawaban) ---",
             "Keputusan setiap butir sudah pasti; tulis alasan yang mendukungnya berdasarkan isi bagian apa adanya:"]
    for i, (c, lab) in enumerate(req["labels"].items()):
        hint = req["hints"].get(c, "")
        lines.append(f"- {c}: logis {str(lab).lower()}" + (f" (masalah: {hint})" if hint else ""))
    lines += [
        "Untuk butir induk (I.M.1 / I.O.1): jelaskan berdasarkan kondisi sub-bagiannya.",
        "Tulis seolah menilai dokumen asli: jangan menyebut isi dihapus, ditukar, diubah, atau dibuat-buat; "
        "jangan menyebut kata 'catatan', 'petunjuk', atau 'label'.",
        "Kutipan bukti disalin persis dari isi bagian, dari satu kalimat atau satu sel tabel, diapit petik tunggal '...'. "
        "Bila isi hanya penanda kosong atau karakter acak, sebutkan itu tanpa kutipan panjang.",
    ]
    bad = [c for c, lab in req["labels"].items() if not lab]
    if bad:
        awal = SARAN_AWAL[(h // 7) % len(SARAN_AWAL)]
        lines.append(f"Saran untuk butir tidak logis: satu kalimat spesifik untuk kegiatan ini (sebut objeknya), "
                     f"bukan kalimat umum; variasikan awal kalimat (misalnya diawali \"{awal}\").")
    return [{"role": "system", "content": req["system"] + "\n" + "\n".join(lines)},
            {"role": "user", "content": req["user"]}]


def parse(txt):
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt.strip())
    m = re.search(r"\{.*\}", t, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


def one(client, model, req, retries, effort):
    msgs = build_messages(req)
    last, usage = [], [0, 0]
    for att in range(1, retries + 2):
        try:
            kw = {"model": model, "messages": msgs, "max_tokens": 2500}
            if effort != "none":
                kw["extra_body"] = {"reasoning": {"effort": effort}}
            r = client.chat.completions.create(**kw)
        except Exception as e:  # noqa: BLE001
            last = [f"API error: {e}"]
            time.sleep(min(30, 3 * att))
            continue
        if getattr(r, "usage", None):
            usage[0] += r.usage.prompt_tokens or 0
            usage[1] += r.usage.completion_tokens or 0
        txt = r.choices[0].message.content or ""
        ans = parse(txt)
        last = check(ans, req)
        if not last:
            items = {c: {"logis": req["labels"][c], "alasan": ans[c]["alasan"].strip(),
                         "saran": "" if req["labels"][c] else ans[c]["saran"].strip()} for c in req["labels"]}
            return {"key": req["key"], "ok": True, "items": items, "model": model, "attempts": att, "tokens": usage}
        msgs = msgs + [{"role": "assistant", "content": txt},
                       {"role": "user", "content": "Perbaiki jawaban: " + "; ".join(last[:6]) +
                        ". Balas HANYA dengan satu objek JSON."}]
    return {"key": req["key"], "ok": False, "issues": last, "model": model, "tokens": usage}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--requests", required=True)
    ap.add_argument("--out", default="alasan_kelompok.jsonl")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--retries", type=int, default=2)
    ap.add_argument("--effort", default="low", choices=["none", "low", "medium", "high"])
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--skip_failed", action="store_true")
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()
    reqs = [json.loads(l) for l in open(a.requests, encoding="utf-8")]
    by_key = {r["key"]: r for r in reqs}
    done, failed, stale = set(), set(), set()
    if os.path.exists(a.out):
        for l in open(a.out, encoding="utf-8"):
            try:
                o = json.loads(l)
            except json.JSONDecodeError:
                continue
            if o.get("ok"):
                r = by_key.get(o["key"])
                if r is None or not check(o["items"], r):
                    done.add(o["key"])
                    stale.discard(o["key"])
                else:
                    stale.add(o["key"])
            else:
                failed.add(o["key"])
    stale -= done
    failed -= done
    if stale:
        print(f"{len(stale)} jawaban lama tidak lolos aturan terbaru -> dibuat ulang.")
    todo = [r for r in reqs if r["key"] not in done and not (a.skip_failed and r["key"] in failed)]
    todo.sort(key=lambda r: hashlib.sha1(r["key"].encode()).hexdigest())
    if a.limit:
        todo = todo[:a.limit]
    tin = sum(len(r["system"]) + len(r["user"]) for r in todo) / 3.3 + 450 * len(todo)
    print(f"Request total {len(reqs)}: sudah ok {len(done)}, pernah gagal {len(failed)}, AKAN DIKIRIM {len(todo)} "
          f"(model {a.model}).")
    print(f"Perkiraan token: input ~{tin / 1e6:.2f} juta, output ~{700 * len(todo) / 1e6:.2f} juta "
          f"(~${tin / 1e6 * 0.1 + 700 * len(todo) / 1e6 * 0.5:.2f}).")
    if not todo:
        return
    if not a.yes and input("Lanjut kirim? [y/N] ").strip().lower() != "y":
        print("Dibatalkan, tidak ada yang dikirim.")
        return
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        sys.exit("OPENROUTER_API_KEY belum di-set di environment.")
    from openai import OpenAI
    client = OpenAI(base_url="https://openrouter.ai/api/v1", api_key=key)
    lock = threading.Lock()
    ok = bad = 0
    tok = [0, 0]
    with open(a.out, "a", encoding="utf-8") as f, ThreadPoolExecutor(a.workers) as ex:
        futs = [ex.submit(one, client, a.model, r, a.retries, a.effort) for r in todo]
        for i, fu in enumerate(as_completed(futs), 1):
            res = fu.result()
            with lock:
                f.write(json.dumps(res, ensure_ascii=False) + "\n")
                f.flush()
                ok += res["ok"]
                bad += not res["ok"]
                tok[0] += res["tokens"][0]
                tok[1] += res["tokens"][1]
            if i % 25 == 0 or i == len(futs):
                print(f"  {i}/{len(futs)}  ok {ok}  gagal {bad}  token in {tok[0]:,} out {tok[1]:,}")
    print(f"Selesai: ok {ok}, gagal {bad}. Token terpakai: input {tok[0]:,}, output {tok[1]:,}.")


if __name__ == "__main__":
    main()