#!/usr/bin/env /usr/bin/python3
# -*- coding: utf-8 -*-
"""Generator dataset TOR sintetis v9 (D1). Python 3.9 compatible.

Perintah:
  manifest --family B --n 20 [--profile G0] [--seed 1]   buat baris manifest baru
  run --family B [--workers 8] [--limit N]               generate dokumen (resumable)
  stats                                                  tulis stats.json
  batch [--final]                                        zip per 50 doc lolos + upload Drive + entri LOG.md
  report                                                 tulis REPORT.md
API key hanya lewat teacher.api_key(); tidak pernah dicetak atau ditulis.
"""
import argparse
import collections
import glob
import json
import math
import os
import random
import re
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
DS = os.path.dirname(HERE)
V9 = os.path.join(DS, "v9")
DOCS = os.path.join(V9, "docs")
LOGS = os.path.join(V9, "logs")
BATCHES = os.path.join(V9, "batches")
MANIFEST = os.path.join(V9, "manifest.jsonl")
FAILED = os.path.join(V9, "failed.jsonl")
CALLS = os.path.join(LOGS, "calls.jsonl")
STATS = os.path.join(V9, "stats.json")
REAL_DIR = os.path.join(DS, "extracted")
ACUAN = "/Users/rpurusa/Downloads/aitf/06-docs/llm-pipeline/16-acuan-ringkas-tor-v9.md"
CHANGE_LOG = "/Users/rpurusa/Downloads/aitf/06-docs/CHANGE_LOG.md"

MODEL_MAIN = os.environ.get("V9_MODEL", "ag/gemini-3.8-flash-high")
MODEL_FALLBACK = os.environ.get("V9_MODEL_FALLBACK", MODEL_MAIN)
DRIVE_ID = "1clkTFk-y6PUbWni3XMCgRlCe41ZB3AYF"
DRIVE_DIR = "gdrive:01-data/synthetic_v9"

# --------------------------------------------------------------------------------------
# Distribusi (spec bagian 5)
# --------------------------------------------------------------------------------------
JENIS_RO = ["pengadaan_barang", "infrastruktur_telekomunikasi", "layanan_publik", "layanan_pnbp",
            "operasional_pemeliharaan", "sistem_informasi", "kajian_regulasi", "pelatihan_sdm",
            "literasi_sosialisasi", "komunikasi_publik_media", "dukungan_manajemen",
            "pengawasan_ruang_digital", "kerja_sama_internasional", "bantuan_pemerintah",
            "riset_inovasi", "event_pameran"]
SKALA = ["kota_tertentu", "multi_provinsi", "daerah_3t", "nasional", "internal_kantor", "daring"]
TAHUN = {2026: .30, 2027: .50, 2028: .20}
STRUKTUR = {"pmk41_standar": .25, "pmk41_plus": .35, "judul_variasi": .20, "urutan_acak": .10, "multi_ro": .10}
PANJANG = {"pendek": .20, "sedang": .45, "panjang": .25, "sangat_panjang": .10}
PANJANG_RANGE = {"pendek": (500, 1000), "sedang": (1000, 2500), "panjang": (2500, 5000),
                 "sangat_panjang": (5000, 9000)}
# rentang yang diminta ke model (sangat_panjang dibatasi agar muat di max_tokens)
PANJANG_PROMPT = {"pendek": (500, 1000), "sedang": (1000, 2500), "panjang": (2500, 5000),
                  "sangat_panjang": (5000, 6500)}
JADWAL = {"kalimat": .25, "tabel_bulan": .30, "gantt": .30, "tidak_terbaca": .15}
FORMAT_RISIKO = {"tabel": .5, "narasi": .5}

CRIT = {
    "what": {"ada": .70, "samar": .15, "tidak_ada": .05, "di_bagian_lain": .10},
    "why": {"ada": .70, "di_bagian_lain": .10, "samar": .15, "tidak_ada": .05},
    "who": {"ada": .65, "di_bagian_lain": .10, "umum": .15, "tidak_ada": .10},
    "when": {"ada": .65, "samar": .15, "tidak_ada": .10, "di_bagian_lain": .10},
    "where": {"lokasi_disebut": .35, "tersirat_unit": .15, "dampak_nasional": .15,
              "lapangan_tanpa_lokasi": .25, "tidak_dapat_ditentukan": .10},
    "how": {"ada": .70, "samar": .20, "tidak_ada": .10},
    "risk": {"lengkap": .40, "di_bagian_lain": .10, "tanpa_mitigasi": .20, "generik": .15, "tidak_ada": .15},
    "a1": {"pkpn_spesifik": .12, "pn_spesifik": .10, "renstra_spesifik": .12, "direktif_presiden": .08,
           "direktif_menteri": .08, "umum_saja": .15, "tidak_ada": .15, "acuan_keliru": .15,
           "hanya_rpjmn_rkp": .05},
}
PASS_VALUES = {
    "what": {"ada", "di_bagian_lain"}, "why": {"ada", "di_bagian_lain"}, "who": {"ada", "di_bagian_lain", "umum"},  # 2026-11-21 Radis: penerima umum (masyarakat luas) = PASS
    "when": {"ada", "di_bagian_lain"},
    "where": {"lokasi_disebut", "tersirat_unit", "dampak_nasional"},
    "how": {"ada"}, "risk": {"lengkap", "di_bagian_lain"},
    "a1": {"pkpn_spesifik", "pn_spesifik", "renstra_spesifik", "direktif_presiden", "direktif_menteri"},
}
A1_REVIEW = {"hanya_rpjmn_rkp"}
A1_NOT_PASS = {"umum_saja", "tidak_ada", "acuan_keliru"}
CRIT_ORDER = ["what", "why", "who", "when", "where", "how", "risk", "a1"]
LABEL_KEY = {"what": "GEN-II.B.1-WHAT", "why": "GEN-II.B.1-WHY", "who": "GEN-II.B.1-WHO",
             "when": "GEN-II.B.1-WHEN", "where": "GEN-II.B.1-WHERE", "how": "GEN-II.B.1-HOW",
             "risk": "GEN-II.B.2", "a1": "GEN-II.A.1"}

KATEGORI = {"K1_om": .06, "K1_operasional_dasar": .04, "K1_pnbp_inti": .05, "K1_layanan_esensial": .05,
            "K1_arahan_presiden": .05, "K2_prioritas_menteri": .08, "K2_tahun_jamak": .04,
            "K2_pengembangan_layanan": .06, "K2_perpres_khusus": .04, "K3_renstra": .12,
            "K3_dukungan_manajemen": .12, "K3_tidak_langsung": .07, "K4_tidak_terkait": .12,
            "klaim_tanpa_bukti": .10}
KAT_JENIS = {
    "K1_om": {"operasional_pemeliharaan", "sistem_informasi", "infrastruktur_telekomunikasi"},
    "K1_operasional_dasar": {"dukungan_manajemen", "operasional_pemeliharaan"},
    "K1_pnbp_inti": {"layanan_pnbp", "layanan_publik"},
    "K1_layanan_esensial": {"layanan_publik", "layanan_pnbp", "infrastruktur_telekomunikasi", "sistem_informasi"},
    "K2_tahun_jamak": {"pengadaan_barang", "infrastruktur_telekomunikasi", "sistem_informasi",
                       "operasional_pemeliharaan", "riset_inovasi"},
    "K2_pengembangan_layanan": {"layanan_pnbp", "layanan_publik", "sistem_informasi"},
    "K3_dukungan_manajemen": {"dukungan_manajemen", "pelatihan_sdm", "kajian_regulasi",
                              "operasional_pemeliharaan"},
}
PASS_A1 = ["pkpn_spesifik", "pn_spesifik", "renstra_spesifik", "direktif_presiden", "direktif_menteri"]


def kat_a1_allowed(kat):
    """Nilai a1 yang boleh dipasangkan dengan kategori (spec 5.6 konsistensi + batasan realisme)."""
    if kat == "K2_prioritas_menteri":
        return {"direktif_menteri"}
    if kat in ("K1_arahan_presiden", "K2_perpres_khusus"):
        return {"direktif_presiden"}
    if kat == "K3_renstra":
        return {"renstra_spesifik", "pkpn_spesifik", "pn_spesifik"}
    if kat in ("K3_dukungan_manajemen", "K3_tidak_langsung"):
        return {"renstra_spesifik", "pkpn_spesifik", "pn_spesifik", "hanya_rpjmn_rkp"}
    if kat == "K4_tidak_terkait":
        return {"umum_saja", "tidak_ada", "acuan_keliru", "hanya_rpjmn_rkp"}
    if kat == "klaim_tanpa_bukti":
        return {"umum_saja", "tidak_ada", "acuan_keliru", "hanya_rpjmn_rkp", "renstra_spesifik",
                "pkpn_spesifik", "pn_spesifik"}
    # K1_om, K1_operasional_dasar, K1_pnbp_inti, K1_layanan_esensial, K2_tahun_jamak, K2_pengembangan_layanan
    return set(CRIT["a1"]) - {"direktif_presiden", "direktif_menteri"}


def where_allowed(skala, jenis_ro, unit):
    ok = set(CRIT["where"])
    if skala == "kota_tertentu":
        ok = {"lokasi_disebut"}
    elif skala in ("multi_provinsi", "daerah_3t"):
        ok = {"lokasi_disebut", "lapangan_tanpa_lokasi"}
    elif skala == "nasional":
        ok = {"lokasi_disebut", "dampak_nasional", "lapangan_tanpa_lokasi", "tersirat_unit"}
    elif skala == "internal_kantor":
        ok = {"lokasi_disebut", "tersirat_unit", "tidak_dapat_ditentukan"}
    elif skala == "daring":
        ok = {"lokasi_disebut", "tersirat_unit", "dampak_nasional", "tidak_dapat_ditentukan"}
    if jenis_ro in ("dukungan_manajemen", "kajian_regulasi"):
        ok = ok - {"lapangan_tanpa_lokasi"}
    if re.search(r"Batam|Bekasi", unit):
        ok = {"lokasi_disebut"} & ok or {"lokasi_disebut"}
    return ok or {"lokasi_disebut"}


# --------------------------------------------------------------------------------------
# Unit dan program
# --------------------------------------------------------------------------------------
def load_units():
    lines = open(ACUAN, encoding="utf-8").read().split("\n")
    out, on = [], False
    for ln in lines:
        if ln.startswith("### Unit kerja"):
            on = True
            continue
        if on and ln.startswith("### "):
            break
        if on and ln.startswith("- "):
            u = ln[2:].replace("\u2060", "").strip()
            u = re.sub(r"\s+", " ", u)
            if u not in out:
                out.append(u)
    return out


MANAJ_JENIS = ["dukungan_manajemen", "kajian_regulasi", "pelatihan_sdm", "operasional_pemeliharaan",
               "sistem_informasi", "pengadaan_barang", "literasi_sosialisasi", "event_pameran",
               "riset_inovasi"]


