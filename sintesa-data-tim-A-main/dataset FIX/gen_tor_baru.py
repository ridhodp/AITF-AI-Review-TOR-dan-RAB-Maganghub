#!/usr/bin/env python3
"""Generate TOR sintetis BARU (topik unik) untuk dataset format kelompok, via OpenRouter.

Hasilnya file jsonl format sintetis tim (6 baris per TOR: Latar Belakang, Strategi Pencapaian Keluaran,
Penerima Manfaat, Kurun Waktu, Biaya, Manajemen Risiko) TANPA completion. Alasan ditulis belakangan oleh
gen_alasan_kelompok.py, sama seperti baris rusak, jadi gayanya seragam.

Langkah:
  1) topik  : daftar topik unik (kegiatan, RO, volume) per sel unit kerja x jenis RO.
              Ditolak bila namanya mirip topik yang sudah ada (file sintetis lama + topik baru).
  2) tor    : satu TOR lengkap per topik, gaya penulisan diacak per TOR (metode, format tahapan/risiko/biaya,
              panjang, tahun). Tiap bagian dicek dengan cek kriteria builder (criterion_ok) dan dicek
              kemiripan dengan TOR lama & TOR baru lain; gagal -> diminta perbaiki / dibuang.
  3) cek    : cek file sintetis apa pun (mis. buatan manual tim) terhadap file lama: duplikat persis,
              kegiatan sama/mirip, bagian hampir identik. Menulis file bersih + laporan.

Contoh (PowerShell: $env:OPENROUTER_API_KEY="sk-or-..."):
  python gen_tor_baru.py topik --lama sintetis/*.jsonl --state tor_baru --n 700 --models anthropic/claude-haiku-5.5 google/gemini-3.5-flash-lite --limit_calls 3
  python gen_tor_baru.py topik --lama sintetis/*.jsonl --state tor_baru --n 700 --models anthropic/claude-haiku-5.5 google/gemini-3.5-flash-lite
  python gen_tor_baru.py tor   --lama sintetis/*.jsonl --state tor_baru --models anthropic/claude-haiku-5.5 google/gemini-3.5-flash-lite --limit 10
  python gen_tor_baru.py tor   --lama sintetis/*.jsonl --state tor_baru --models anthropic/claude-haiku-5.5 google/gemini-3.5-flash-lite
  -> tor_baru/sintetis_baru/<model>.jsonl  (masukkan ke --sintetis build_sft_kelompok.py plan bersama file lama)
  python gen_tor_baru.py cek --lama sintetis/*.jsonl --baru file_manual.jsonl --out file_manual_bersih.jsonl

Semua langkah bisa dilanjutkan (yang sudah jadi tidak dikirim ulang) dan minta konfirmasi [y/N] sebelum kirim.
"""
from __future__ import annotations

import argparse
import contextlib
import glob
import hashlib
import io
import json
import os
import random
import re
import sys
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import build_sft_kelompok as bk
import build_sft_perunsur as bp

# ---------------------------------------------------------------------------
# ruang topik
UNIT_KOMDIGI = [
    "Sekretariat Jenderal Kementerian Komunikasi dan Digital",
    "Inspektorat Jenderal Kementerian Komunikasi dan Digital",
    "Direktorat Jenderal Infrastruktur Digital",
    "Direktorat Jenderal Ekosistem Digital",
    "Direktorat Jenderal Komunikasi Publik dan Media",
    "Direktorat Jenderal Pengawasan Ruang Digital",
    "Direktorat Jenderal Teknologi Pemerintah Digital",
    "Badan Pengembangan Sumber Daya Manusia Komunikasi dan Digital",
    "Badan Aksesibilitas Telekomunikasi dan Informasi (BAKTI)",
]
TUGAS_UNIT = {   # fokus umum tugas unit, supaya topik sesuai unitnya
    "Sekretariat Jenderal Kementerian Komunikasi dan Digital":
        "perencanaan, keuangan, hukum dan regulasi internal, kepegawaian, kerja sama, data dan informasi, umum dan BMN",
    "Inspektorat Jenderal Kementerian Komunikasi dan Digital":
        "pengawasan intern: audit, reviu, evaluasi, pemantauan tindak lanjut, zona integritas, pencegahan korupsi internal",
    "Direktorat Jenderal Infrastruktur Digital":
        "telekomunikasi, spektrum frekuensi radio dan orbit satelit, jaringan, perizinan dan standar perangkat",
    "Direktorat Jenderal Ekosistem Digital":
        "ekonomi digital, industri dan startup digital, kecerdasan artifisial, ekosistem data, talenta dan adopsi teknologi oleh pelaku usaha",
    "Direktorat Jenderal Komunikasi Publik dan Media":
        "komunikasi publik pemerintah, diseminasi informasi, kehumasan, media, penyiaran dan konten publik",
    "Direktorat Jenderal Pengawasan Ruang Digital":
        "pengawasan ruang digital: konten ilegal/negatif, penyelenggara sistem elektronik, perlindungan pengguna, judi daring, hoaks",
    "Direktorat Jenderal Teknologi Pemerintah Digital":
        "SPBE, pusat data nasional, aplikasi dan layanan pemerintah digital, interoperabilitas, keamanan sistem pemerintah",
    "Badan Pengembangan Sumber Daya Manusia Komunikasi dan Digital":
        "pelatihan dan sertifikasi kompetensi digital, beasiswa, penelitian dan pengembangan SDM digital",
    "Badan Aksesibilitas Telekomunikasi dan Informasi (BAKTI)":
        "akses telekomunikasi dan internet di wilayah 3T: BTS, satelit, akses internet layanan publik",
}
SATUAN_RO = {   # kata benda utama RO -> kata yang harus ada di satuan
    "laporan": {"laporan"}, "dokumen": {"dokumen"}, "rekomendasi": {"rekomendasi"}, "aplikasi": {"aplikasi"},
    "sistem": {"sistem", "aplikasi"}, "modul": {"modul"}, "pedoman": {"dokumen", "pedoman"},
    "rancangan": {"rancangan", "dokumen"}, "nspk": {"nspk", "dokumen"}, "dashboard": {"dashboard", "sistem", "aplikasi"},
    "peta": {"peta", "dokumen"}, "kajian": {"kajian", "dokumen"}, "naskah": {"naskah", "dokumen"},
}
RO_GANDA = re.compile(r"\b(?:dokumen|laporan|modul|aplikasi|sistem|pedoman|rekomendasi|naskah|peta)\b.*\b(?:dan|serta)\s+"
                      r"(?:dokumen|laporan|modul|aplikasi|sistem|pedoman|rekomendasi|naskah|peta|sk|sop)\b", re.I)


