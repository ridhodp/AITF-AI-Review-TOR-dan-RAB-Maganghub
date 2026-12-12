#!/usr/bin/env python3
"""Tulis alasan + saran per baris dataset per unsur dengan Claude Haiku (via OpenRouter).

Label (logis true/false) sudah ditetapkan oleh build_sft_perunsur.py; Haiku hanya menulis
penjelasannya. Setiap jawaban divalidasi: kutipan harus persis ada di isi bagian, saran kosong
bila logis, tidak membocorkan proses pembuatan data. Yang gagal diminta ulang (maks --retries).

  pip install openai
  set OPENROUTER_API_KEY lewat env var (jangan ditulis di file)
  python gen_alasan_perunsur.py --requests perunsur_out/alasan_requests.jsonl --out alasan.jsonl --limit 20
  python gen_alasan_perunsur.py --requests perunsur_out/alasan_requests.jsonl --out alasan.jsonl

Bisa dilanjutkan: key yang sudah ok di --out tidak dikirim lagi. Sebelum mengirim, skrip
menampilkan jumlah request & perkiraan token lalu meminta konfirmasi (lewati dengan --yes).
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

DEFAULT_MODEL = "anthropic/claude-haiku-5.5"   # slug OpenRouter; harga ~$0.10/M input, $0.50/M output (Nov 2026)

BANNED = re.compile(r"dihapus|penghapusan|dirusak|kerusakan sintetis|sintetis|ditukar|dimanipulasi|disimulasikan|"
                    r"\blabel\b|petunjuk|mode penyusunan|data latih|telah ditetapkan|sudah ditetapkan", re.I)
META = re.compile(r"temuan utama\s*:|tidak (?:diwajibkan|disyaratkan|wajib)|dinilai langsung terhadap", re.I)
RO_MISSING_CLAIM = re.compile(r"rincian output\s+(?:juga\s+)?(?:tidak|belum)\s+(?:ditemukan|tercantum|tertulis|tersedia)"
                              r"|(?:kegiatan|nama kegiatan) dan rincian output (?:tidak|belum)", re.I)
QUOTE_RX = re.compile(r"[\"“”]([^\"“”]{3,200})[\"“”]")
SINGLE_QUOTE_RX = re.compile(r"(?<![A-Za-z])['‘]([^'‘’]{12,200})['’](?![A-Za-z])")

ALASAN_GAYA = [
    "Kalimat pertama alasan langsung menyatakan apakah kriteria terpenuhi dan mengapa (tanpa label seperti 'Temuan utama:').",
    "Awali alasan dengan kutipan bukti dari isi bagian, lalu jelaskan maknanya.",
    "Awali alasan dengan menyebut apa yang dibahas bagian ini, lalu kaitkan dengan kriteria.",
    "Awali alasan dengan menyebut apa yang ada dan apa yang tidak ada terkait kriteria.",
]
SARAN_AWAL = ["Cantumkan", "Lengkapi", "Uraikan", "Sebutkan", "Tambahkan", "Perjelas", "Isi bagian ini dengan",
              "Sertakan", "Jelaskan", "Rinci"]


def section_of(user: str) -> str:
    m = re.search(r"^Bagian:[^\n]*\n", user, re.M)
    return user[m.end():] if m else user


def norm(s: str) -> str:
    s = s.replace("<br>", " ").replace("|", " ")
    s = re.sub(r"[“”\"'‘’]", "", s)
    s = re.sub(r"\s+", " ", s).strip().lower()
    return s.strip(" .,;:")


def words(s: str) -> int:
    return len(re.findall(r"[A-Za-z0-9]{2,}", s))


def check(ans, req):
    if not isinstance(ans, dict):
        return ["jawaban bukan objek JSON"]
    iss = []
    al, sr, lg = ans.get("alasan"), ans.get("saran"), ans.get("logis")
    if not isinstance(al, str) or not 40 <= len(al) <= 700:
        iss.append("alasan harus 1-3 kalimat (40-700 karakter)")
        return iss
    if lg is not req["logis"]:
        iss.append(f"nilai logis harus {str(req['logis']).lower()}")
    if BANNED.search(al) or (isinstance(sr, str) and BANNED.search(sr)):
        iss.append("jangan menyebut proses pembuatan/pengubahan isi (dihapus, ditukar, sintetis, label, petunjuk)")
    hdr_ro = re.search(r"^Rincian Output:\s*(.*)$", req["user"], re.M)
    if hdr_ro and "(tidak ditemukan)" not in hdr_ro.group(1) and RO_MISSING_CLAIM.search(al):
        iss.append("Rincian Output tercantum di identitas; jangan menyebut Rincian Output tidak ditemukan")
    if META.search(al):
        iss.append("jangan memakai label seperti 'Temuan utama:' dan jangan mengulang aturan penilaian "
                   "(mis. 'tidak diwajibkan', 'dinilai langsung terhadap')")
    sec = section_of(req["user"])
    segs = [norm(x) for x in re.split(r"\n|\|", sec.replace("<br>", "\n")) if x.strip()]
    nsec = norm(sec)
    qs = QUOTE_RX.findall(al)
    for q in qs:
        nq = norm(q)
        if words(q) < 2 or not nq:
            continue
        if nq not in nsec:
            iss.append(f'kutipan "{q[:60]}" tidak persis ada di isi bagian; kutip persis kata-kata dari isi bagian')
        elif not any(nq in sg for sg in segs):
            iss.append(f'kutipan "{q[:60]}" menggabungkan beberapa sel/baris; kutip dari satu sel atau satu kalimat saja')
    meaningful = words(re.sub(r"[^\w\s]", " ", sec)) >= 12 and req["metode"] not in ("SIMBOL", "KOSONG")
    if meaningful and not qs:
        iss.append('sertakan minimal satu kutipan persis 5-10 kata dari isi bagian dalam tanda kutip ganda "..."')
    if SINGLE_QUOTE_RX.search(al):
        iss.append('gunakan tanda kutip ganda "..." untuk kutipan, bukan kutip tunggal')
    if req["logis"]:
        if sr not in ("", None):
            iss.append('saran harus "" karena bagian logis')
    else:
        if not isinstance(sr, str) or not 15 <= len(sr) <= 320:
            iss.append("saran harus satu kalimat perbaikan (15-320 karakter)")
        elif len(re.findall(r"[.!?](?:\s|$)", sr.strip())) > 1:
            iss.append("saran hanya satu kalimat")
    return iss


def build_messages(req):
    h = int(hashlib.sha1(req["key"].encode()).hexdigest(), 16)
    gaya = ALASAN_GAYA[h % len(ALASAN_GAYA)]
    lg = "true" if req["logis"] else "false"
    extra = [
        "",
        "--- Catatan untuk penulis jawaban (jangan disebut di jawaban) ---",
        f"Keputusan untuk bagian ini sudah pasti: \"logis\": {lg}. Tulis alasan yang mendukung keputusan itu "
        "berdasarkan isi bagian apa adanya.",
    ]
    if req.get("hint"):
        extra.append(f"Masalah pada bagian ini: {req['hint']}")
    extra += [
        "Tulis seolah Anda menilai dokumen asli: jangan menyebut bahwa isi dihapus, ditukar, diubah, atau dibuat-buat, "
        "dan jangan menyebut kata 'catatan', 'petunjuk', atau 'label'.",
        "Jangan mengulang aturan penilaian di jawaban (mis. 'RAB tidak diwajibkan', 'Rincian Output tertulis sehingga "
        "dinilai ...'); sebut keterbatasan Rincian Output hanya bila nilainya (tidak ditemukan).",
        "Kutipan bukti harus disalin persis (huruf demi huruf) dari isi bagian, dari satu kalimat atau satu sel tabel "
        "saja (jangan menggabungkan isi beberapa sel). Bila isi bagian hanya penanda kosong "
        "atau karakter acak, sebutkan hal itu tanpa perlu kutipan panjang.",
        gaya,
    ]
    if not req["logis"]:
        awal = SARAN_AWAL[(h // 7) % len(SARAN_AWAL)]
        extra.append(f"Saran: satu kalimat yang spesifik untuk kegiatan/Rincian Output TOR ini (sebut objeknya), "
                     f"bukan kalimat umum; mulai dengan kata \"{awal}\".")
    if req.get("variant", 0):
        extra.append("Gunakan susunan kalimat dan kutipan yang berbeda dari jawaban yang paling umum.")
    return [{"role": "system", "content": req["system"] + "\n" + "\n".join(extra)},
            {"role": "user", "content": req["user"]}]


def parse(txt: str):
    t = txt.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    m = re.search(r"\{.*\}", t, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


def one(client, model, req, retries, temperature, effort):
    msgs = build_messages(req)
    last, usage = [], [0, 0]
    for att in range(1, retries + 2):
        try:
            kw = {"model": model, "messages": msgs, "max_tokens": 1500}
            if temperature is not None:          # Haiku 5.5 menolak temperature non-default -> default tidak dikirim
                kw["temperature"] = temperature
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
            return {"key": req["key"], "ok": True, "alasan": ans["alasan"].strip(),
                    "saran": "" if req["logis"] else ans["saran"].strip(), "model": model,
                    "attempts": att, "tokens": usage}
        msgs = msgs + [{"role": "assistant", "content": txt},
                       {"role": "user", "content": "Perbaiki jawaban: " + "; ".join(last) +
                        ". Balas HANYA dengan satu objek JSON."}]
    return {"key": req["key"], "ok": False, "issues": last, "model": model, "tokens": usage}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--requests", required=True)
    ap.add_argument("--out", default="alasan.jsonl")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--retries", type=int, default=2, help="permintaan ulang bila validasi gagal")
    ap.add_argument("--temperature", type=float, default=None,
                    help="jangan diisi untuk Haiku 5.5 (menolak temperature non-default)")
    ap.add_argument("--effort", default="low", choices=["none", "low", "medium", "high"],
                    help="tingkat berpikir model; 'none' = parameter tidak dikirim")
    ap.add_argument("--limit", type=int, default=0, help="kirim hanya N request (uji coba)")
    ap.add_argument("--skip_failed", action="store_true", help="jangan kirim ulang key yang dulu gagal")
    ap.add_argument("--yes", action="store_true", help="tanpa konfirmasi")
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
                # jawaban lama dicek ulang dengan aturan validasi terbaru
                if r is None or not check({"alasan": o["alasan"], "logis": r["logis"], "saran": o["saran"]}, r):
                    done.add(o["key"])
                    stale.discard(o["key"])
                else:
                    stale.add(o["key"])
            else:
                failed.add(o["key"])
    stale -= done
    failed -= done
    if stale:
        print(f"{len(stale)} jawaban lama tidak lolos aturan validasi terbaru -> dibuat ulang.")
    todo = [r for r in reqs if r["key"] not in done and not (a.skip_failed and r["key"] in failed)]
    # urutkan: campur unsur & label agar uji coba --limit sudah mewakili semua jenis
    todo.sort(key=lambda r: hashlib.sha1(r["key"].encode()).hexdigest())
    if a.limit:
        todo = todo[:a.limit]
    tin = sum(len(r["system"]) + len(r["user"]) for r in todo) / 3.3 + 350 * len(todo)
    print(f"Request total {len(reqs)}: sudah ok {len(done)}, pernah gagal {len(failed)}, "
          f"AKAN DIKIRIM {len(todo)} (model {a.model}).")
    print(f"Perkiraan token: input ~{tin / 1e6:.2f} juta, output ~{400 * len(todo) / 1e6:.2f} juta "
          f"(+ request ulang bila validasi gagal).")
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
        futs = [ex.submit(one, client, a.model, r, a.retries, a.temperature, a.effort) for r in todo]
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
                print(f"  {i}/{len(futs)}  ok {ok}  gagal {bad}  token terpakai in {tok[0]:,} out {tok[1]:,}")
    print(f"Selesai: ok {ok}, gagal {bad}. Token terpakai: input {tok[0]:,}, output {tok[1]:,}.")
    if bad:
        print("Yang gagal bisa dicoba lagi dengan menjalankan perintah yang sama (atau --skip_failed untuk melewatinya).")


if __name__ == "__main__":
    main()