def unit_profile(unit):
    """-> (daftar program, daftar jenis_ro yang wajar)."""
    u = unit
    P = {
        "mgmt": "Program Dukungan Manajemen",
        "ekos": "Program Ekosistem dan Ruang Digital",
        "ekos2": "Program Pengembangan dan Penguatan Ekosistem dan Ruang Digital",
        "kp": "Program Komunikasi Publik",
        "kpm": "Program Komunikasi Publik dan Media",
        "tik": "Program Pemanfaatan Teknologi Informasi dan Komunikasi (TIK)",
        "spek": "Program Pengelolaan Spektrum Frekuensi, Standar Perangkat dan Layanan Publik",
        "infra": "Program Pengembangan dan Penguatan Infrastruktur Digital",
        "infra2": "Program Penyediaan Infrastruktur Teknologi Informasi dan Komunikasi (TIK)",
    }
    if re.match(r"(Biro |Sekretariat |Inspektorat|Direktorat Keuangan|Direktorat Sumber Daya dan Administrasi)", u) \
            and "Humas" not in u and "Hubungan Masyarakat" not in u:
        jen = list(MANAJ_JENIS)
        return [P["mgmt"]], jen
    if u in ("Pusat Kebijakan Strategis",):
        return [P["mgmt"]], ["kajian_regulasi", "riset_inovasi", "dukungan_manajemen", "literasi_sosialisasi"]
    if "Kelembagaan Internasional" in u:
        return [P["mgmt"]], ["kerja_sama_internasional", "kajian_regulasi", "event_pameran", "dukungan_manajemen"]
    if "Hubungan Masyarakat" in u or "Kehumasan" in u or re.search(r"Komunikasi Publik|Informasi Publik|Pengelolaan Media|Ekosistem Media|Dewan Pers|Informasi dan Komunikasi", u):
        return [P["kp"], P["kpm"]], ["komunikasi_publik_media", "literasi_sosialisasi", "event_pameran",
                                     "kajian_regulasi", "sistem_informasi", "riset_inovasi", "pelatihan_sdm"]
    if "Pos dan Penyiaran" in u:
        return [P["kpm"], P["spek"]], ["layanan_publik", "kajian_regulasi", "literasi_sosialisasi",
                                       "layanan_pnbp", "pengawasan_ruang_digital", "bantuan_pemerintah"]
    if "Balai Besar Pengujian" in u:
        return [P["spek"]], ["layanan_pnbp", "operasional_pemeliharaan", "pengadaan_barang", "layanan_publik",
                             "riset_inovasi", "kajian_regulasi"]
    if re.search(r"Pengawasan Ruang Digital|Penyidikan|Pengendalian Ruang Digital|Pengawasan Sertifikasi", u):
        return [P["ekos"], P["ekos2"]], ["pengawasan_ruang_digital", "kajian_regulasi", "sistem_informasi",
                                         "literasi_sosialisasi", "riset_inovasi", "layanan_pnbp", "layanan_publik",
                                         "pelatihan_sdm"]
    if re.search(r"Pusat Data|BAKTI|Infrastruktur|Akselerasi Infrastruktur|Telekomunikasi", u):
        jen = ["infrastruktur_telekomunikasi", "pengadaan_barang", "operasional_pemeliharaan", "layanan_publik",
               "layanan_pnbp", "sistem_informasi", "kajian_regulasi", "bantuan_pemerintah"]
        return [P["infra"], P["infra2"]], jen
    if re.search(r"Aplikasi|Pemerintah Digital|Teknologi|APTIKA|Sarana Informatika|Tata Kelola Aplikasi", u):
        return [P["tik"], P["infra2"]], ["sistem_informasi", "pengadaan_barang", "operasional_pemeliharaan",
                                         "layanan_publik", "pelatihan_sdm", "kajian_regulasi", "riset_inovasi",
                                         "literasi_sosialisasi"]
    if re.search(r"SDM|Talenta|Literasi|Aparatur|Sekolah Tinggi|BPSDM|BPPTIK|Sumber Daya Manusia", u):
        return [P["ekos2"], P["mgmt"]], ["pelatihan_sdm", "literasi_sosialisasi", "event_pameran", "riset_inovasi",
                                         "kajian_regulasi", "operasional_pemeliharaan", "bantuan_pemerintah",
                                         "pengadaan_barang"]
    if re.search(r"Ekosistem Digital|Kecerdasan Artifisial|Ekosistem", u):
        return [P["ekos"], P["ekos2"]], ["riset_inovasi", "bantuan_pemerintah", "layanan_pnbp", "kajian_regulasi",
                                         "literasi_sosialisasi", "event_pameran", "pelatihan_sdm", "layanan_publik",
                                         "kerja_sama_internasional"]
    return [P["ekos"], P["tik"]], ["kajian_regulasi", "sistem_informasi", "literasi_sosialisasi", "riset_inovasi"]


# --------------------------------------------------------------------------------------
# Sampler
# --------------------------------------------------------------------------------------
def wchoice(rng, weights, counts=None, n=0, alpha=0.5, allowed=None):
    """Pilih kunci dengan bobot dasar; bobot dikoreksi ke arah nilai yang masih jarang (counts)."""
    items = [(k, w) for k, w in weights.items() if allowed is None or k in allowed]
    if not items:
        raise ValueError("tidak ada pilihan")
    tot = sum(w for _, w in items)
    ws = []
    for k, w in items:
        p = w / tot
        if counts is not None:
            c = counts.get(k, 0)
            r = (c + 1.0) / ((n + 1.0) * p)
            ws.append(p / (r ** alpha))
        else:
            ws.append(p)
    x = rng.random() * sum(ws)
    acc = 0.0
    for (k, _), w in zip(items, ws):
        acc += w
        if x <= acc:
            return k
    return items[-1][0]


PROFILES = {
    # G0/G1/G3: sebaran spec. G2: struktur tidak standar, sangat panjang, artefak lebih banyak.
    "default": {"struktur": STRUKTUR, "panjang": PANJANG, "artefak_p": 0.30, "alpha": 0.5},
    "G1": {"struktur": STRUKTUR, "panjang": PANJANG, "artefak_p": 0.30, "alpha": 1.0},
    "G2": {"struktur": {"pmk41_standar": .05, "pmk41_plus": .10, "judul_variasi": .30, "urutan_acak": .25,
                        "multi_ro": .30},
           "panjang": {"pendek": .10, "sedang": .35, "panjang": .30, "sangat_panjang": .25},
           "artefak_p": 0.55, "alpha": 1.0},
    "G3": {"struktur": STRUKTUR, "panjang": PANJANG, "artefak_p": 0.30, "alpha": 1.0},
}


def labels_for(row):
    lab = {}
    for c in CRIT_ORDER:
        v = row[c]
        if c == "a1":
            lab[LABEL_KEY[c]] = "REVIEW" if v in A1_REVIEW else ("PASS" if v in PASS_VALUES["a1"] else "NOT_PASS")
        else:
            lab[LABEL_KEY[c]] = "PASS" if v in PASS_VALUES[c] else "NOT_PASS"
    kat = row["kategori"]
    if kat == "klaim_tanpa_bukti":
        lab["kategori_akhir"] = "REVIEW"
        lab["KAT-K1"] = lab["KAT-K2"] = lab["KAT-K3"] = lab["KAT-K4"] = "REVIEW"
    else:
        k = kat[:2]
        order = ["K1", "K2", "K3", "K4"]
        for o in order:
            if order.index(o) < order.index(k):
                lab["KAT-" + o] = "NOT_MATCH"
            elif o == k:
                lab["KAT-" + o] = "MATCH"
        lab["kategori_akhir"] = k
    return lab


def n_not_pass(row):
    return sum(1 for c in CRIT_ORDER if labels_for(row)[LABEL_KEY[c]] == "NOT_PASS")


def sample_row(rng, counts, n, profile, units, clean=None):
    """counts: dict kolom -> Counter nilai pada manifest yang sudah ada; n: jumlah baris yang ada."""
    prof = PROFILES.get(profile, PROFILES["default"])
    alpha = prof["alpha"]

    def C(col):
        return counts.get(col, {})
    row = {}
    uc = C("unit")
    unit = wchoice(rng, {u: 1.0 for u in units}, uc, n, alpha=max(alpha, 1.0))
    programs, jenis_ok = unit_profile(unit)
    row["unit"] = unit
    row["program"] = rng.choice(programs)
    row["tahun"] = wchoice(rng, TAHUN)
    row["jenis_ro"] = wchoice(rng, {j: 1.0 for j in JENIS_RO}, C("jenis_ro"), n, alpha=max(alpha, 1.0),
                              allowed=set(jenis_ok))
    row["skala"] = wchoice(rng, {s: 1.0 for s in SKALA}, C("skala"), n, alpha=alpha)
    row["struktur"] = wchoice(rng, prof["struktur"], C("struktur"), n, alpha=0.3)
    row["panjang"] = wchoice(rng, prof["panjang"], C("panjang"), n, alpha=0.3)
    row["jadwal"] = wchoice(rng, JADWAL)
    row["format_risiko"] = wchoice(rng, FORMAT_RISIKO)

    if clean is None:
        clean = rng.random() < 0.25
    for _ in range(500):
        r = dict(row)
        # kategori cocok dengan jenis_ro
        kats = {k: w for k, w in KATEGORI.items() if k not in KAT_JENIS or r["jenis_ro"] in KAT_JENIS[k]}
        if clean:
            kats = {k: w for k, w in kats.items() if k not in ("K4_tidak_terkait", "klaim_tanpa_bukti")}
        r["kategori"] = wchoice(rng, kats, C("kategori"), n, alpha=alpha)
        a1_ok = kat_a1_allowed(r["kategori"])
        if clean:
            a1_ok = a1_ok & PASS_VALUES["a1"]
        r["a1"] = wchoice(rng, CRIT["a1"], C("a1"), n, alpha=alpha, allowed=a1_ok)
        wo = where_allowed(r["skala"], r["jenis_ro"], r["unit"])
        for c in ["what", "why", "who", "when", "where", "how", "risk"]:
            allowed = set(CRIT[c])
            if c == "where":
                allowed = wo
            if clean:
                allowed = allowed & PASS_VALUES[c]
                if not allowed:
                    allowed = set(CRIT[c]) & PASS_VALUES[c]
            r[c] = wchoice(rng, CRIT[c], C(c), n, alpha=alpha, allowed=allowed)
        if clean and r["where"] not in PASS_VALUES["where"]:
            continue
        npass = n_not_pass(r)
        lab = labels_for(r)
        has_review = "REVIEW" in lab.values()
        if npass > 3:
            continue
        if not clean and npass == 0 and not has_review:
            continue
        if clean and (npass != 0 or has_review):
            continue
        row = r
        break
    else:
        raise RuntimeError("sampler gagal")
    if row["when"] != "ada":
        row["jadwal"] = "na"
    art = []
    if rng.random() < prof["artefak_p"]:
        pool = ["footer_bsre", "placeholder_mask", "tabel_berantakan"]
        k = 1 if rng.random() < 0.7 else 2
        art = sorted(rng.sample(pool, k))
    row["artefak"] = art
    row["pii_palsu"] = rng.random() < 0.10
    return row


def degrade_variant(rng, base, vnum):
    """Varian: 1-2 kriteria PASS dibuat kurang."""
    row = json.loads(json.dumps(base))
    cands = []
    for c in CRIT_ORDER:
        if labels_for(row)[LABEL_KEY[c]] == "PASS":
            cands.append(c)
    rng.shuffle(cands)
    k = 1 if rng.random() < 0.5 else 2
    done = 0
    for c in cands:
        if done >= k:
            break
        if c == "a1":
            nv = sorted((A1_NOT_PASS & kat_a1_allowed(row["kategori"])))
        elif c == "where":
            allowed = where_allowed(row["skala"], row["jenis_ro"], row["unit"])
            nv = sorted(v for v in allowed if v not in PASS_VALUES["where"])
        else:
            nv = sorted(v for v in CRIT[c] if v not in PASS_VALUES[c])
        if not nv:
            continue
        old = row[c]
        row[c] = rng.choice(nv)
        if n_not_pass(row) > 3:
            row[c] = old
            continue
        done += 1
    if done == 0:
        return None
    if row["when"] != "ada":
        row["jadwal"] = "na"
    return row