def topik_ok(t):
    """-> None bila topik layak, atau alasan penolakan"""
    ro, sat = t["rincian_output"].strip().lower(), t["satuan"].strip().lower()
    if RO_GANDA.search(ro):
        return "RO berisi dua keluaran"
    head = re.findall(r"[a-z]+", ro)[:1]
    if head and head[0] in SATUAN_RO and not any(w in sat for w in SATUAN_RO[head[0]]):
        return "satuan tidak sesuai RO"
    sw = re.findall(r"[a-z]+", sat)[:1]
    if sw and sw[0] in SATUAN_RO and sw[0] not in ro and not (head and head[0] in SATUAN_RO):
        return "satuan tidak sesuai RO"
    return None


UNIT_LAIN = [
    "Kementerian Kesehatan", "Kementerian Pendidikan Dasar dan Menengah", "Kementerian Pertanian",
    "Kementerian Kelautan dan Perikanan", "Kementerian Perhubungan", "Badan Pusat Statistik",
    "Badan Nasional Penanggulangan Bencana", "Kementerian Dalam Negeri", "Kementerian Ketenagakerjaan",
    "Kementerian Sosial", "Kementerian Pariwisata", "Badan Meteorologi, Klimatologi, dan Geofisika",
    "Kementerian Agraria dan Tata Ruang/BPN", "Kementerian Koperasi", "Kementerian Pemberdayaan Perempuan dan Perlindungan Anak",
    "Badan Siber dan Sandi Negara", "Arsip Nasional Republik Indonesia", "Kementerian Desa dan Pembangunan Daerah Tertinggal",
]
JENIS_RO = [
    ("norma/standar/prosedur/kriteria (NSPK) atau rancangan regulasi", ["dokumen", "rancangan peraturan", "NSPK"]),
    ("rekomendasi kebijakan berbasis kajian", ["rekomendasi kebijakan", "dokumen kajian"]),
    ("pembangunan atau pengembangan sistem informasi/aplikasi", ["sistem informasi", "aplikasi", "modul"]),
    ("operasional dan pemeliharaan sistem atau infrastruktur TIK", ["layanan", "sistem", "lokasi"]),
    ("penyediaan infrastruktur/prasarana (jaringan, perangkat, lokasi)", ["lokasi", "unit", "titik", "desa"]),
    ("layanan publik, perizinan, atau sertifikasi", ["layanan", "izin", "sertifikat", "permohonan"]),
    ("pengawasan, pemantauan, atau penegakan ketentuan", ["laporan", "objek pengawasan", "penyelenggara", "rekomendasi"]),
    ("pelatihan dan peningkatan kompetensi SDM", ["orang", "peserta", "angkatan"]),
    ("sosialisasi, diseminasi, kampanye, atau literasi publik", ["kegiatan", "konten", "kabupaten/kota", "orang"]),
    ("fasilitasi dan pembinaan lembaga/pelaku usaha/komunitas", ["lembaga", "pelaku usaha", "komunitas", "UMKM"]),
    ("pengumpulan data, survei, indeks, atau statistik", ["dokumen", "data", "laporan", "indeks"]),
    ("kerja sama dan koordinasi antarinstansi/internasional", ["kesepakatan", "dokumen", "forum", "kegiatan"]),
    ("bantuan pemerintah atau hibah", ["lembaga", "paket", "penerima"]),
    ("pemantauan dan evaluasi program", ["laporan", "dokumen evaluasi", "rekomendasi"]),
]

GAYA = {
    "metode": ["swakelola oleh unit sendiri", "swakelola bersama instansi lain", "kontraktual melalui penyedia (pengadaan)",
               "kontraktual dengan jasa konsultansi", "kombinasi swakelola dan kontraktual (sebutkan bagian mana)",
               "kontraktual melalui e-katalog", "kontraktual melalui tender/seleksi"],
    "tahapan": ["tabel tahapan dengan kolom bulan (Jan..Des) yang ditandai X/v",
                "daftar bernomor tahapan, masing-masing dengan bulan atau triwulan pelaksanaannya",
                "paragraf berurutan yang menyebut bulan tiap tahap",
                "tabel tahapan dengan kolom 'Tahapan' dan 'Waktu Pelaksanaan'"],
    "risiko": ["tabel kolom Risiko | Penyebab | Dampak | Mitigasi (2-5 baris)",
               "tabel kolom No | Nama Risiko | Strategi Antisipasi | Sumber Daya yang Dibutuhkan | Jangka Waktu",
               "daftar bernomor risiko beserta penanganannya", "paragraf singkat yang menyebut 1-3 risiko dan mitigasinya"],
    "biaya": ["satu-dua kalimat menyebut total biaya Rp dan sumber dana (DIPA/RM/PNBP/BLU)",
              "kalimat total biaya + tabel ringkas komponen biaya dengan nominal Rp",
              "kalimat total biaya dalam angka dan terbilang, merujuk RAB terlampir"],
    "dasar_hukum": ["daftar bernomor 3-6 peraturan", "daftar huruf (a, b, c) 4-9 peraturan termasuk pasal",
                    "paragraf pendek yang menyebut 1-3 peraturan"],
    "panjang": ["ringkas (bagian-bagian pendek, gaya TOR satker kecil)", "sedang", "rinci (bagian cukup panjang)"],
    "penerima": ["daftar penerima manfaat internal dan eksternal", "paragraf yang menyebut penerima dan manfaatnya",
                 "satu-dua kalimat singkat menyebut penerima utama",
                 "daftar penerima yang relevan saja (internal dan/atau eksternal sesuai sifat kegiatan)"],
    "kurun": ["rentang bulan dan tahun anggaran", "lama pelaksanaan dalam bulan/hari", "per triwulan hingga akhir tahun"],
    "pembuka": [True, False, False],   # paragraf pengantar sebelum sub-bagian pertama
}
TAHUN = ["2025", "2026", "2026", "2027", "2027"]