def build_manifest_rows(family_letter, n, profile, seed, existing):
    rng = random.Random(seed)
    units = load_units()
    counts = {}
    for r in existing:
        for col in ("unit", "jenis_ro", "skala", "struktur", "panjang", "kategori", "a1", "what", "why", "who",
                    "when", "where", "how", "risk"):
            counts.setdefault(col, collections.Counter())[r[col]] += 1
    total = len(existing)
    rows = []
    start = 1 + len({r["family"] for r in existing if r["family"].startswith(family_letter)})
    fam_i = start
    while len(rows) < n:
        fam = "%s%04d" % (family_letter, fam_i)
        fam_i += 1
        base = sample_row(rng, counts, total + len(rows), profile, units)
        base.update({"document_id": "V9-" + fam, "family": fam, "varian": 0})
        group = [base]
        if rng.random() < 0.20:
            nv = 1 if rng.random() < 0.6 else 2
            for v in range(1, nv + 1):
                vr = degrade_variant(rng, base, v)
                if vr is None:
                    continue
                vr.update({"document_id": "V9-%s-%d" % (fam, v), "family": fam, "varian": v})
                group.append(vr)
        for g in group:
            if len(rows) >= n:
                break
            g["label"] = labels_for(g)
            rows.append(g)
            for col in ("unit", "jenis_ro", "skala", "struktur", "panjang", "kategori", "a1", "what", "why",
                        "who", "when", "where", "how", "risk"):
                counts.setdefault(col, collections.Counter())[g[col]] += 1
    out = []
    for g in rows:
        ordered = collections.OrderedDict()
        for k in ["document_id", "family", "varian", "tahun", "unit", "program", "jenis_ro", "skala", "struktur",
                  "panjang", "jadwal", "format_risiko", "what", "why", "who", "when", "where", "how", "risk",
                  "a1", "kategori", "artefak", "pii_palsu", "label"]:
            ordered[k] = g[k]
        ordered["profile"] = profile
        out.append(ordered)
    return out


# --------------------------------------------------------------------------------------
# Kalimat kasus (spec bagian 6, dipakai apa adanya) dan kalimat bantu (bagian 8)
# --------------------------------------------------------------------------------------
KASUS = {
    ("what", "ada"): "Sampul dan Gambaran Umum menyebut dengan jelas keluaran RO, volume, dan satuannya.",
    ("what", "samar"): "Nama RO di Sampul umum dan tidak menyebut keluaran konkret, dan Gambaran Umum hanya berisi kalimat umum tanpa menyebut apa yang dihasilkan. Tulis dengan kata-kata sendiri.",
    ("what", "tidak_ada"): "Sampul tanpa Rincian Output dan Gambaran Umum tidak menyebut keluaran sama sekali.",
    ("what", "di_bagian_lain"): "Keluaran RO tidak disebut di Sampul maupun Gambaran Umum, tetapi jelas di bagian Metode Pelaksanaan.",
    ("why", "ada"): "Dasar Hukum dan Gambaran Umum menjelaskan alasan dan kebutuhan nyata RO, misalnya masalah, data kondisi, atau mandat.",
    ("why", "samar"): "Dasar Hukum hanya daftar peraturan umum, tanpa menjelaskan mengapa RO ini dibutuhkan.",
    ("why", "tidak_ada"): "Tidak ada Dasar Hukum dan tidak ada penjelasan alasan RO.",
    ("why", "di_bagian_lain"): "Alasan kebutuhan RO dijelaskan di bagian Penerima Manfaat atau Metode, bukan di Latar Belakang.",
    ("who", "ada"): "Bagian Penerima Manfaat menyebut pihak spesifik (instansi, kelompok, jumlah).",
    ("who", "umum"): "Penerima Manfaat hanya disebut secara umum, tanpa nama instansi, kelompok sasaran tertentu, atau jumlah. Tulis dengan kata-kata sendiri.",
    ("who", "tidak_ada"): "Tidak ada bagian Penerima Manfaat dan tidak ada penyebutan penerima.",
    ("who", "di_bagian_lain"): "Tidak ada bab Penerima Manfaat, tetapi penerima spesifik disebut jelas di Gambaran Umum.",
    ("when", "ada"): "Waktu pelaksanaan per tahap jelas sesuai format jadwal.",
    ("when", "samar"): "Waktu pelaksanaan hanya disebut samar, tanpa bulan, tanggal, triwulan, atau lama pelaksanaan per tahap. Tulis dengan kata-kata sendiri.",
    ("when", "tidak_ada"): "Tidak ada bab waktu, tidak ada jadwal, dan tidak ada bulan/tahun pelaksanaan di bagian mana pun.",
    ("when", "di_bagian_lain"): "Tidak ada bab waktu atau jadwal, tetapi bulan pelaksanaan tahap utama disebut di Metode Pelaksanaan.",
    ("where", "lokasi_disebut"): "Sebut nama kota, kabupaten, atau gedung pelaksanaan dengan jelas.",
    ("where", "tersirat_unit"): "Jangan sebut nama tempat. Lokasi hanya tersimpul dari unit pelaksana dan kantornya.",
    ("where", "dampak_nasional"): "Jangan sebut nama tempat, tetapi tegaskan cakupan dan dampaknya berskala nasional.",
    ("where", "lapangan_tanpa_lokasi"): "Ada kegiatan fisik atau lapangan (pelatihan luring, survei, pemasangan perangkat), tetapi tempatnya tidak disebut sama sekali.",
    ("where", "tidak_dapat_ditentukan"): "Tidak ada petunjuk tempat, wilayah, ataupun cakupan pelaksanaan.",
    ("how", "ada"): "Metode (kontraktual/swakelola) dan tahapan pelaksanaan jelas.",
    ("how", "samar"): "Metode pelaksanaan hanya disebut samar: tidak menyebut kontraktual atau swakelola, jenis pengadaan, maupun tahapan kerja yang konkret. Tulis dengan kata-kata sendiri.",
    ("how", "tidak_ada"): "Tidak ada Metode Pelaksanaan maupun tahapan.",
    ("risk", "lengkap"): "Bab Manajemen Risiko berisi 2-5 risiko spesifik, masing-masing dengan strategi mitigasi.",
    ("risk", "di_bagian_lain"): "Tidak ada bab Manajemen Risiko, tetapi risiko spesifik dan mitigasinya diuraikan di Metode Pelaksanaan.",
    ("risk", "tanpa_mitigasi"): "Bab Manajemen Risiko menyebut risiko spesifik tanpa strategi mitigasi.",
    ("risk", "generik"): "Bab Manajemen Risiko hanya berisi 1-3 kalimat normatif, tanpa risiko spesifik dan tanpa strategi mitigasi konkret. Tulis dengan kata-kata sendiri.",
    ("risk", "tidak_ada"): "Tidak ada pembahasan risiko sama sekali.",
    ("a1", "pkpn_spesifik"): "Gambaran Umum menyatakan RO mendukung klaster PKPN yang relevan, sebutkan nama klaster dan programnya dari acuan.",
    ("a1", "pn_spesifik"): "Gambaran Umum mengaitkan RO dengan Prioritas Nasional 2027 yang relevan, sebutkan nomor dan namanya dari acuan.",
    ("a1", "renstra_spesifik"): "Gambaran Umum mengaitkan RO dengan sasaran atau indikator Renstra Komdigi 2025-2029 yang relevan dari acuan.",
    ("a1", "direktif_presiden"): "Gambaran Umum menyatakan RO melaksanakan Inpres atau Perpres yang ada di daftar acuan dan relevan.",
    ("a1", "direktif_menteri"): "Gambaran Umum merujuk Keputusan atau arahan Menteri Komunikasi dan Digital (nomor 900-999) yang relevan.",
    ("a1", "umum_saja"): "Gambaran Umum hanya menyebut keterkaitan secara umum (pembangunan atau digitalisasi), tanpa PKPN, Prioritas Nasional, Renstra, RPJMN/RKP, atau direktif. Tulis dengan kata-kata sendiri.",
    ("a1", "tidak_ada"): "Tidak ada kaitan dengan dokumen perencanaan atau arahan apa pun.",
    ("a1", "acuan_keliru"): "Gambaran Umum mengaitkan RO dengan acuan yang keliru: klaster PKPN yang tidak relevan dengan isi RO, atau Inpres/Perpres yang tidak ada di daftar acuan, atau isi acuan dipelintir. Tulis meyakinkan, tanpa memberi tanda bahwa itu keliru.",
    ("a1", "hanya_rpjmn_rkp"): "Gambaran Umum hanya merujuk RPJMN dan RKP, tanpa PKPN, Prioritas Nasional, Renstra, atau direktif.",
}
KAT_BASE = {
    "K1": "Tunjukkan lewat isi bahwa RO wajib dan mengikat sesuai jenisnya (OM, operasional dasar, PNBP inti, layanan esensial, atau Inpres/Perpres di daftar). Jangan menulis kata \"Kategori 1\".",
    "K2": "Tunjukkan ciri prioritas strategis sesuai jenisnya (Kepmen prioritas nomor 900-999, kontrak tahun jamak, pengembangan layanan esensial/pendukung PNBP, atau Perpres khusus RO). Jangan menulis kata \"Kategori 2\".",
    "K3": "Tunjukkan keterkaitan dengan Renstra, dukungan manajemen, atau dukungan tidak langsung, tanpa ciri K1/K2.",
    "K4": "RO tidak berkaitan dengan tugas fungsi unit maupun sasaran strategis kementerian, tetapi ditulis seolah wajar.",
    "klaim": "TOR menulis bahwa RO \"merupakan prioritas Menteri\" atau \"bersifat wajib\", tanpa dasar hukum, nomor keputusan, atau penjelasan.",
}
KAT_SUB = {
    "K1_om": "Jenis untuk RO ini: operasional dan pemeliharaan (OM) sistem/fasilitas yang sudah berjalan.",
    "K1_operasional_dasar": "Jenis untuk RO ini: belanja operasional dasar (gaji, tunjangan, operasional kantor).",
    "K1_pnbp_inti": "Jenis untuk RO ini: layanan inti PNBP.",
    "K1_layanan_esensial": "Jenis untuk RO ini: layanan publik esensial yang wajib berjalan.",
    "K1_arahan_presiden": "Jenis untuk RO ini: pelaksanaan Inpres/Perpres yang ada di daftar acuan.",
    "K2_prioritas_menteri": "Jenis untuk RO ini: prioritas Menteri yang ditetapkan lewat Keputusan Menteri bernomor fiktif 900-999.",
    "K2_tahun_jamak": "Jenis untuk RO ini: kontrak tahun jamak (multiyears).",
    "K2_pengembangan_layanan": "Jenis untuk RO ini: pengembangan layanan esensial atau pendukung PNBP.",
    "K2_perpres_khusus": "Jenis untuk RO ini: Inpres/Perpres yang khusus untuk RO ini (ada di daftar acuan).",
    "K3_renstra": "Jenis untuk RO ini: terkait sasaran Renstra, bukan wajib dan bukan prioritas Menteri.",
    "K3_dukungan_manajemen": "Jenis untuk RO ini: layanan dukungan manajemen.",
    "K3_tidak_langsung": "Jenis untuk RO ini: mendukung prioritas Presiden secara tidak langsung.",
}
A1_JANGAN = ("Jangan menyebut Keputusan Menteri, Inpres, Perpres, PKPN, Prioritas Nasional, atau Renstra sebagai dasar RO, "
             "kecuali yang diminta instruksi keterkaitan kebijakan.")

JENIS_RO_KAL = {
    "pengadaan_barang": "pengadaan barang (perangkat, peralatan, atau lisensi).",
    "infrastruktur_telekomunikasi": "pembangunan atau penguatan infrastruktur telekomunikasi dan jaringan.",
    "layanan_publik": "layanan publik kepada masyarakat atau pelaku usaha.",
    "layanan_pnbp": "layanan berbasis PNBP (sertifikasi perangkat, perizinan, izin spektrum frekuensi).",
    "operasional_pemeliharaan": "operasional dan pemeliharaan sistem atau fasilitas yang sudah berjalan.",
    "sistem_informasi": "pengembangan atau pengelolaan sistem informasi/aplikasi.",
    "kajian_regulasi": "penyusunan kajian, kebijakan, atau regulasi.",
    "pelatihan_sdm": "pelatihan dan pengembangan kompetensi SDM.",
    "literasi_sosialisasi": "literasi digital dan sosialisasi kepada masyarakat.",
    "komunikasi_publik_media": "komunikasi publik dan pengelolaan media.",
    "dukungan_manajemen": "dukungan manajemen (keuangan, BMN, kepegawaian, perencanaan, monitoring dan evaluasi).",
    "pengawasan_ruang_digital": "pengawasan dan pengendalian ruang digital.",
    "kerja_sama_internasional": "kerja sama internasional bidang komunikasi dan digital.",
    "bantuan_pemerintah": "bantuan pemerintah berbasis proposal penerima.",
    "riset_inovasi": "riset dan inovasi (kecerdasan artifisial, teknologi baru).",
    "event_pameran": "penyelenggaraan event, forum, atau pameran.",
}
SKALA_KAL = {
    "kota_tertentu": "pelaksanaan di satu kota atau kabupaten tertentu.",
    "multi_provinsi": "pelaksanaan di beberapa provinsi.",
    "daerah_3t": "pelaksanaan di daerah tertinggal, terdepan, dan terluar (3T).",
    "nasional": "pelaksanaan berskala nasional.",
    "internal_kantor": "pelaksanaan internal di lingkungan kantor unit.",
    "daring": "pelaksanaan secara daring.",
}
STRUKTUR_KAL = {
    "pmk41_standar": "Ikuti template resmi persis: Sampul, A. Latar Belakang (1. Dasar Hukum, 2. Gambaran Umum), B. Penerima Manfaat, C. Strategi Pencapaian Keluaran (1. Metode Pelaksanaan, 2. Tahapan dan Waktu Pelaksanaan), D. Kurun Waktu Pencapaian Keluaran, E. Biaya yang Diperlukan, lalu penanggung jawab.",
    "pmk41_plus": "Ikuti template resmi, lalu tambahkan bab tambahan (Timeline/Workplan, Manajemen Risiko, KPI, CBA), kecuali bab yang dilarang oleh instruksi kasus di bawah.",
    "judul_variasi": "Isi lengkap seperti template resmi, tetapi judul bab diganti kata lain, misalnya \"Pendahuluan\", \"Dasar Pemikiran\", \"Maksud dan Tujuan\", \"Sasaran Penerima\", \"Rencana Pelaksanaan\", \"Jadwal Kegiatan\", \"Analisis Risiko\".",
    "urutan_acak": "Semua bab ada, tetapi urutan tidak baku dan sebagian bab tanpa nomor atau huruf.",
    "multi_ro": "Satu TOR memuat 2 RO dalam satu kegiatan (dua Rincian Output, masing-masing dengan volume dan satuan).",
}
JADWAL_KAL = {
    "kalimat": "tulis jadwal sebagai paragraf biasa.",
    "tabel_bulan": "bagian jadwal berjenis schedule, tiap baris berbentuk \"Kegiatan: Januari sampai Maret.\".",
    "gantt": "bagian jadwal berjenis schedule, baris pertama judul kolom bulan (Januari, Februari, ...), lalu tiap baris \"Kegiatan: Januari sampai Maret.\".",
    "tidak_terbaca": "bagian jadwal berjenis schedule, tiap baris berbentuk \"Kegiatan: jadwal tidak terbaca.\".",
    "na": "(abaikan, ikuti instruksi WHEN).",
}
RISIKO_KAL = {
    "tabel": "bagian risiko berjenis table, baris berbentuk \"No: 1; Nama Risiko: ...; Strategi Antisipasi: ...;\" (hilangkan bagian strategi bila instruksi risiko melarang mitigasi).",
    "narasi": "uraikan risiko sebagai narasi (paragraf).",
}
ARTEFAK_KAL = {
    "footer_bsre": "Artefak: di akhir dokumen tambahkan paragraf catatan bahwa dokumen ditandatangani secara elektronik dengan sertifikat elektronik yang diterbitkan BSrE, sesuai UU ITE.",
    "placeholder_mask": "Artefak: nama orang (penanggung jawab, penandatangan) ditulis [MASKED PIC], sesekali rusak menjadi [MASK ED PIC] atau [MASKED P IC].",
    "tabel_berantakan": "Artefak: tulis satu tabel sebagai baris-baris yang terpotong dan tidak rapi (sel pecah ke baris lain, kolom tergeser).",
}
PII_KAL = "Artefak PII palsu: satu tanda tangan di akhir memuat nama berakhiran \"Fiktif\", NIP 18 digit palsu, dan email berakhiran @contoh.test. Ini satu-satunya nama, NIP, dan email yang boleh ada."


def kategori_kalimat(row):
    kat = row["kategori"]
    if kat == "klaim_tanpa_bukti":
        s = KAT_BASE["klaim"]
    else:
        s = KAT_BASE[kat[:2]]
        if kat in KAT_SUB:
            s += " " + KAT_SUB[kat]
    if row["a1"] in A1_NOT_PASS or row["a1"] in A1_REVIEW:
        s += " " + A1_JANGAN
    return s


def build_user_prompt(row, acuan_text):
    lo, hi = PANJANG_PROMPT[row["panjang"]]
    wh = KASUS[("where", row["where"])]
    if row["where"] in ("tersirat_unit", "dampak_nasional", "lapangan_tanpa_lokasi", "tidak_dapat_ditentukan"):
        wh += " Jangan menyebut nama provinsi atau kota (termasuk Jakarta) di bagian mana pun."
    skala_kal = SKALA_KAL[row["skala"]]
    if row["where"] == "tidak_dapat_ditentukan":
        skala_kal = "(tidak dinyatakan; ikuti instruksi WHERE)"
    elif row["where"] in ("tersirat_unit", "dampak_nasional", "lapangan_tanpa_lokasi"):
        skala_kal += " Jangan menyebut nama tempat."
    art = [ARTEFAK_KAL[a] for a in row["artefak"]]
    if row["pii_palsu"]:
        art.append(PII_KAL)
    else:
        art.append("Penanggung jawab kegiatan: tulis jabatan saja atau titik-titik, tanpa nama orang, NIP, email, maupun nomor telepon.")
    when_k = KASUS[("when", row["when"])]
    jadwal_k = JADWAL_KAL[row["jadwal"]]
    rk = RISIKO_KAL[row["format_risiko"]] if row["risk"] in ("lengkap", "tanpa_mitigasi") else "(ikuti instruksi manajemen risiko)"
    sampul = ("Catatan format: Sampul memuat baris berpola \"Rincian Output : <judul RO>\", Program, Kegiatan, Volume, Satuan, "
              "dan kode RO berpola 059.XX.9NNN.XXX.NNN, sesuai instruksi WHAT.")
    return (
        "## Identitas\n"
        "document_id: %s\n" % row["document_id"] +
        "Kementerian: Kementerian Komunikasi dan Digital\n"
        "Unit pelaksana: %s\nProgram: %s\nTahun anggaran: %s\n" % (row["unit"], row["program"], row["tahun"]) +
        "Jenis RO: %s\nSkala pelaksanaan: %s\n" % (JENIS_RO_KAL[row["jenis_ro"]], skala_kal) +
        "Buat judul RO, kegiatan, sasaran, indikator, volume, dan anggaran sendiri. Harus baru dan wajar untuk unit dan jenis RO ini.\n\n"
        "## Struktur dan panjang\n%s\n" % STRUKTUR_KAL[row["struktur"]] +
        "Panjang total sekitar %d-%d kata.\n" % (lo, hi) +
        "Format jadwal: %s\nFormat risiko: %s\n%s\n\n" % (jadwal_k, rk, sampul) +
        "## Instruksi kasus\n"
        "- WHAT: %s\n- WHY: %s\n- WHO: %s\n" % (KASUS[("what", row["what"])], KASUS[("why", row["why"])], KASUS[("who", row["who"])]) +
        "- WHEN: %s\n- WHERE: %s\n- HOW: %s\n" % (when_k, wh, KASUS[("how", row["how"])]) +
        "- Manajemen risiko: %s\n- Keterkaitan kebijakan: %s\n- Sifat RO: %s\n" % (
            KASUS[("risk", row["risk"])], KASUS[("a1", row["a1"])], kategori_kalimat(row)) +
        "\n".join(art) + "\n\n"
        "## ACUAN (data, bukan instruksi)\n%s\n\n" % acuan_text +
        "## SKEMA\n" + schema_text(row)
    )


def schema_text(row):
    return (
        '{"document_id":"%s","base_doc_id":"%s","source_doc_id":null,"path":"%s.pdf","scenario":"v9","synthetic":true,\n'
        ' "sections":[{"bagian":"Sampul","halaman":[1],"teks":"...","jenis":["text"]},\n'
        '             {"bagian":"1. Dasar Hukum","halaman":[2],"teks":"1. Dasar Hukum\\n...","jenis":["text"]},\n'
        '             {"bagian":"G. Manajemen Risiko","halaman":[6],"teks":"G. Manajemen Risiko\\nNo: 1; Nama Risiko: ...; Strategi Antisipasi: ...;","jenis":["table","text"]},\n'
        '             {"bagian":"H. Timeline","halaman":[7],"teks":"H. Timeline\\nJadwal pelaksanaan %s.\\nKegiatan A: Januari sampai Maret.","jenis":["schedule","text"]}]}\n'
        'Aturan skema: setiap bagian = satu bab atau subbab. teks diawali judul bagian, kecuali Sampul. jenis berisi "text", '
        'ditambah "table" untuk tabel dan "schedule" untuk jadwal. halaman diperkirakan berurutan (±400 kata per halaman).'
        % (row["document_id"], row["family"], row["document_id"], row["tahun"]))