SECS = ["Dasar Hukum", "Gambaran Umum", "Metode Pelaksanaan", "Tahapan dan Waktu Pelaksanaan", "Penerima Manfaat",
        "Kurun Waktu Pencapaian Keluaran", "Biaya yang Diperlukan", "Manajemen Risiko"]
UID_OF = {v: k for k, v in bp.UNSUR.items()}


# ---------------------------------------------------------------------------
def norm_name(s):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", s.lower())).strip()


STOP = set("dan di ke dari yang untuk pada dalam bagi serta atau dengan melalui terhadap oleh sebagai the".split())


def name_tokens(s):
    return {w for w in norm_name(s).split() if w not in STOP and len(w) > 2}


def jac(a, b):
    return len(a & b) / len(a | b) if a and b else 0.0


def shingles(t, k=5):
    w = re.findall(r"\w+", t.lower())
    return {" ".join(w[i:i + k]) for i in range(max(1, len(w) - k + 1))}


def load_lama(paths):
    """-> (kegiatan list, {uid: [shingle sets]}, system prompt kanonik per kelompok)"""
    files = [p for pat in paths for p in glob.glob(pat)] or paths
    with contextlib.redirect_stdout(io.StringIO()):
        canon, docs, _ = bk.load_sintetis(files)
    names = [d["ctx"]["kegiatan"] for d in docs]
    secs = defaultdict(list)
    for d in docs:
        for u, b in d["secs"].items():
            if u != "I.M.2" and len(b) >= 150:
                secs[u].append(shingles(b))
    return names, secs, canon, files


def client_or_exit():
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        sys.exit("Set OPENROUTER_API_KEY dulu (jangan ditulis di file).")
    from openai import OpenAI
    return OpenAI(base_url="https://openrouter.ai/api/v1", api_key=key)


EFFORT = "low"


def chat(client, model, msgs, max_tokens, temperature=1.0):
    """-> (teks, (token_in, token_out), finish_reason)"""
    for att in range(4):
        try:
            kw = {"model": model, "messages": msgs, "max_tokens": max_tokens, "temperature": temperature}
            if EFFORT != "none":
                kw["extra_body"] = {"reasoning": {"effort": EFFORT}}
            r = client.chat.completions.create(**kw)
            u = getattr(r, "usage", None)
            return ((r.choices[0].message.content or ""),
                    ((u.prompt_tokens or 0) if u else 0, (u.completion_tokens or 0) if u else 0),
                    r.choices[0].finish_reason or "")
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(min(30, 4 * (att + 1)))
    raise RuntimeError(f"API error: {err}")