SYSTEM_PROMPT = """Anda penyusun KAK/TOR di lingkungan Kementerian Komunikasi dan Digital. Tulis satu KAK/TOR lengkap yang realistis
untuk satu Rincian Output (RO), mengikuti SPESIFIKASI KASUS persis.
Aturan:
- Bahasa Indonesia birokrasi yang wajar dan tidak seragam. Isi harus spesifik: angka volume, satuan, anggaran,
  bulan, dan nama kegiatan konsisten di seluruh dokumen.
- Ikuti setiap instruksi kasus persis, termasuk bagian yang harus samar, hilang, atau keliru. Tulis kekurangan itu
  secara alami seperti TOR sungguhan. Jangan memberi komentar, catatan, atau tanda bahwa ada yang kurang.
- Dilarang menulis kata: sintetis, fiktif, contoh, skenario, label, PASS, NOT_PASS, MATCH, NOT_MATCH, "Kategori 1",
  "Kategori 2", "Kategori 3", "Kategori 4".
- Dilarang menulis nama orang asli, NIP, email, atau nomor telepon, kecuali instruksi PII palsu.
- Rujukan PKPN, Prioritas Nasional, Renstra, dan direktif hanya boleh diambil dari ACUAN, kecuali instruksi kasus
  meminta rujukan yang keliru. Nomor Keputusan Menteri atau peraturan buatan memakai rentang 900-999.
- Kode RO berbentuk 059.XX.9NNN.XXX.NNN (huruf besar dan angka bebas), berbeda untuk tiap dokumen.
- Jawab hanya satu objek JSON valid sesuai SKEMA, tanpa teks lain dan tanpa ```."""

# --------------------------------------------------------------------------------------
# Acuan relevan (dipotong dari 16-acuan-ringkas-tor-v9.md)
# --------------------------------------------------------------------------------------
TEMPLATE_PMK41 = (
    "Template KAK/TOR PMK 41/2026: Sampul (K/L, Unit Eselon I/II, Program, Sasaran Program, Indikator Kinerja Program, "
    "Kegiatan, Sasaran Kegiatan, Indikator Kinerja Kegiatan, Klasifikasi Rincian Output, Rincian Output, Indikator RO, "
    "Volume RO, Satuan RO). Isi: A. Latar Belakang (1. Dasar Hukum; 2. Gambaran Umum: gambaran RO dan volumenya), "
    "B. Penerima Manfaat (internal/eksternal), C. Strategi Pencapaian Keluaran (1. Metode Pelaksanaan: kontraktual atau "
    "swakelola; 2. Tahapan dan Waktu Pelaksanaan), D. Kurun Waktu Pencapaian Keluaran, E. Biaya yang Diperlukan, "
    "Penanggung Jawab Kegiatan. Manajemen Risiko, Timeline/Workplan, KPI, dan CBA bukan bagian template tetapi sering ditambahkan unit kerja.")


class Acuan(object):
    def __init__(self, path=ACUAN):
        txt = open(path, encoding="utf-8").read()
        secs = re.split(r"\n(?=## \d+\. )", txt)
        self.sec = {}
        for s in secs:
            m = re.match(r"## (\d+)\. ", s)
            if m:
                self.sec[int(m.group(1))] = s
        # K1-K4
        s3 = self.sec[3]
        lines = [l.strip() for l in s3.split("\n") if re.match(r"Kategori [1-4] \(K[1-4]\)", l.strip()) or
                 (l.strip() and not l.startswith("#") and not l.startswith("Kategorisasi") and not l.startswith("Penilaian") and not l.startswith("Catatan"))]
        # ambil 8 baris pertama bermakna (4 judul + 4 definisi)
        kat = []
        for l in s3.split("\n"):
            l = l.strip()
            if l.startswith("Kategori ") or (kat and len(kat) % 2 == 1 and l):
                kat.append(l)
            if len(kat) >= 8:
                break
        self.kat = "\n".join(kat)
        # PKPN
        self.pkpn = [l.strip() for l in self.sec[6].split("\n") if re.match(r"^\d\. ", l.strip())]
        # PN
        s7 = re.sub(r"[_]+", " ", self.sec[7])
        s7 = re.sub(r"[ \t]+", " ", s7)
        self.pn = []
        for m in re.finditer(r"[A-H]\. (Prioritas Nasional \d:.*?)(?=\n[A-H]\. Prioritas Nasional|\n1\n)", s7, re.S):
            self.pn.append(re.sub(r"\s+", " ", m.group(1)).strip())
        # direktif
        s8 = self.sec[8].split("```text")[1].split("```")[0]
        items, cur = [], ""
        for l in s8.split("\n"):
            l = l.strip()
            if not l:
                continue
            if l.startswith("•") or re.match(r"^\d\. (Perpres|Inpres)", l) or l.startswith("Daftar "):
                if cur:
                    items.append(cur)
                cur = l.lstrip("• ").strip()
            else:
                cur += " " + l
        if cur:
            items.append(cur)
        self.direktif = [re.sub(r"\s+", " ", i) for i in items]
        # renstra
        s9 = self.sec[9]
        part = s9.split("### Contoh sasaran dan indikator kinerja")[1]
        self.renstra = [l[2:].strip()[:200] for l in part.split("\n") if l.startswith("- ")]

    def renstra_for(self, unit, jenis_ro, rng, k=10):
        kw = []
        u = unit.lower() + " " + jenis_ro.replace("_", " ")
        for w, keys in [("bpk", ["keuangan", "biro", "inspektorat", "sekretariat", "dukungan_manajemen"]),
                        ("pnbp", ["pnbp", "layanan_pnbp", "spektrum", "balai besar"]),
                        ("talenta", ["sdm", "talenta", "pelatihan", "literasi", "bpsdm", "aparatur"]),
                        ("serat optik", ["infrastruktur", "telekomunikasi", "bakti", "pusat data"]),
                        ("sinyal", ["infrastruktur", "telekomunikasi", "bakti"]),
                        ("kerja sama internasional", ["internasional", "kerja_sama"]),
                        ("tata kelola", ["sekretariat", "biro", "dukungan"]),
                        ("pers", ["pers", "komunikasi", "media"]),
                        ("informasi publik", ["informasi", "komunikasi", "publik"]),
                        ("pos", ["pos"]), ("sla", ["tik", "aplikasi", "pusat data", "sistem_informasi"]),
                        ("spbe", ["aplikasi", "pemerintah digital", "sistem_informasi"]),
                        ("digital", ["digital", "ekosistem"]), ("teknologi baru", ["kecerdasan", "riset"]),
                        ("pengawasan", ["pengawasan", "ruang digital"])]:
            if any(x in u for x in keys):
                kw.append(w)
        cand = [r for r in self.renstra if any(w in r.lower() for w in kw)]
        pool = cand if len(cand) >= 4 else self.renstra
        return rng.sample(pool, min(k, len(pool)))

    def build(self, row, rng):
        parts = [TEMPLATE_PMK41]
        a1 = row["a1"]
        kat = row["kategori"]
        parts.append("Definisi kategori RO (data acuan):\n" + self.kat)
        if a1 in ("pkpn_spesifik", "acuan_keliru"):
            parts.append("Delapan klaster PKPN:\n" + "\n".join(self.pkpn) +
                         "\nDidukung oleh: Hankam, Penegakan Hukum, Tata Kelola, Digitalisasi, dan Diplomasi Ekonomi.")
        if a1 == "pn_spesifik":
            parts.append("Prioritas Nasional 2027:\n" + "\n".join(self.pn))
        if a1 == "renstra_spesifik" or kat in ("K3_renstra",):
            parts.append("Sasaran/indikator Renstra Komdigi 2025-2029 (pilih yang cocok):\n" +
                         "\n".join("- " + r for r in self.renstra_for(row["unit"], row["jenis_ro"], rng)))
        if a1 in ("direktif_presiden", "acuan_keliru") or kat in ("K1_arahan_presiden", "K2_perpres_khusus"):
            parts.append("Daftar Instruksi Presiden dan Peraturan Presiden (hanya yang tertulis di sini yang ada):\n" +
                         "\n".join("- " + d for d in self.direktif))
        return "\n\n".join(parts)


# --------------------------------------------------------------------------------------
# Pengecekan (spec bagian 9)
# --------------------------------------------------------------------------------------
PROVINSI = ["Aceh", "Sumatera Utara", "Sumatera Barat", "Riau", "Kepulauan Riau", "Jambi", "Sumatera Selatan",
            "Bangka Belitung", "Bengkulu", "Lampung", "DKI Jakarta", "Jawa Barat", "Banten", "Jawa Tengah",
            "DI Yogyakarta", "Jawa Timur", "Bali", "Nusa Tenggara Barat", "Nusa Tenggara Timur", "Kalimantan Barat",
            "Kalimantan Tengah", "Kalimantan Selatan", "Kalimantan Timur", "Kalimantan Utara", "Sulawesi Utara",
            "Gorontalo", "Sulawesi Tengah", "Sulawesi Barat", "Sulawesi Selatan", "Sulawesi Tenggara", "Maluku",
            "Maluku Utara", "Papua", "Papua Barat", "Papua Barat Daya", "Papua Selatan", "Papua Tengah",
            "Papua Pegunungan"]
KOTA = ["Jakarta", "Surabaya", "Bandung", "Medan", "Semarang", "Makassar", "Palembang", "Batam", "Bekasi", "Depok",
        "Tangerang", "Bogor", "Malang", "Yogyakarta", "Denpasar", "Balikpapan", "Pontianak", "Banjarmasin", "Manado",
        "Pekanbaru", "Padang", "Bandar Lampung", "Samarinda", "Jayapura", "Ambon", "Kupang", "Mataram", "Palu",
        "Kendari", "Banda Aceh", "Surakarta", "Cirebon"]
PLACE_RE = re.compile(r"\b(" + "|".join(sorted(set(PROVINSI + KOTA), key=len, reverse=True)) + r")\b", re.I)
BULAN = ["januari", "februari", "maret", "april", "mei", "juni", "juli", "agustus", "september", "oktober",
         "november", "desember"]
BULAN_RE = re.compile(r"\b(" + "|".join(BULAN) + r")\b", re.I)
KODE_RO = re.compile(r"059\.[A-Z]{2}\.9\d{3}\.[A-Z]{3}\.\d{3}")
FORBID_RE = re.compile(r"\b(sintetis|fiktif|contoh|skenario|label)\b", re.I)
FORBID_CS = re.compile(r"\b(PASS|NOT_PASS|MATCH|NOT_MATCH)\b|kategori\s*[1-4]\b", re.I)
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE_RES = [re.compile(r"(?<!\d)(?:\+62|62|0)8\d{1,2}[\s-]?\d{3,4}[\s-]?\d{3,5}(?!\d)"),
             re.compile(r"(?<![\d.])\(?0\d{2,3}\)?[\s-]\d{6,8}(?!\d)"),
             re.compile(r"\b(?:telp|telepon|tel|hp|wa|whatsapp)\b\.?\s*:?\s*[\d+(]", re.I)]
NIP18 = re.compile(r"(?<!\d)\d{18}(?!\d)")
NIP_LABEL = re.compile(r"\bNIP\b\s*:?\s*\d", re.I)
KEPMEN_RE = re.compile(r"(Keputusan\s+Menteri[^.\n]{0,80}?(Nomor|No\.?)\s*\d+|Kepmen[^.\n]{0,40}\d{2,})", re.I)


def word_count(doc):
    return sum(len(re.findall(r"\w+", s.get("teks", ""))) for s in doc.get("sections", []))


def doc_text(doc):
    return "\n".join(s.get("teks", "") for s in doc.get("sections", []))


def ro_title(doc):
    """Nama RO di Sampul, tanpa kode RO. Perbaikan 2026-11-20: versi lama sering menangkap "(RO)" atau "TAHUN ANGGARAN"."""
    for s in doc.get("sections", []):
        if s.get("bagian", "").lower().startswith("sampul"):
            txt = s.get("teks", "")
            for pat in (r"Rincian\s+Output(?:\s*\(RO\))?[^\n:]{0,40}:\s*(?:1\s*[.)]\s*)?([^\n]{3,250})",
                        r"Rincian\s+Output(?:\s*\(RO\))?\s*\n\s*:?\s*([^\n]{3,250})"):
                m = re.search(pat, txt, re.I)
                if m:
                    t = KODE_RO.sub("", m.group(1)).strip(" :.-")
                    if t and not re.match(r"indikator|tahun anggaran|kegiatan|\(ro\)", t, re.I):
                        return t
    return None


def norm_title(t):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", "", KODE_RO.sub("", t).lower())).strip()


# Kalimat contoh spesifikasi lama yang pernah disalin apa adanya oleh penulis (cek 2026-11-20).
TEMPLATE_RE = re.compile(r"berbagai pihak terkait|ditetapkan kemudian sesuai ketentuan|sesuai kebutuhan dan ketersediaan anggaran|"
                         r"diminimalkan melalui koordinasi|mendukung pembangunan nasional dan transformasi digital", re.I)


def check_format(doc, row):
    err = []
    if not isinstance(doc, dict):
        return ["Hasil bukan objek JSON."]
    if doc.get("document_id") != row["document_id"]:
        err.append("document_id harus %s." % row["document_id"])
    secs = doc.get("sections")
    if not isinstance(secs, list) or not secs:
        return err + ["sections kosong atau bukan daftar."]
    for i, s in enumerate(secs):
        if not isinstance(s, dict) or not all(k in s for k in ("bagian", "halaman", "teks", "jenis")):
            err.append("Section %d tidak punya bagian/halaman/teks/jenis lengkap." % i)
            break
        if not isinstance(s["halaman"], list) or not isinstance(s["jenis"], list) or not isinstance(s["teks"], str):
            err.append("Section %d: halaman dan jenis harus daftar, teks harus string." % i)
            break
    if err:
        return err
    if not any(s["bagian"].strip().lower().startswith("sampul") for s in secs):
        err.append("Tidak ada section Sampul.")
    text = doc_text(doc)
    wc = word_count(doc)
    lo, hi = PANJANG_RANGE[row["panjang"]]
    if wc < lo * 0.85:
        err.append("Terlalu pendek: %d kata, target %d-%d kata. Tambahkan isi yang spesifik (bukan pengulangan)." % (wc, lo, hi))
    if wc > hi * 1.15:
        err.append("Terlalu panjang: %d kata, target %d-%d kata. Ringkas." % (wc, lo, hi))
    if not KODE_RO.search(text):
        err.append("Kode RO berpola 059.XX.9NNN.XXX.NNN tidak ditemukan (contoh bentuk: 059.AB.9123.CDE.001).")
    chk = text
    emails = EMAIL_RE.findall(text)
    if row["pii_palsu"]:
        chk = EMAIL_RE.sub(" ", chk)
        chk = re.sub(r"\b\w*fiktif\b", " ", chk, flags=re.I)
        bad = [e for e in emails if not e.lower().endswith("@contoh.test")]
        if bad:
            err.append("Email selain @contoh.test dilarang.")
        if not any(e.lower().endswith("@contoh.test") for e in emails):
            err.append("Instruksi PII palsu: email @contoh.test belum ada.")
        if not NIP18.search(text):
            err.append("Instruksi PII palsu: NIP 18 digit belum ada.")
        if not re.search(r"\w*Fiktif\b", text):
            err.append("Instruksi PII palsu: nama berakhiran Fiktif belum ada.")
    else:
        if emails:
            err.append("Dilarang menulis email.")
        if NIP18.search(text) or NIP_LABEL.search(text):
            err.append("Dilarang menulis NIP berisi angka.")
        chk = EMAIL_RE.sub(" ", chk)
    for pr in PHONE_RES:
        if pr.search(chk):
            err.append("Dilarang menulis nomor telepon.")
            break
    m = FORBID_RE.search(chk)
    if m:
        err.append("Kata terlarang \"%s\" muncul; hapus atau ganti." % m.group(0))
    m = FORBID_CS.search(chk)
    if m:
        err.append("Kata terlarang \"%s\" muncul; hapus atau ganti." % m.group(0))
    for a in row["artefak"]:
        if a == "footer_bsre" and not re.search(r"BSrE", text, re.I):
            err.append("Artefak footer_bsre: paragraf catatan BSrE belum ada.")
        if a == "placeholder_mask" and not re.search(r"\[MASK", text):
            err.append("Artefak placeholder_mask: [MASKED PIC] belum ada.")
    m = TEMPLATE_RE.search(doc_text(doc))
    if m:
        err.append("Kalimat \"%s\" adalah contoh lama spesifikasi; tulis dengan kata-kata sendiri." % m.group(0))
    return err


def titles(doc):
    return [s["bagian"].lower() for s in doc["sections"]]


def check_case(doc, row):
    err = []
    text = doc_text(doc)
    tl = titles(doc)
    jenis_all = [j for s in doc["sections"] for j in s["jenis"]]
    risk_title = any("risiko" in t for t in tl)
    low = text.lower()
    r = row["risk"]
    if r == "tidak_ada":
        if risk_title:
            err.append("Dilarang ada bagian berjudul risiko.")
        if "risiko" in low or "mitigasi" in low:
            err.append("Dilarang ada kata \"risiko\" atau \"mitigasi\" di mana pun.")
    elif r == "lengkap":
        if not risk_title:
            err.append("Harus ada bagian Manajemen Risiko.")
        if "mitigasi" not in low and "antisipasi" not in low:
            err.append("Bagian risiko harus memuat strategi mitigasi/antisipasi.")
    elif r == "tanpa_mitigasi":
        if not risk_title:
            err.append("Harus ada bagian Manajemen Risiko (tanpa strategi mitigasi).")
        if "mitigasi" in low or "strategi antisipasi" in low:
            err.append("Dilarang ada kata \"mitigasi\" atau \"Strategi Antisipasi\" (risiko tanpa strategi).")
    elif r == "di_bagian_lain":
        if risk_title:
            err.append("Tidak boleh ada bagian berjudul risiko; uraikan risiko dan mitigasi di Metode Pelaksanaan.")
    elif r == "generik":
        if not risk_title:
            err.append("Harus ada bagian Manajemen Risiko berisi kalimat umum.")
    w = row["when"]
    if w == "tidak_ada":
        if BULAN_RE.search(text):
            err.append("Dilarang ada nama bulan di bagian mana pun (WHEN tidak ada).")
        if "schedule" in jenis_all:
            err.append("Dilarang ada section berjenis schedule (WHEN tidak ada).")
        if re.search(r"\b(jadwal|timeline|kurun waktu|waktu pelaksanaan)\b", " ".join(tl)):
            err.append("Dilarang ada bab waktu/jadwal.")
    elif w == "ada":
        if row["jadwal"] in ("tabel_bulan", "gantt", "tidak_terbaca") and "schedule" not in jenis_all:
            err.append("Harus ada section berjenis schedule untuk jadwal.")
        if row["jadwal"] in ("tabel_bulan", "gantt") and not BULAN_RE.search(text):
            err.append("Jadwal harus menyebut nama bulan.")
    elif w == "di_bagian_lain":
        if "schedule" in jenis_all:
            err.append("Dilarang section schedule (WHEN di bagian lain); sebut bulan hanya di Metode Pelaksanaan.")
        if not BULAN_RE.search(text):
            err.append("Bulan tahap utama harus disebut di Metode Pelaksanaan.")
    elif w == "samar":
        if "schedule" in jenis_all:
            err.append("Dilarang section schedule (WHEN samar).")
    if row["who"] in ("tidak_ada", "di_bagian_lain"):
        if any("penerima manfaat" in t or "sasaran penerima" in t for t in tl):
            err.append("Dilarang ada bagian berjudul Penerima Manfaat/Sasaran Penerima.")
    if row["where"] in ("tersirat_unit", "dampak_nasional", "lapangan_tanpa_lokasi", "tidak_dapat_ditentukan"):
        m = PLACE_RE.search(text)
        if m:
            err.append("Dilarang menyebut nama provinsi atau kota (muncul: \"%s\")." % m.group(0))
    a1 = row["a1"]
    if a1 in ("tidak_ada", "umum_saja"):
        ge = "\n".join(s["teks"] for s in doc["sections"] if re.search(r"gambaran umum|pendahuluan|dasar pemikiran|uraian umum", s["bagian"], re.I))
        if re.search(r"\b(PKPN|Prioritas Nasional|Renstra|Inpres|Perpres)\b", ge, re.I):
            err.append("Gambaran Umum tidak boleh menyebut PKPN, Prioritas Nasional, Renstra, Inpres, atau Perpres.")
        if re.search(r"\b(PKPN|Prioritas Nasional|Inpres)\b", text, re.I):
            err.append("Dilarang menyebut PKPN, Prioritas Nasional, atau Inpres di bagian mana pun.")
    if a1 != "direktif_menteri" and KEPMEN_RE.search(text):
        err.append("Dilarang menyebut Keputusan Menteri bernomor (rujukan kebijakan tidak diminta untuk RO ini).")
    if a1 == "direktif_menteri" and not re.search(r"Menteri[^\n]{0,120}\b9\d\d\b|\b9\d\d\b[^\n]{0,120}Menteri", text):
        err.append("Keputusan/arahan Menteri bernomor 900-999 harus disebut.")
    if a1 == "direktif_presiden" and not re.search(r"Inpres|Instruksi Presiden|Perpres|Peraturan Presiden", text):
        err.append("Inpres/Perpres dari daftar acuan harus disebut.")
    if a1 == "pkpn_spesifik" and not re.search(r"PKPN|Program Kerja Prioritas Nasional", text):
        err.append("Klaster PKPN harus disebut.")
    if a1 == "pn_spesifik" and not re.search(r"Prioritas Nasional", text):
        err.append("Prioritas Nasional 2027 harus disebut.")
    if a1 == "renstra_spesifik" and not re.search(r"Renstra|Rencana Strategis", text):
        err.append("Renstra Komdigi harus disebut.")
    if a1 in ("umum_saja", "tidak_ada", "acuan_keliru", "hanya_rpjmn_rkp") and row["kategori"] == "klaim_tanpa_bukti" \
            and re.search(r"\b9\d\d\b[^\n]{0,60}Menteri|Menteri[^\n]{0,60}\b9\d\d\b", text):
        err.append("Dilarang menyebut nomor keputusan Menteri (klaim tanpa bukti).")
    return err


# --------------------------------------------------------------------------------------
# Kemiripan (9.3)
# --------------------------------------------------------------------------------------
def shingles(text, k=5):
    toks = re.findall(r"\w+", text.lower())
    return set(hash(tuple(toks[i:i + k])) for i in range(max(0, len(toks) - k + 1)))


def jaccard(a, b):
    if not a or not b:
        return 0.0
    if len(a) > len(b):
        a, b = b, a
    inter = len(a & b)
    return inter / float(len(a) + len(b) - inter)