def parse_json(txt):
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt.strip())
    m = re.search(r"[\[{].*[\]}]", t, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


def topik_list(j):
    """terima array langsung, atau objek yang berisi array (mis. {"topik": [...]})"""
    if isinstance(j, list):
        return j
    if isinstance(j, dict):
        for v in j.values():
            if isinstance(v, list):
                return v
    return None


def log_gagal(st, rec):
    with open(Path(st) / "gagal_mentah.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def confirm(msg, yes):
    print(msg)
    if not yes and input("Lanjut kirim? [y/N] ").strip().lower() != "y":
        sys.exit("dibatalkan")


# ---------------------------------------------------------------------------
# 1) topik
def cells(n_lain_frac, seed):
    rng = random.Random(seed)
    cs = [(u, j) for u in UNIT_KOMDIGI for j in range(len(JENIS_RO))]
    lain = [(u, j) for u in UNIT_LAIN for j in range(len(JENIS_RO))]
    rng.shuffle(cs)
    rng.shuffle(lain)
    n_lain = round(len(cs) * n_lain_frac / (1 - n_lain_frac))
    out = cs + lain[:n_lain]
    rng.shuffle(out)
    return out


TOPIK_SYS = ("Anda perencana anggaran instansi pemerintah Indonesia yang berpengalaman menyusun TOR/KAK. "
             "Usulkan kegiatan yang realistis, spesifik, dan berbeda satu sama lain.")


def topik_prompt(unit, jenis, satuan, k, hindari, tahun):
    tugas = TUGAS_UNIT.get(unit)
    return (f"Unit kerja: {unit}\n" + (f"Fokus tugas unit: {tugas}\n" if tugas else "") +
            f"Jenis Rincian Output (RO): {jenis}\nContoh satuan volume: {', '.join(satuan)}\n"
            f"Tahun anggaran: {tahun}\n\n"
            f"Usulkan {k} kegiatan BERBEDA yang masuk akal dikerjakan unit ini dengan jenis RO tersebut.\n"
            "Aturan:\n"
            "- Kegiatan harus termasuk tugas unit di atas, bukan tugas unit/kementerian lain.\n"
            "- RO adalah SATU keluaran saja (jangan 'Dokumen X dan laporan Y').\n"
            "- Satuan volume adalah satuan RO itu sendiri: RO 'Laporan ...' -> satuan 'laporan'; RO 'Dokumen ...' -> "
            "'dokumen'; RO berupa orang/lembaga/pelaku usaha yang dilayani (mis. 'Pelaku usaha yang difasilitasi') -> "
            "satuan orang/lembaga/pelaku usaha.\n"
            "- Variasikan objek, sasaran, wilayah, skala, dan kata kerja awal (jangan semua diawali kata yang sama).\n"
            "- Jangan memakai topik yang sama atau mirip dengan daftar berikut:\n" +
            "\n".join(f"  - {h}" for h in hindari) + "\n\n"
            "Balas HANYA satu objek JSON {\"topik\": [...]} tanpa teks lain; tiap elemen array: "
            "{\"kegiatan\": nama kegiatan 5-14 kata, \"rincian_output\": nama RO (barang/jasa yang dihasilkan, "
            "3-12 kata), \"volume\": angka bulat, \"satuan\": satuan volume}.")


def cmd_topik(a):
    names, _, _, _ = load_lama(a.lama)
    st = Path(a.state)
    st.mkdir(parents=True, exist_ok=True)
    tp = st / "topik.jsonl"
    topics = [json.loads(l) for l in open(tp, encoding="utf-8")] if tp.exists() else []
    bad = [(t, topik_ok(t)) for t in topics if topik_ok(t)]
    if bad:                                    # topik lama yang tidak lolos aturan baru dipindah, bukan dihapus
        with open(st / "topik_ditolak.jsonl", "a", encoding="utf-8") as f:
            for t, why in bad:
                f.write(json.dumps({**t, "ditolak": why}, ensure_ascii=False) + "\n")
        topics = [t for t in topics if not topik_ok(t)]
        with open(tp, "w", encoding="utf-8") as f:
            for t in topics:
                f.write(json.dumps(t, ensure_ascii=False) + "\n")
        print(f"{len(bad)} topik lama tidak lolos aturan RO/satuan -> dipindah ke topik_ditolak.jsonl "
              f"({dict(Counter(w for _, w in bad))})")
    known = [(n, name_tokens(n)) for n in names] + [(t["kegiatan"], name_tokens(t["kegiatan"])) for t in topics]
    need = a.n - len(topics)
    if need <= 0:
        print(f"Sudah ada {len(topics)} topik (target {a.n}).")
        return
    cs = cells(a.frac_lain, a.seed)
    per = a.per_call
    n_calls = -(-int(need * 1.25) // per)          # cadangan 25% untuk topik yang ditolak
    if a.limit_calls:
        n_calls = min(n_calls, a.limit_calls)
    confirm(f"Topik: sudah {len(topics)}, target {a.n}. Akan mengirim {n_calls} request "
            f"(~{n_calls * 1.5:.0f}rb token input, ~{n_calls * 1.3:.0f}rb token output termasuk reasoning).", a.yes)
    client = client_or_exit()
    lock = threading.Lock()
    used = Counter((t["unit"], t["jenis"]) for t in topics)
    rej = Counter()
    tok = [0, 0]

    def job(i):
        rng = random.Random(f"{a.seed}|topik|{len(topics)}|{i}")
        unit, j = min(cs, key=lambda c: (used[(c[0], JENIS_RO[c[1]][0])], rng.random()))
        with lock:
            used[(unit, JENIS_RO[j][0])] += 1
            sel = [t["kegiatan"] for t in topics if t["unit"] == unit and t["jenis"] == JENIS_RO[j][0]]
            sa_unit = [t["kegiatan"] for t in topics if t["unit"] == unit and t["kegiatan"] not in sel]
            mirip = [n for n, _ in known if any(w in name_tokens(n) for w in name_tokens(JENIS_RO[j][0]))]
            hind = sel + rng.sample(sa_unit, min(15, len(sa_unit))) + rng.sample(mirip, min(15, len(mirip)))
            hind = list(dict.fromkeys(hind))[:40]
        model = a.models[i % len(a.models)]
        txt, u, fin = chat(client, model, [{"role": "system", "content": TOPIK_SYS},
                                           {"role": "user", "content": topik_prompt(unit, JENIS_RO[j][0], JENIS_RO[j][1],
                                                                                    per, hind, rng.choice(TAHUN))}],
                           max_tokens=a.max_tokens)
        arr = topik_list(parse_json(txt))
        if arr is None:
            log_gagal(a.state, {"langkah": "topik", "model": model, "finish_reason": fin, "token_out": u[1],
                                "mentah": txt[:6000]})
        return unit, JENIS_RO[j][0], model, arr, u, fin

    with ThreadPoolExecutor(a.workers) as ex, open(tp, "a", encoding="utf-8") as f:
        futs = [ex.submit(job, i) for i in range(n_calls)]
        for fu in as_completed(futs):
            try:
                unit, jenis, model, arr, u, fin = fu.result()
            except Exception as e:  # noqa: BLE001
                rej["API error"] += 1
                print(e)
                continue
            tok[0] += u[0]
            tok[1] += u[1]
            if arr is None:
                why = "terpotong (max_tokens habis)" if fin == "length" else "JSON rusak"
                rej[f"{why} [{model}]"] += 1
                continue
            with lock:
                for t in arr:
                    if len(topics) >= a.n:
                        break
                    try:
                        keg, ro = str(t["kegiatan"]).strip(), str(t["rincian_output"]).strip()
                        vol, sat = int(str(t["volume"]).replace(".", "")), str(t["satuan"]).strip()
                    except Exception:  # noqa: BLE001
                        rej["field tidak lengkap"] += 1
                        continue
                    nt = name_tokens(keg)
                    if not (3 <= len(keg.split()) <= 18) or vol <= 0 or not sat:
                        rej["nama/volume tidak wajar"] += 1
                        continue
                    rec0 = {"rincian_output": ro, "satuan": sat}
                    why = topik_ok(rec0)
                    if why:
                        rej[f"{why} [{model.split('/')[0]}]"] += 1
                        continue
                    if any(jac(nt, kt) >= a.max_mirip for _, kt in known):
                        rej["nama mirip topik yang ada"] += 1
                        continue
                    rec = {"id": hashlib.sha1(norm_name(keg).encode()).hexdigest()[:10], "kegiatan": keg,
                           "rincian_output": ro, "volume": vol, "satuan": sat, "unit": unit, "jenis": jenis,
                           "model_topik": model}
                    topics.append(rec)
                    known.append((keg, nt))
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    f.flush()
    print(f"Topik sekarang {len(topics)} (target {a.n}). Ditolak: {dict(rej)} | token in {tok[0]}, out {tok[1]}")
    if len(topics) < a.n and not a.limit_calls:
        print("Belum mencapai target: jalankan perintah yang sama lagi.")


# ---------------------------------------------------------------------------
# 2) TOR
TOR_SYS = ("Anda penyusun TOR/KAK (Kerangka Acuan Kerja) berpengalaman di instansi pemerintah Indonesia. "
           "Tulis isi TOR yang realistis, spesifik untuk kegiatan yang diminta, dalam Bahasa Indonesia baku gaya "
           "dokumen dinas. Jangan menulis catatan, penjelasan, atau komentar di luar isi TOR.")


def gaya_tor(t, seed):
    rng = random.Random(f"{seed}|gaya|{t['id']}")
    g = {k: rng.choice(v) for k, v in GAYA.items()}
    g["tahun"] = rng.choice(TAHUN)
    v = 10 ** rng.uniform(7.9, 10.2)                       # ~80 juta s.d. ~16 miliar, log-uniform
    v = round(v, -int(len(str(int(v)))) + 3)                # 3 angka penting
    g["anggaran"] = f"{int(v):,}".replace(",", ".")
    g["gaya_judul_lb"] = rng.choice(bk.STYLES)
    g["gaya_judul_sp"] = rng.choice(bk.STYLES)
    return g


REGULASI_KOMDIGI = """Bila merujuk peraturan kelembagaan Komdigi, pakai nomor yang benar berikut (TIDAK wajib dicantumkan semua;
daftar ini bukan isi Dasar Hukum, hanya pemeriksa nomor):
- Undang-Undang Nomor 39 Tahun 2008 tentang Kementerian Negara sebagaimana telah diubah dengan Undang-Undang Nomor 61 Tahun 2024
- Peraturan Presiden Nomor 174 Tahun 2024 tentang Kementerian Komunikasi dan Digital
- Peraturan Menteri Komunikasi dan Digital Nomor 1 Tahun 2025 tentang Organisasi dan Tata Kerja Kementerian Komunikasi dan Digital
- Peraturan Lembaga Kebijakan Pengadaan Barang/Jasa Pemerintah Nomor 3 Tahun 2021 tentang Pedoman Swakelola
Jangan memakai peraturan kelembagaan Kementerian Komunikasi dan Informatika (Perpres 22/2023, Permenkominfo 12/2021) karena sudah dicabut.
Pedoman Swakelola hanya dicantumkan bila kegiatan (sebagian) dilaksanakan secara swakelola."""

INTI = {("39", "2008"), ("61", "2024"), ("174", "2024"), ("1", "2025"), ("3", "2021")}


def cek_dasar_hukum(secs):
    """Dasar Hukum tidak boleh hanya berisi daftar kelembagaan inti; Pedoman Swakelola hanya bila ada swakelola."""
    dh = secs.get("I.M.2", "")
    nomor = set(re.findall(r"Nomor\s+(\d+)\s+Tahun\s+(\d{4})", dh))
    iss = []
    if nomor and nomor <= INTI:
        iss.append("Dasar Hukum hanya berisi peraturan kelembagaan umum; tambahkan minimal satu peraturan yang terkait "
                   "langsung dengan pokok Rincian Output atau tugas unit")
    if re.search(r"Pedoman Swakelola", dh, re.I) and not re.search(r"swakelola", secs.get("I.O.2", ""), re.I):
        iss.append("Dasar Hukum mencantumkan Pedoman Swakelola padahal Metode Pelaksanaan tidak swakelola; hapus atau ganti")
    return iss

# pola peraturan yang sudah pasti salah/dicabut -> TOR diminta perbaiki
REG_SALAH = [
    (re.compile(r"Peraturan Presiden Nomor (?!174\b)\d+ Tahun 2024 tentang Kementerian Komunikasi dan Digital", re.I),
     "Perpres tentang Kementerian Komunikasi dan Digital adalah Nomor 174 Tahun 2024"),
    (re.compile(r"(?:Peraturan Presiden|Perpres)[^;\n]{0,40}tentang Kementerian Komunikasi dan Informatika", re.I),
     "Perpres tentang Kementerian Komunikasi dan Informatika sudah dicabut; pakai Perpres 174 Tahun 2024"),
    (re.compile(r"Peraturan Menteri Komunikasi dan (?:Digital|Informatika)[^;\n]{0,40}Organisasi dan Tata Kerja", re.I),
     None),   # diperiksa khusus di cek_regulasi
    (re.compile(r"Lembaga Kebijakan Pengadaan Barang/Jasa Pemerintah Nomor (?!3\b)\d+ Tahun 2021 tentang (?:Pedoman )?(?:Pelaksanaan )?Swakelola", re.I),
     "Pedoman Swakelola adalah Peraturan LKPP Nomor 3 Tahun 2021"),
    (re.compile(r"Nomor\s+\d+\s+Tahun\s+20(?:2[8-9]|[3-9]\d)\b", re.I), "nomor peraturan bertahun di masa depan"),
]


def cek_regulasi(teks):
    """-> daftar masalah rujukan peraturan yang pasti salah (bukan cek kebenaran semua peraturan)"""
    iss = []
    for rx, msg in REG_SALAH:
        for m in rx.finditer(teks):
            if msg is None:
                kal = m.group(0)
                if not re.search(r"Digital Nomor 1 Tahun 2025", kal):
                    iss.append(f"rujukan '{kal[:80]}' salah; OTK Kementerian Komunikasi dan Digital adalah Peraturan "
                               "Menteri Komunikasi dan Digital Nomor 1 Tahun 2025")
            else:
                iss.append(f"rujukan '{m.group(0)[:80]}' salah: {msg}")
    return list(dict.fromkeys(iss))


def tor_prompt(t, g):
    vol = f"{t['volume']} {t['satuan']}"
    return f"""Identitas TOR:
- Unit kerja: {t['unit']}
- Kegiatan: {t['kegiatan']}
- Rincian Output (RO): {t['rincian_output']}
- Volume RO: {vol}
- Tahun anggaran: {g['tahun']}

Tulis isi delapan bagian TOR berikut. Ketentuan isi (wajib):
1. Dasar Hukum: {g['dasar_hukum']}. Pakai peraturan nyata yang Anda yakini ada dan relevan dengan tugas unit atau pokok RO; jangan mengarang nomor peraturan. Bila ragu nomornya, pilih peraturan lain yang Anda yakini.{chr(10) + REGULASI_KOMDIGI if 'Komunikasi dan Digital' in t['unit'] or 'BAKTI' in t['unit'] else ''}
2. Gambaran Umum: jelaskan apa yang dihasilkan RO "{t['rincian_output']}" dan sebut volumenya persis "{vol}".
3. Metode Pelaksanaan: {g['metode']}; sebut kata kuncinya secara eksplisit (swakelola / penyedia / pengadaan / konsultan / e-katalog / tender).
4. Tahapan dan Waktu Pelaksanaan: {g['tahapan']}; tahapan harus mengarah ke RO dan ada keterangan waktunya.
5. Penerima Manfaat: {g['penerima']}; sebut siapa penerimanya secara jelas.
6. Kurun Waktu Pencapaian Keluaran: {g['kurun']}; konsisten dengan tahapan dan tahun {g['tahun']}.
7. Biaya yang Diperlukan: {g['biaya']}; total biaya sekitar Rp{g.get('anggaran', '')} (boleh disesuaikan sampai ±30% agar masuk akal untuk skala kegiatan; jangan dibulatkan ke angka yang umum seperti 1.250.000.000), tulis dengan format Rp.
8. Manajemen Risiko: {g['risiko']}; risiko harus spesifik untuk kegiatan ini, bukan risiko umum.
Panjang keseluruhan: {g['panjang']}. Tabel ditulis dalam format markdown (| a | b |). Jangan menulis judul bagian di dalam isinya.
{"Untuk Latar Belakang, tambahkan juga 1-3 kalimat pengantar umum (kunci 'pengantar_latar_belakang')." if g['pembuka'] else ""}
Balas HANYA satu objek JSON dengan kunci persis: {json.dumps(SECS + (["pengantar_latar_belakang"] if g['pembuka'] else []), ensure_ascii=False)}; nilai tiap kunci = isi bagian (string)."""


def check_tor(t, g, j, ctx, lama_secs, baru_secs, max_sim):
    if not isinstance(j, dict):
        return ["jawaban bukan objek JSON"], None
    iss = []
    secs = {}
    for s in SECS:
        v = j.get(s)
        if not isinstance(v, str) or len(v.strip()) < 20:
            iss.append(f"bagian '{s}' kosong/terlalu pendek")
            continue
        v = re.sub(r"^\s*(?:#+\s*)?(?:[\dA-Za-z]{1,3}[.)]\s*)?" + re.escape(s) + r"\s*:?\s*\n", "", v.strip(), flags=re.I)
        secs[UID_OF[s]] = v.replace("**", "").strip()       # tanpa tebal markdown (dokumen asli tidak punya)
    if iss:
        return iss, None
    iss = cek_regulasi("\n".join(secs.values())) + cek_dasar_hukum(secs)
    if iss:
        return iss, None
    for u, b in secs.items():
        if not bp.criterion_ok(u, b, ctx):
            iss.append(f"bagian '{bp.UNSUR[u]}' belum memenuhi ketentuannya")
    if iss:
        return iss, None
    for u, b in secs.items():
        if u == "I.M.2" or len(b) < 150:
            continue
        sh = shingles(b)
        for pool, nama in ((lama_secs, "TOR lama"), (baru_secs, "TOR baru lain")):
            if any(jac(sh, o) >= max_sim for o in pool.get(u, [])):
                return [f"MIRIP:{bp.UNSUR[u]} hampir sama dengan {nama}"], None
    return [], secs


def to_rows(t, g, secs, canon, j):
    ctx = {"kegiatan": t["kegiatan"], "ro": t["rincian_output"], "volume": f"{t['volume']} {t['satuan']}"}
    rows = []
    for group, children, parent in bk.GROUPS:
        if parent:
            st = g["gaya_judul_lb"] if group == "Latar Belakang" else g["gaya_judul_sp"]
            tm = {"pre": (j.get("pengantar_latar_belakang") or "").strip() if group == "Latar Belakang" else "",
                  "heads": {u: st.format(n=i + 1, a="abcd"[i], A="ABCD"[i], R=bk.ROMAN[i], name=bk.NAMA[u])
                            for i, u in enumerate(children)}, "order": list(children)}
            body = bk.group_body(group, secs, tm)
        else:
            body = secs[children[0]]
        user = (f"{bp.ctx_text(ctx)}\n\nButir dinilai: {bk.butir_line(group)}\n\nBagian: {group}\n{body}")
        rows.append({"prompt": [{"role": "system", "content": canon[group]}, {"role": "user", "content": user}],
                     "meta_baru": {"id": t["id"], "unit": t["unit"], "jenis": t["jenis"], "tahun": g["tahun"]}})
    return rows


def slug(m):
    return re.sub(r"[^a-z0-9.]+", "_", m.lower().split("/")[-1]).strip("_") + "_baru"


def cmd_tor(a):
    names, lama_secs, canon, files = load_lama(a.lama)
    st = Path(a.state)
    topics = [json.loads(l) for l in open(st / "topik.jsonl", encoding="utf-8")]
    outdir = st / "sintetis_baru"
    outdir.mkdir(parents=True, exist_ok=True)
    log = st / "tor_log.jsonl"
    done = {}
    if log.exists():
        for l in open(log, encoding="utf-8"):
            o = json.loads(l)
            done[o["id"]] = o
        ulang = [i for i, o in done.items() if o.get("ok") and (cek_regulasi("\n".join(o["secs"].values()))
                                                               or cek_dasar_hukum(o["secs"]))]
        for i in ulang:                     # TOR lama yang rujukan peraturannya pasti salah -> dibuat ulang
            del done[i]
        if ulang:
            print(f"{len(ulang)} TOR yang sudah jadi memuat rujukan peraturan yang salah/terlalu umum -> akan dibuat ulang")
    baru_secs = defaultdict(list)
    for o in done.values():
        if o.get("ok"):
            for u, b in o["secs"].items():
                if u != "I.M.2" and len(b) >= 150:
                    baru_secs[u].append(shingles(b))
    todo = [t for t in topics if t["id"] not in done or (not done[t["id"]].get("ok") and a.retry_failed)]
    if a.limit:
        todo = todo[:a.limit]
    if not todo:
        print("Semua topik sudah diproses.")
    else:
        confirm(f"TOR: {len(topics)} topik, sudah diproses {len(done)}, akan dikirim {len(todo)} "
                f"(~{len(todo) * 1.6:.0f}rb token input, ~{len(todo) * 2.2:.0f}rb token output, belum termasuk perbaikan).",
                a.yes)
        client = client_or_exit()
        lock = threading.Lock()
        tok = [0, 0]

        def job(i, t):
            g = gaya_tor(t, a.seed)
            model = a.models[int(t["id"], 16) % len(a.models)]
            ctx = bp_ctx(t)
            msgs = [{"role": "system", "content": TOR_SYS}, {"role": "user", "content": tor_prompt(t, g)}]
            iss, used = ["belum dicoba"], [0, 0]
            for att in range(a.retries + 1):
                txt, u, fin = chat(client, model, msgs, max_tokens=a.max_tokens, temperature=a.temperature)
                used[0] += u[0]
                used[1] += u[1]
                j = parse_json(txt)
                if not isinstance(j, dict):
                    log_gagal(a.state, {"langkah": "tor", "id": t["id"], "model": model, "finish_reason": fin,
                                        "token_out": u[1], "mentah": txt[:6000]})
                    if fin == "length":
                        return {"id": t["id"], "ok": False, "model": model, "tokens": used,
                                "issues": ["terpotong (max_tokens habis)"]}
                with lock:
                    iss, secs = check_tor(t, g, j, ctx, lama_secs, baru_secs, a.max_sim)
                    if not iss:
                        for u_, b in secs.items():
                            if u_ != "I.M.2" and len(b) >= 150:
                                baru_secs[u_].append(shingles(b))
                        return {"id": t["id"], "ok": True, "model": model, "gaya": g, "secs": secs,
                                "pengantar": (j.get("pengantar_latar_belakang") or "") if g["pembuka"] else "",
                                "tokens": used, "attempts": att + 1}
                if iss[0].startswith("MIRIP"):
                    break
                msgs = msgs + [{"role": "assistant", "content": txt},
                               {"role": "user", "content": "Perbaiki: " + "; ".join(iss) +
                                ". Balas HANYA objek JSON lengkap dengan semua kunci."}]
            return {"id": t["id"], "ok": False, "model": model, "issues": iss, "tokens": used}

        with ThreadPoolExecutor(a.workers) as ex, open(log, "a", encoding="utf-8") as f:
            futs = {ex.submit(job, i, t): t for i, t in enumerate(todo)}
            n = 0
            for fu in as_completed(futs):
                try:
                    o = fu.result()
                except Exception as e:  # noqa: BLE001
                    print("gagal:", e)
                    continue
                tok[0] += o["tokens"][0]
                tok[1] += o["tokens"][1]
                done[o["id"]] = o
                f.write(json.dumps(o, ensure_ascii=False) + "\n")
                f.flush()
                n += 1
                if n % 20 == 0 or n == len(todo):
                    ok = sum(x.get("ok", False) for x in done.values())
                    print(f"{n}/{len(todo)} | TOR lolos total {ok} | token in {tok[0]}, out {tok[1]}")
    # tulis ulang file keluaran dari log (urut topik), satu file per model
    by_t = {t["id"]: t for t in topics}
    per_model = defaultdict(list)
    for o in done.values():
        if o.get("ok") and o["id"] in by_t:
            j = {"pengantar_latar_belakang": o.get("pengantar", "")}
            per_model[o["model"]] += to_rows(by_t[o["id"]], o["gaya"], o["secs"], canon, j)
    for old in outdir.glob("*_baru.jsonl"):        # tulis ulang semua: file model yang TOR-nya dibuat ulang ikut diperbarui
        old.unlink()
    for m, rows in per_model.items():
        with open(outdir / f"{slug(m)}.jsonl", "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"{outdir / (slug(m) + '.jsonl')}: {len(rows) // 6} TOR, {len(rows)} baris")
    bad = Counter(re.sub(r"'[^']*'", "'...'", o["issues"][0]) for o in done.values() if not o.get("ok"))
    if bad:
        print("TOR gagal/dibuang:", dict(bad.most_common(8)))


def bp_ctx(t):
    return bk.parse_ctx(f"Kegiatan: {t['kegiatan']}\nRincian Output: {t['rincian_output']}\n"
                        f"Volume Rincian Output: {t['volume']} {t['satuan']}")


# ---------------------------------------------------------------------------
# 3) cek file sintetis apa pun terhadap file lama
def cmd_cek(a):
    names, lama_secs, canon, files = load_lama(a.lama)
    known = [(n, name_tokens(n)) for n in names]
    lama_rows = set()
    for p in files:
        for l in open(p, encoding="utf-8"):
            if l.strip():
                try:
                    r = json.loads(l)
                    lama_rows.add(r["prompt"][1]["content"])
                except Exception:  # noqa: BLE001
                    pass
    rows = []
    for p in a.baru:
        for l in open(p, encoding="utf-8"):
            if l.strip():
                try:
                    rows.append(json.loads(l))
                except json.JSONDecodeError:
                    pass
    head = lambda r: r["prompt"][1]["content"].split("\n\nButir dinilai:")[0]  # noqa: E731
    by_tor = defaultdict(list)
    for r in rows:
        by_tor[head(r)].append(r)
    seen_user, rep, keep = set(), Counter(), []
    baru_secs = defaultdict(list)
    new_names = []
    for h, rs in by_tor.items():
        ctx = bk.parse_ctx(h)
        nt = name_tokens(ctx["kegiatan"])
        if any(jac(nt, kt) >= a.max_mirip for _, kt in known + new_names):
            rep["kegiatan sama/mirip dengan yang ada"] += 1
            continue
        uniq = []
        for r in rs:
            u = r["prompt"][1]["content"]
            if u in seen_user or u in lama_rows:
                rep["baris duplikat persis (dibuang)"] += 1
                continue
            seen_user.add(u)
            uniq.append(r)
        bodies = {}
        for r in uniq:
            u = r["prompt"][1]["content"]
            body = u.split("\nBagian: ", 1)[1].split("\n", 1)[1] if "\nBagian: " in u else ""
            g = u.split("\nBagian: ", 1)[1].split("\n", 1)[0].strip() if "\nBagian: " in u else ""
            grp = next((x for x in bk.GROUPS if x[0] == g), None)
            if not grp:
                continue
            if grp[2]:
                sp = bk.split_children(body, grp[1])
                if sp:
                    bodies.update(sp[0])
            else:
                bodies[grp[1][0]] = body.strip()
        sim = None
        for u_, b in bodies.items():
            if u_ == "I.M.2" or len(b) < 150:
                continue
            sh = shingles(b)
            if any(jac(sh, o) >= a.max_sim for o in lama_secs.get(u_, []) + baru_secs.get(u_, [])):
                sim = bp.UNSUR[u_]
                break
        if sim:
            rep[f"bagian hampir identik dengan TOR lain ({sim})"] += 1
            continue
        for u_, b in bodies.items():
            if u_ != "I.M.2" and len(b) >= 150:
                baru_secs[u_].append(shingles(b))
        new_names.append((ctx["kegiatan"], nt))
        keep += uniq
        rep["TOR dipertahankan"] += 1
    with open(a.out, "w", encoding="utf-8") as f:
        for r in keep:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"{len(by_tor)} TOR di file baru -> {a.out}: {rep['TOR dipertahankan']} TOR, {len(keep)} baris")
    for k, v in rep.items():
        if k != "TOR dipertahankan":
            print(f"  {k}: {v}")


# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("topik", "tor", "cek"):
        p = sub.add_parser(name)
        p.add_argument("--lama", nargs="+", required=True, help="file sintetis lama (untuk menghindari topik/isi yang sama)")
        p.add_argument("--max_mirip", type=float, default=0.6, help="ambang kemiripan nama kegiatan (Jaccard kata)")
        p.add_argument("--max_sim", type=float, default=0.5, help="ambang kemiripan isi bagian (Jaccard 5-gram)")
        if name != "cek":
            p.add_argument("--state", default="tor_baru")
            p.add_argument("--models", nargs="+", default=["anthropic/claude-haiku-5.5"])
            p.add_argument("--workers", type=int, default=4)
            p.add_argument("--seed", type=int, default=7)
            p.add_argument("--yes", action="store_true")
            p.add_argument("--effort", default="low", choices=["none", "low", "medium", "high"],
                           help="reasoning effort OpenRouter (token reasoning ikut memakan max_tokens)")
    p = sub.choices["topik"]
    p.add_argument("--n", type=int, default=700, help="jumlah topik yang dibutuhkan")
    p.add_argument("--per_call", type=int, default=5, help="topik per request (kecil = sel unit x jenis RO lebih merata)")
    p.add_argument("--frac_lain", type=float, default=0.25, help="porsi topik dari K/L selain Komdigi")
    p.add_argument("--limit_calls", type=int, default=0)
    p.add_argument("--max_tokens", type=int, default=6000)
    p = sub.choices["tor"]
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--retries", type=int, default=2)
    p.add_argument("--temperature", type=float, default=0.9)
    p.add_argument("--retry_failed", action="store_true")
    p.add_argument("--max_tokens", type=int, default=12000)
    p = sub.choices["cek"]
    p.add_argument("--baru", nargs="+", required=True)
    p.add_argument("--out", required=True)
    a = ap.parse_args()
    global EFFORT
    EFFORT = getattr(a, "effort", "low")
    {"topik": cmd_topik, "tor": cmd_tor, "cek": cmd_cek}[a.cmd](a)


if __name__ == "__main__":
    main()