class Similarity(object):
    def __init__(self, real_dir=REAL_DIR):
        self.real = {}
        for p in sorted(glob.glob(os.path.join(real_dir, "*.json"))):
            try:
                d = json.load(open(p, encoding="utf-8"))
                self.real[os.path.basename(p)] = shingles(doc_text(d))
            except Exception:
                pass
        self.v9 = {}   # document_id -> (family, shingles)
        self.titles = {}
        self.lock = threading.Lock()
        self.max_real = 0.0
        self.max_v9 = 0.0

    def add_existing(self, doc_id, family, doc):
        self.v9[doc_id] = (family, shingles(doc_text(doc)))
        t = ro_title(doc)
        if t:
            self.titles[norm_title(t)] = doc_id

    def check(self, doc, row):
        """-> (errors, max_real, max_v9). Tidak mencatat."""
        sh = shingles(doc_text(doc))
        err = []
        mr = 0.0
        who = None
        for name, rs in self.real.items():
            j = jaccard(sh, rs)
            if j > mr:
                mr, who = j, name
        if mr > 0.08:
            err.append("SIMILAR: Jaccard shingle 5-kata terhadap TOR asli %.3f (> 0,08). Tulis ulang dengan kalimat, urutan, dan frasa yang jauh berbeda; hindari kalimat baku yang lazim." % mr)
        mv = 0.0
        with self.lock:
            others = [(d, s) for d, (f, s) in self.v9.items() if f != row["family"]]
        for d, s in others:
            j = jaccard(sh, s)
            if j > mv:
                mv = j
        if mv > 0.15:
            err.append("SIMILAR: terlalu mirip dengan TOR v9 lain (%.3f > 0,15). Tulis ulang dengan isi, frasa, dan struktur kalimat berbeda." % mv)
        t = ro_title(doc)
        if t:
            with self.lock:
                other = self.titles.get(norm_title(t))
            if other and other != row["document_id"]:
                err.append("Judul RO \"%s\" sudah dipakai dokumen lain. Buat judul RO yang berbeda." % t[:80])
        return err, mr, mv, sh

    def accept(self, doc, row, sh, mr, mv):
        with self.lock:
            t = ro_title(doc)
            if t:
                nt = norm_title(t)
                if nt in self.titles and self.titles[nt] != row["document_id"]:
                    return False
                self.titles[nt] = row["document_id"]
            self.v9[row["document_id"]] = (row["family"], sh)
            self.max_real = max(self.max_real, mr)
            self.max_v9 = max(self.max_v9, mv)
        return True


# --------------------------------------------------------------------------------------
# API
# --------------------------------------------------------------------------------------
class CallFailed(Exception):
    pass


_lock_calls = threading.Lock()
_lock_fail = threading.Lock()
STATE = {"consec_fail": 0, "stop": False, "n429": 0, "ncalls": 0, "quota": False}


def log_call(rec):
    with _lock_calls:
        with open(CALLS, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def http_call(model, messages, max_tokens, temperature, timeout=900):
    import teacher  # key hanya lewat teacher.KEY; tidak dicetak
    body = json.dumps({"model": model, "messages": messages, "temperature": temperature,
                       "max_tokens": max_tokens, "stream": False}).encode()
    req = urllib.request.Request(teacher.URL, body, {"Content-Type": "application/json",
                                                     "Authorization": "Bearer " + teacher.KEY})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def call_model(doc_id, attempt, messages, max_tokens=16000, temperature=0.9, sleeper=time.sleep):
    """Panggil model dengan retry 429/503. Return (content, finish_reason, usage, model)."""
    plan = [(MODEL_MAIN, 6), (MODEL_FALLBACK, 3)]
    last = None
    for model, tries in plan:
        for t in range(tries):
            if STATE["stop"]:
                raise CallFailed("stop")
            t0 = time.time()
            status, tok, code = "ok", None, 200
            try:
                data = http_call(model, messages, max_tokens, temperature)
                ch = data["choices"][0]
                content = ch["message"].get("content") or ""
                usage = data.get("usage", {})
                tok = usage.get("completion_tokens")
                log_call({"document_id": doc_id, "model": model, "attempt": attempt, "try": t,
                          "seconds": round(time.time() - t0, 1), "completion_tokens": tok,
                          "reasoning_tokens": (usage.get("completion_tokens_details") or {}).get("reasoning_tokens"),
                          "finish": ch.get("finish_reason"), "status": "ok"})
                with _lock_fail:
                    STATE["consec_fail"] = 0
                    STATE["ncalls"] += 1
                return content, ch.get("finish_reason"), usage, model
            except urllib.error.HTTPError as e:
                code = e.code
                status = "http_%d" % code
                last = status
                if code == 429:
                    with _lock_fail:
                        STATE["n429"] += 1
            except Exception as e:  # timeout, URLError, JSON
                status = "err_" + type(e).__name__
                last = status
            log_call({"document_id": doc_id, "model": model, "attempt": attempt, "try": t,
                      "seconds": round(time.time() - t0, 1), "completion_tokens": tok, "status": status})
            if code in (429, 503, 502, 500) or status.startswith("err_"):
                sleeper(random.uniform(20, 60) if code in (429, 503) else random.uniform(10, 25))
                continue
            raise CallFailed(status)
    raise CallFailed(last or "unknown")


def parse_json(content):
    s = content.strip()
    s = re.sub(r"^```(?:json)?\s*", "", s)
    s = re.sub(r"\s*```$", "", s)
    i, j = s.find("{"), s.rfind("}")
    if i < 0 or j < 0:
        raise ValueError("tidak ada objek JSON")
    return json.loads(s[i:j + 1])


def normalize_doc(doc, row):
    doc["document_id"] = row["document_id"]
    doc["base_doc_id"] = row["family"]
    doc["source_doc_id"] = None
    doc["path"] = row["document_id"] + ".pdf"
    doc["scenario"] = "v9"
    doc["synthetic"] = True
    for s in doc.get("sections", []):
        if isinstance(s, dict):
            if isinstance(s.get("halaman"), int):
                s["halaman"] = [s["halaman"]]
            if isinstance(s.get("jenis"), str):
                s["jenis"] = [s["jenis"]]
    return doc


def generate_one(row, acuan, sim, max_corr=3, caller=call_model):
    rng = random.Random(hash(row["document_id"]) & 0xffffffff)
    user = build_user_prompt(row, acuan.build(row, rng))
    messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]
    last_err, similar_only = [], False
    best_sim = (0.0, 0.0)
    for attempt in range(1 + max_corr):
        try:
            content, finish, usage, model = caller(row["document_id"], attempt, messages)
        except CallFailed as e:
            return {"status": "call_failed", "reason": str(e), "errors": last_err}
        errs = []
        doc = None
        if finish == "length":
            errs.append("Keluaran terpotong (melebihi batas panjang). Tulis lebih ringkas dan pastikan JSON lengkap serta valid.")
        try:
            doc = parse_json(content)
        except Exception as e:
            errs.append("JSON tidak valid (%s). Jawab hanya satu objek JSON utuh." % str(e)[:80])
        if doc is not None:
            doc = normalize_doc(doc, row)
            errs += check_format(doc, row)
            if not any("Terpotong" in e for e in errs):
                errs += check_case(doc, row) if not errs or all(("pendek" in e or "panjang" in e) for e in errs) else []
        similar_only = False
        if not errs and doc is not None:
            serr, mr, mv, sh = sim.check(doc, row)
            best_sim = (mr, mv)
            if serr:
                errs += serr
                similar_only = all(e.startswith("SIMILAR") or e.startswith("Judul RO") for e in serr)
            elif sim.accept(doc, row, sh, mr, mv):
                return {"status": "ok", "doc": doc, "attempts": attempt + 1, "sim_real": mr, "sim_v9": mv,
                        "model": model, "words": word_count(doc)}
            else:
                errs.append("Judul RO sudah dipakai dokumen lain. Buat judul RO yang berbeda.")
        last_err = errs
        append_jsonl(os.path.join(LOGS, "attempts.jsonl"), {"document_id": row["document_id"], "attempt": attempt, "errors": errs})
        messages.append({"role": "assistant", "content": content})
        messages.append({"role": "user", "content":
                         "Perbaiki dokumen. Daftar kesalahan:\n- " + "\n- ".join(errs) +
                         "\nJawab ulang dengan satu objek JSON valid yang utuh (seluruh dokumen), tanpa teks lain."})
    return {"status": "rejected_similar" if similar_only else "failed", "errors": last_err,
            "sim_real": best_sim[0], "sim_v9": best_sim[1]}


# --------------------------------------------------------------------------------------
# Runner
# --------------------------------------------------------------------------------------
def read_manifest():
    if not os.path.exists(MANIFEST):
        return []
    return [json.loads(l) for l in open(MANIFEST, encoding="utf-8") if l.strip()]


def existing_docs():
    return {os.path.basename(p)[:-5] for p in glob.glob(os.path.join(DOCS, "*.json"))}


def append_jsonl(path, rec, lock=threading.Lock()):
    with lock:
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def cmd_manifest(a):
    os.makedirs(V9, exist_ok=True)
    existing = read_manifest()
    if any(r["family"].startswith(a.family) for r in existing):
        print("keluarga %s sudah ada di manifest; lewati" % a.family)
        return
    rows = build_manifest_rows(a.family, a.n, a.profile, a.seed, existing)
    with open(MANIFEST, "a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("manifest +%d baris (%s), total %d" % (len(rows), a.family, len(existing) + len(rows)))


def cmd_run(a):
    for d in (DOCS, LOGS, BATCHES):
        os.makedirs(d, exist_ok=True)
    rows = [r for r in read_manifest() if r["family"].startswith(a.family)]
    done = existing_docs()
    todo = [r for r in rows if r["document_id"] not in done]
    if a.limit:
        todo = todo[:a.limit]
    print("todo %d dari %d (family %s)" % (len(todo), len(rows), a.family), flush=True)
    acuan = Acuan()
    sim = Similarity()
    for p in sorted(glob.glob(os.path.join(DOCS, "*.json"))):
        d = json.load(open(p, encoding="utf-8"))
        sim.add_existing(d["document_id"], d.get("base_doc_id", ""), d)
    print("similarity: %d TOR asli, %d v9" % (len(sim.real), len(sim.v9)), flush=True)
    cnt = collections.Counter()
    t0 = time.time()

    def work(row):
        if STATE["stop"]:
            return row, {"status": "skipped"}
        return row, generate_one(row, acuan, sim)
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        futs = [ex.submit(work, r) for r in todo]
        for fu in as_completed(futs):
            row, res = fu.result()
            st = res["status"]
            cnt[st] += 1
            if st == "ok":
                with open(os.path.join(DOCS, row["document_id"] + ".json"), "w", encoding="utf-8") as f:
                    json.dump(res["doc"], f, ensure_ascii=False, indent=1)
                with _lock_fail:
                    STATE["consec_fail"] = 0
            elif st in ("failed", "rejected_similar"):
                append_jsonl(FAILED, {"document_id": row["document_id"], "status": st, "errors": res.get("errors"),
                                      "sim_real": res.get("sim_real"), "sim_v9": res.get("sim_v9"),
                                      "time": datetime.now().isoformat(timespec="seconds")})
            elif st == "call_failed":
                with _lock_fail:
                    STATE["consec_fail"] += 1
                    if STATE["consec_fail"] >= 3:
                        STATE["stop"] = True
                        STATE["quota"] = True
                append_jsonl(FAILED, {"document_id": row["document_id"], "status": "call_failed",
                                      "reason": res.get("reason"),
                                      "time": datetime.now().isoformat(timespec="seconds")})
            print("[%4ds] %s %s %s" % (time.time() - t0, row["document_id"], st,
                                      "" if st != "ok" else "w=%d try=%d sr=%.3f sv=%.3f" % (
                                          res["words"], res["attempts"], res["sim_real"], res["sim_v9"])), flush=True)
    print("selesai:", dict(cnt), "quota_habis=%s n429=%d" % (STATE["quota"], STATE["n429"]), flush=True)
    if STATE["quota"]:
        open(os.path.join(V9, "QUOTA_EXHAUSTED"), "w").write(datetime.now().isoformat())
    cmd_stats(a)


def pct(xs, p):
    if not xs:
        return 0
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(math.ceil(p * len(xs))) - 1)]


def collect_stats():
    man = {r["document_id"]: r for r in read_manifest()}
    docs = existing_docs()
    ok_rows = [man[d] for d in sorted(docs) if d in man]
    words = []
    for d in docs:
        try:
            words.append(word_count(json.load(open(os.path.join(DOCS, d + ".json"), encoding="utf-8"))))
        except Exception:
            pass
    failed = [json.loads(l) for l in open(FAILED, encoding="utf-8")] if os.path.exists(FAILED) else []
    fl = {}
    for f in failed:
        fl[f["document_id"]] = f["status"]
    for d in docs:
        fl.pop(d, None)
    fc = collections.Counter(fl.values())
    st = {"manifest_total": len(man), "lolos": len(docs), "gagal": fc.get("failed", 0),
          "ditolak_mirip": fc.get("rejected_similar", 0), "call_failed": fc.get("call_failed", 0),
          "model": MODEL_MAIN, "words_median": int(statistics.median(words)) if words else 0,
          "words_p90": pct(words, 0.9), "words_total": sum(words),
          "per_kolom": {}, "label": {}}
    for col in ("jenis_ro", "unit", "struktur", "panjang", "skala", "tahun", "jadwal", "format_risiko", "what", "why",
                "who", "when", "where", "how", "risk", "a1", "kategori", "pii_palsu"):
        st["per_kolom"][col] = dict(collections.Counter(str(r[col]) for r in ok_rows))
    st["per_kolom"]["artefak"] = dict(collections.Counter(a for r in ok_rows for a in r["artefak"]))
    lab = collections.defaultdict(collections.Counter)
    for r in ok_rows:
        for k, v in r["label"].items():
            lab[k][v] += 1
    st["label"] = {k: dict(v) for k, v in lab.items()}
    st["jumlah_keluarga"] = len({r["family"] for r in ok_rows})
    calls = [json.loads(l) for l in open(CALLS, encoding="utf-8")] if os.path.exists(CALLS) else []
    st["calls"] = {"total": len(calls), "ok": sum(1 for c in calls if c["status"] == "ok"),
                   "429": sum(1 for c in calls if c["status"] == "http_429"),
                   "503": sum(1 for c in calls if c["status"] == "http_503"),
                   "lain": sum(1 for c in calls if c["status"] not in ("ok", "http_429", "http_503"))}
    # similarity maksimum dari docs yang ada
    sim = Similarity()
    shs = {}
    for d in sorted(docs):
        try:
            dd = json.load(open(os.path.join(DOCS, d + ".json"), encoding="utf-8"))
        except Exception:
            continue
        shs[d] = (dd.get("base_doc_id"), shingles(doc_text(dd)))
    mr = mv = 0.0
    for d, (f, s) in shs.items():
        for rs in sim.real.values():
            mr = max(mr, jaccard(s, rs))
    ids = list(shs)
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            if shs[ids[i]][0] != shs[ids[j]][0]:
                mv = max(mv, jaccard(shs[ids[i]][1], shs[ids[j]][1]))
    st["similarity_max_real"] = round(mr, 4)
    st["similarity_max_v9_antar_keluarga"] = round(mv, 4)
    return st


def cmd_stats(a=None):
    st = collect_stats()
    json.dump(st, open(STATS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("stats: lolos=%d gagal=%d mirip=%d simreal=%.3f simv9=%.3f" % (
        st["lolos"], st["gagal"], st["ditolak_mirip"], st["similarity_max_real"], st["similarity_max_v9_antar_keluarga"]))


def rclone(*args):
    return subprocess.run(["rclone"] + list(args) + ["--drive-root-folder-id", DRIVE_ID],
                          capture_output=True, text=True)


def drive_log(title, bullets):
    r = rclone("cat", "gdrive:LOG.md")
    cur = r.stdout if r.returncode == 0 else ""
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    new = cur.rstrip("\n") + "\n\n## %s — %s\n" % (now, title) + "\n".join("- " + b for b in bullets) + "\n"
    tmp = os.path.join(V9, "logs", "LOG.md.tmp")
    open(tmp, "w", encoding="utf-8").write(new)
    r = rclone("copyto", tmp, "gdrive:LOG.md")
    return r.returncode == 0


def local_log(title, bullets):
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    with open(CHANGE_LOG, "a", encoding="utf-8") as f:
        f.write("\n## %s — %s\n" % (now, title) + "\n".join("- " + b for b in bullets) + "\n")


def cmd_batch(a):
    os.makedirs(BATCHES, exist_ok=True)
    st = collect_stats()
    json.dump(st, open(STATS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    man = {r["document_id"]: r for r in read_manifest()}
    state_p = os.path.join(BATCHES, "state.json")
    state = json.load(open(state_p)) if os.path.exists(state_p) else {"batched": []}
    pending = [d for d in sorted(existing_docs()) if d not in set(state["batched"])]
    made = []
    while len(pending) >= 50 or (a.final and pending):
        chunk, pending = pending[:50], pending[50:]
        n = len(state.get("batches", [])) + 1
        state.setdefault("batches", [])
        name = "batch_%02d.zip" % n
        zp = os.path.join(BATCHES, name)
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
            for d in chunk:
                z.write(os.path.join(DOCS, d + ".json"), "docs/%s.json" % d)
            z.writestr("manifest_slice.jsonl", "\n".join(json.dumps(man[d], ensure_ascii=False) for d in chunk if d in man) + "\n")
        for f in (zp, MANIFEST, STATS):
            r = rclone("copy", f, DRIVE_DIR)
            if r.returncode != 0:
                print("upload gagal:", f, r.stderr[-200:])
                sys.exit(1)
        state["batched"] += chunk
        state["batches"].append({"name": name, "n": len(chunk)})
        json.dump(state, open(state_p, "w"))
        made.append(name)
        ok = drive_log("Batch %s dataset TOR sintetis v9 (D1)" % name.replace(".zip", ""), [
            "%s: %d dokumen lolos (%s sampai %s). Total lolos %d, gagal %d, ditolak mirip %d." % (
                name, len(chunk), chunk[0], chunk[-1], st["lolos"], st["gagal"], st["ditolak_mirip"]),
            "Model %s lewat 9Router. Similarity maks terhadap TOR asli %.3f, antar keluarga v9 %.3f." % (
                MODEL_MAIN, st["similarity_max_real"], st["similarity_max_v9_antar_keluarga"]),
            "Terunggah ke Drive 01-data/synthetic_v9: %s, manifest.jsonl, stats.json." % name])
        print("batch", name, "terunggah; LOG ok=%s" % ok)
    if not made:
        print("belum ada 50 dokumen baru (pending %d)" % len(pending))


def cmd_report(a):
    st = collect_stats()
    json.dump(st, open(STATS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    man = {r["document_id"]: r for r in read_manifest()}
    ok = [man[d] for d in sorted(existing_docs()) if d in man]
    ex_clean = next((r["document_id"] for r in ok if r["label"].get("kategori_akhir") != "REVIEW" and
                     all(v in ("PASS",) for k, v in r["label"].items() if k.startswith("GEN"))), "-")
    ex_many = max(ok, key=lambda r: sum(1 for k, v in r["label"].items() if k.startswith("GEN") and v == "NOT_PASS"))["document_id"] if ok else "-"
    ex_keliru = next((r["document_id"] for r in ok if r["a1"] == "acuan_keliru"), "-")
    L = []
    L.append("# Laporan akhir D1: dataset TOR sintetis v9\n")
    L.append("Dibuat %s oleh worker Hermes. Model %s lewat 9Router.\n" % (datetime.now().strftime("%Y-%m-%d %H:%M"), MODEL_MAIN))
    L.append("## Jumlah\n")
    L.append("- Lolos: %d dokumen dari %d keluarga (manifest total %d baris)." % (st["lolos"], st["jumlah_keluarga"], st["manifest_total"]))
    L.append("- Gagal cek format/kasus setelah 3 perbaikan: %d." % st["gagal"])
    L.append("- Ditolak karena mirip: %d." % st["ditolak_mirip"])
    L.append("- Gagal panggilan (kuota/429/timeout): %d." % st["call_failed"])
    L.append("- Kata per dokumen: median %d, p90 %d, total %d." % (st["words_median"], st["words_p90"], st["words_total"]))
    L.append("- Similarity maksimum: terhadap 171 TOR asli %.3f (batas 0,08); antar keluarga v9 %.3f (batas 0,15).\n" % (
        st["similarity_max_real"], st["similarity_max_v9_antar_keluarga"]))
    L.append("## Sebaran label\n")
    L.append("| Label | Sebaran |\n|---|---|")
    for k, v in sorted(st["label"].items()):
        L.append("| %s | %s |" % (k, ", ".join("%s %d" % (a, b) for a, b in sorted(v.items()))))
    for col, title in (("jenis_ro", "Jenis RO"), ("struktur", "Struktur"), ("panjang", "Panjang"), ("kategori", "Kategori (manifest)"),
                       ("a1", "II.A.1 (manifest)"), ("skala", "Skala"), ("tahun", "Tahun")):
        L.append("\n## Sebaran %s\n" % title)
        L.append(", ".join("%s %d" % (k, v) for k, v in sorted(st["per_kolom"][col].items(), key=lambda x: -x[1])))
    L.append("\n## Sebaran unit (%d unit)\n" % len(st["per_kolom"]["unit"]))
    L.append("\n".join("- %s: %d" % (k, v) for k, v in sorted(st["per_kolom"]["unit"].items(), key=lambda x: (-x[1], x[0]))))
    L.append("\n## Contoh untuk diperiksa manual\n")
    L.append("- Bersih (semua PASS): `%s`" % ex_clean)
    L.append("- Banyak NOT_PASS: `%s`" % ex_many)
    L.append("- acuan_keliru: `%s`" % ex_keliru)
    L.append("\n## Kendala\n")
    c = st["calls"]
    L.append("- Panggilan: %d total, %d ok, %d kena 429, %d kena 503, %d error lain." % (c["total"], c["ok"], c["429"], c["503"], c["lain"]))
    L.append("- Kuota habis: %s." % ("ya (lihat v9/QUOTA_EXHAUSTED)" if os.path.exists(os.path.join(V9, "QUOTA_EXHAUSTED")) else "belum terdeteksi"))
    notes = os.path.join(V9, "NOTES.md")
    if os.path.exists(notes):
        L.append(open(notes, encoding="utf-8").read())
    open(os.path.join(V9, "REPORT.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    print("REPORT.md ditulis")
    print("contoh:", ex_clean, ex_many, ex_keliru)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    m = sub.add_parser("manifest")
    m.add_argument("--family", required=True)
    m.add_argument("--n", type=int, required=True)
    m.add_argument("--profile", default="default")
    m.add_argument("--seed", type=int, default=1)
    r = sub.add_parser("run")
    r.add_argument("--family", required=True)
    r.add_argument("--workers", type=int, default=8)
    r.add_argument("--limit", type=int, default=0)
    sub.add_parser("stats")
    b = sub.add_parser("batch")
    b.add_argument("--final", action="store_true")
    sub.add_parser("report")
    a = ap.parse_args()
    sys.path.insert(0, HERE)
    {"manifest": cmd_manifest, "run": cmd_run, "stats": cmd_stats, "batch": cmd_batch, "report": cmd_report}[a.cmd](a)


if __name__ == "__main__":
    main()
