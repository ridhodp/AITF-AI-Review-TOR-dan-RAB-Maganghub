#!/usr/bin/env python3
"""
generate_demo.py — DEMO pipeline sintesa dataset TOR berlabel (LOLOS | REVISI).

Membuat 16 TOR basis sintetis (fiktif) + 1 varian defect per basis, sehingga
rasio LOLOS:REVISI tepat 1:1, lalu menulis train/dev/test.jsonl.

Dipakai untuk MEMBUKTIKAN pipeline (skema + manifest defect + validator) jalan
sebelum data asli diproses. Struktur record, manifest defect, dan alur
pelabelan identik dengan produksi; hanya isi dokumen yang disintetiskan.

Pakai:
    .venv/bin/python generate_demo.py
    .venv/bin/python validate.py --dir . --sample-n 40 --report qa-report.md
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
from datetime import date
from pathlib import Path

DIR = Path(__file__).parent
SEED = 42
rng = random.Random(SEED)   # di-reset di awal bangun() agar tiap pemanggilan deterministik

# Plafon harga satuan dibaca dari injeksi.yaml (satu sumber kebenaran dengan
# validate.py/verify_fixtures.py). Fallback ke nilai yang sama bila file absen.
try:
    import yaml as _yaml
    _inj = _yaml.safe_load((DIR / "injeksi.yaml").read_text(encoding="utf-8"))
    _bhs = _inj["rab"]["batas_harga_satuan"]
    PLAFON = {s["satuan"]: s["plafon"] for s in _bhs.get("satuan_khusus", [])}
    DEFAULT_PLAFON = _bhs.get("satuan_default", 250_000_000)
except Exception:
    PLAFON = {"bulan": 100_000_000, "kali": 25_000_000, "orang": 10_000_000, "paket": 500_000_000}
    DEFAULT_PLAFON = 1_500_000_000
KODE_AKUN_VALID = ["521211", "522131", "522151", "532111"]


# ---------------------------------------------------------------------------
# 1. TOR basis sintetis (semua nama/instansi/angka FIKTIF)
# ---------------------------------------------------------------------------
def susun_rab(total: int, bulan: int, tahun: int) -> list[dict]:
    """RAB yang konsisten: sum(jumlah) == total, tiap baris <= plafon satuannya."""
    baris = []
    for idx in range(bulan):
        harga = 2_000_000 + 250_000 * idx
        baris.append({"kode_akun": "522131", "uraian": f"Jasa konsultansi bulan ke-{idx + 1}",
                      "volume": 1, "satuan": "bulan", "harga_satuan": harga, "jumlah": harga})
    for uraian, kode, vol, satuan, harga in [
        ("Rapat koordinasi persiapan", "521211", 2, "kali", 4_500_000),
        ("Rapat koordinasi evaluasi", "521211", 2, "kali", 4_500_000),
        ("Perjalanan dinas pelaksana", "522151", 4, "orang", 3_500_000),
        ("Penggandaan dan peliputan", "521211", 1, "paket", 5_000_000),
    ]:
        baris.append({"kode_akun": kode, "uraian": uraian, "volume": vol, "satuan": satuan,
                      "harga_satuan": harga, "jumlah": vol * harga})

    # sisa anggaran diserap ke baris konsultansi (merata, tetap <= plafon satuan)
    sisa = total - sum(b["jumlah"] for b in baris)
    if sisa < 0:
        raise ValueError(f"RAB melebihi total: kelebihan {-sisa}")
    if sisa:
        kons = [b for b in baris if b["kode_akun"] == "522131"]
        per, rem = divmod(sisa, len(kons))
        for i, b in enumerate(kons):
            b["harga_satuan"] += per + (rem if i == len(kons) - 1 else 0)
            b["jumlah"] = b["harga_satuan"]

    assert sum(b["jumlah"] for b in baris) == total, "RAB tidak balance"
    for b in baris:
        assert b["harga_satuan"] <= PLAFON[b["satuan"]], f"harga {b['uraian']} di atas plafon"
    return baris


def basis(nomor: int, tahun: int, instansi: str, tema: str, total: int, bulan: int) -> dict:
    rab = susun_rab(total, bulan, tahun)
    teks = (
        f"TERMS OF REFERENCE\n"
        f"Pelaksanaan {tema} Tahun {tahun}\n\n"
        f"1. Dasar Hukum: Surat Keputusan Kepala [INSTANSI] Nomor 800/{tahun} tentang "
        f"Pedoman Pelaksanaan Kegiatan.\n"
        f"2. Latar Belakang: [INSTANSI] memerlukan dukungan pelaksanaan {tema} sesuai "
        f"prioritas kerja tahun {tahun}.\n"
        f"3. Maksud dan Tujuan: terlaksananya {tema} secara tepat waktu, tepat mutu, "
        f"dan tepat biaya.\n"
        f"4. Kurun Waktu: kegiatan dilaksanakan selama {bulan} bulan terhitung sejak "
        f"kontrak ditandatangani.\n"
        f"5. Sistem Pengadaan: pelaksanaan kegiatan melalui penyedia jasa dengan "
        f"pemilihan sesuai ketentuan yang berlaku.\n"
        f"6. Sumber Dana: APBN tahun {tahun}.\n"
        f"7. Anggaran: total kegiatan adalah Rp{total:,} (sesuai rincian pada RAB "
        f"terlampir).\n"
        f"8. Output: laporan pelaksanaan dan produk akhir {tema} yang diserahkan kepada "
        f"[INSTANSI].\n"
    ).replace(",", ".")
    return {"id_basis": f"tor-{tahun}-{nomor:03d}", "instansi": instansi, "tahun": tahun,
            "total": total, "bulan": bulan, "teks": teks, "rab": rab}


BASES = [
    basis(17, 2024, "DINAS_XXX_PROV_A", "pengembangan sistem informasi daerah", 243_000_000, 6),
    basis(42, 2025, "UPTD_YYY_KOTA_B", "revitalisasi layanan publik terpadu", 168_000_000, 4),
    basis(63, 2026, "BALAI_ZZZ_PROV_C", "peningkatan kapasitas aparatur daerah", 312_000_000, 8),
]


def unsur_slots(b: dict) -> dict:
    teks = b["teks"]
    return {k: dict(v) for k, v in {
        "01": {"kode": "01", "judul": "Dasar Hukum", "status": "TERISI",
               "isi": teks.split("1. Dasar Hukum: ")[1].split("\n")[0]},
        "02": {"kode": "02", "judul": "Latar Belakang", "status": "TERISI",
               "isi": teks.split("2. Latar Belakang: ")[1].split("\n")[0]},
        "03": {"kode": "03", "judul": "Maksud dan Tujuan", "status": "TERISI",
               "isi": teks.split("3. Maksud dan Tujuan: ")[1].split("\n")[0]},
        "04": {"kode": "04", "judul": "Kurun Waktu", "status": "TERISI",
               "isi": teks.split("4. Kurun Waktu: ")[1].split("\n")[0]},
        "05": {"kode": "05", "judul": "Sistem Pengadaan", "status": "TERISI",
               "isi": teks.split("5. Sistem Pengadaan: ")[1].split("\n")[0]},
        "06": {"kode": "06", "judul": "Sumber Dana", "status": "TERISI",
               "isi": teks.split("6. Sumber Dana: ")[1].split("\n")[0]},
        "07": {"kode": "07", "judul": "Anggaran", "status": "TERISI",
               "isi": teks.split("7. Anggaran: ")[1].split("\n")[0]},
        "08": {"kode": "08", "judul": "Output", "status": "TERISI",
               "isi": teks.split("8. Output: ")[1].split("\n")[0]},
    }.items()}


for _b in BASES:
    _b["unsur"] = unsur_slots(_b)   # rakit() membaca slot dari basis (imutabel per varian)



PLACEHOLDERS = ["TIDAK_LENGKAP", "-", "belum diisi", "TBD", "N/A"]

JUDUL_SLOT = {
    "01": "Dasar Hukum", "02": "Latar Belakang", "03": "Maksud dan Tujuan",
    "04": "Kurun Waktu", "05": "Sistem Pengadaan", "06": "Sumber Dana",
    "07": "Anggaran", "08": "Output",
}

MODE = {
    "HAPUS_UNSUR": "missing", "HAPUS_DASAR_HUKUM": "missing", "HAPUS_KURUN_WAKTU": "missing",
    "ISI_PLACEHOLDER": "placeholder", "URUTAN_UNSUR_TERTUKAR": "wrong-form",
    "MATA_ANGGARAN_HILANG": "truncated", "RAB_TOTAL_BEDA_NARASI": "mismatch",
    "RAB_TIDAK_TERJUMLAH": "mismatch", "HARGA_SATUAN_MELEBIHI_PLAFON": "out-of-range",
    "KODE_AKUN_TIDAK_VALID": "fabricated", "GANTI_SATUAN": "mismatch",
    "INKONSISTENSI_VOLUME": "mismatch", "CACAT_TIPIS_DIGIT": "mismatch",
    "INKONSISTENSI_KURUN_WAKTU": "mismatch",
}


def d(kode, lokasi, asli=None, baru=None, ket=None, uraian_baris=None):
    return {"kode": kode, "mode": MODE[kode], "lokasi": lokasi,
            "nilai_asli": asli, "nilai_baru": baru, "keterangan": ket,
            "uraian_baris": uraian_baris}


# ---------------------------------------------------------------------------
# 2. Operator defect — satu operator = satu tipe defect
# ---------------------------------------------------------------------------
def op_hapus_unsur(b, unsur, rab):
    slot = rng.choice(["05", "06", "08"])
    isi = unsur.pop(slot)["isi"]
    return d("HAPUS_UNSUR", f"unsur.{slot}", asli=isi, ket="slot dihapus utuh dari dokumen")


def op_hapus_dasar_hukum(b, unsur, rab):
    isi = unsur["01"]["isi"]
    unsur["01"]["isi"] = ""
    unsur["01"]["status"] = "KOSONG"
    return d("HAPUS_DASAR_HUKUM", "unsur.01", asli=isi, ket="sub-bagian dasar hukum dikosongkan")


def op_hapus_kurun_waktu(b, unsur, rab):
    isi = unsur.pop("04")["isi"]
    return d("HAPUS_KURUN_WAKTU", "unsur.04", asli=isi, ket="sub-bagian kurun waktu dihapus")


def op_isi_placeholder(b, unsur, rab):
    slot = rng.choice(["02", "05", "08"])
    ph = rng.choice(PLACEHOLDERS)
    isi = unsur[slot]["isi"]
    unsur[slot]["isi"] = ph
    unsur[slot]["status"] = "PLACEHOLDER"
    return d("ISI_PLACEHOLDER", f"unsur.{slot}", asli=isi, baru=ph,
             ket=f"isi diganti placeholder '{ph}'")


def op_urutan_tertukar(b, unsur, rab):
    a, c = "02", "03"
    unsur[a]["judul"], unsur[c]["judul"] = unsur[c]["judul"], unsur[a]["judul"]
    unsur[a]["isi"], unsur[c]["isi"] = unsur[c]["isi"], unsur[a]["isi"]
    return d("URUTAN_UNSUR_TERTUKAR", "unsur", asli=f"posisi {a}: Maksud dan Tujuan",
             baru=f"posisi {a}: {unsur[a]['judul']}", ket="isi unsur 02 dan 03 tertukar posisinya")


def op_mata_anggaran_hilang(b, unsur, rab):
    idx = rng.randrange(1, len(rab["mata_anggaran"]))
    hilang = rab["mata_anggaran"].pop(idx)
    return d("MATA_ANGGARAN_HILANG", f"rab.mata_anggaran[{idx}]",
             asli=f"{hilang['uraian']} Rp{hilang['jumlah']:,}".replace(",", "."),
             uraian_baris=hilang["uraian"],
             ket="baris dihapus, total pada narasi tidak diubah")


def op_rab_total_beda_narasi(b, unsur, rab):
    pct = rng.choice([5, 10, 15, 20])
    delta = rab["total"] * pct // 100
    asli = unsur["07"]["isi"]
    unsur["07"]["isi"] = asli.replace(f"Rp{rab['total']:,}".replace(",", "."),
                                      f"Rp{rab['total'] + delta:,}".replace(",", "."))
    return d("RAB_TOTAL_BEDA_NARASI", "unsur.07", asli=asli, baru=unsur["07"]["isi"],
             ket=f"total narasi digeser +{pct}% dari rab.total {rab['total']:,}".replace(",", "."))


def op_rab_tidak_terjumlah(b, unsur, rab):
    idx = rng.randrange(len(rab["mata_anggaran"]))
    item = rab["mata_anggaran"][idx]
    asli = item["jumlah"]
    item["jumlah"] += rng.choice([1_000_000, 2_500_000, 5_000_000])
    return d("RAB_TIDAK_TERJUMLAH", f"rab.mata_anggaran[{idx}].jumlah", asli=asli,
             baru=item["jumlah"], uraian_baris=item["uraian"],
             ket="sum baris tidak lagi sama dengan rab.total")


def op_harga_melebihi_plafon(b, unsur, rab):
    idx = rng.randrange(len(rab["mata_anggaran"]))
    item = rab["mata_anggaran"][idx]
    asli = item["harga_satuan"]
    plafon = PLAFON.get(item["satuan"], DEFAULT_PLAFON)   # satuan tak dikenal -> plafon default
    item["harga_satuan"] = int(plafon * rng.choice([1.5, 2, 3]))
    item["jumlah"] = item["volume"] * item["harga_satuan"]
    # total ikut menyesuaikan supaya cacat ini TUNGGAL (tidak memutus penjumlahan)
    rab["total"] = sum(x["jumlah"] for x in rab["mata_anggaran"])
    return d("HARGA_SATUAN_MELEBIHI_PLAFON", f"rab.mata_anggaran[{idx}].harga_satuan",
             asli=asli, baru=item["harga_satuan"], uraian_baris=item["uraian"],
             ket=f"harga satuan di atas plafon kewajaran satuan '{item['satuan']}'")


def op_kode_akun(b, unsur, rab):
    idx = rng.randrange(len(rab["mata_anggaran"]))
    item = rab["mata_anggaran"][idx]
    asli = item["kode_akun"]
    item["kode_akun"] = rng.choice(["999999", "777777"])
    return d("KODE_AKUN_TIDAK_VALID", f"rab.mata_anggaran[{idx}].kode_akun", asli=asli,
             baru=item["kode_akun"], uraian_baris=item["uraian"],
             ket="kode tidak ada di register BAS")


def op_ganti_satuan(b, unsur, rab):
    idx = rng.randrange(len(rab["mata_anggaran"]))
    item = rab["mata_anggaran"][idx]
    asli = item["satuan"]
    harga = item["harga_satuan"]
    # Pilih HANYA satuan yang plafonnya >= harga baris: ganti satuan harus
    # menghasilkan SATU pelanggaran (label satuan salah), bukan dua (plus
    # harga melebihi plafon satuan baru) — kalau tidak, atribusi cacat
    # tunggal rusak dan validator melaporkan pelanggaran tanpa manifest.
    kandidat = [s for s in ("bulan", "tahun", "kali", "orang", "paket", "hari", "unit")
                if s != asli and PLAFON.get(s, DEFAULT_PLAFON) >= harga]
    if not kandidat:
        return None
    item["satuan"] = rng.choice(kandidat)
    return d("GANTI_SATUAN", f"rab.mata_anggaran[{idx}].satuan", asli=asli,
             baru=item["satuan"], uraian_baris=item["uraian"],
             ket="satuan diganti tanpa menyesuaikan volume/harga")


def op_volume(b, unsur, rab):
    idx = rng.randrange(len(rab["mata_anggaran"]))
    item = rab["mata_anggaran"][idx]
    delta = rng.choice([1, 2, 5])
    asli = unsur["07"]["isi"]
    unsur["07"]["isi"] = asli + (f" Volume pelaksanaan {item['volume'] + delta} "
                                 f"{item['satuan']} sebagaimana kebutuhan.")
    return d("INKONSISTENSI_VOLUME", f"unsur.07 vs rab.mata_anggaran[{idx}].volume",
             asli=item["volume"], baru=item["volume"] + delta, uraian_baris=item["uraian"],
             ket="volume pada narasi unsur beda dengan volume di RAB")


def op_cacat_tipis(b, unsur, rab):
    asli = rab["total"]
    baru = asli + rng.choice([100, 200, 300, 1_000])
    rab["total"] = baru
    return d("CACAT_TIPIS_DIGIT", "rab.total", asli=asli, baru=baru,
             ket="satu digit digeser; selisih terhadap penjumlahan baris sangat kecil")


def op_kurun_waktu_inkonsisten(b, unsur, rab):
    asli = unsur["04"]["isi"]
    m = re.search(r"selama (\d+) bulan", asli)
    if not m:
        return None
    k = int(m.group(1))
    v = k * 2 if k < 12 else k // 2          # selalu beda dari nilai asli
    unsur["04"]["isi"] = asli.replace(f"selama {k} bulan", f"selama {v} bulan")
    return d("INKONSISTENSI_KURUN_WAKTU", "unsur.04", asli=asli, baru=unsur["04"]["isi"],
             ket=f"kurun waktu {k} bulan diubah {v} bulan, berbenturan dengan RAB/unsur lain")


# ---------------------------------------------------------------------------
# 3. Perakit varian
# ---------------------------------------------------------------------------
def catatan_revisi(defects: list[dict]) -> str:
    bagian = []
    for de in defects:
        kode, ket = de["kode"], de.get("keterangan") or ""
        a, b_ = de.get("nilai_asli"), de.get("nilai_baru")
        fmt = lambda x: f"Rp{x:,}".replace(",", ".") if isinstance(x, int) else str(x)
        if kode == "RAB_TOTAL_BEDA_NARASI":
            bagian.append(f"Total anggaran pada narasi TOR tidak sama dengan total RAB terlampir; "
                          f"narasi menyebut {b_.split('adalah ')[-1].split(' (sesuai')[0]} "
                          f"sedangkan penjumlahan RAB menghasilkan {fmt(de['total_rab'])}.")
        elif kode == "RAB_TIDAK_TERJUMLAH":
            bagian.append(f"Jumlah pada rincian '{de.get('uraian_baris') or de['lokasi']}' tercatat "
                          f"{fmt(b_)} sehingga penjumlahan baris tidak sama dengan total RAB.")
        elif kode == "MATA_ANGGARAN_HILANG":
            bagian.append(f"Rincian '{de.get('uraian_baris') or a}' tidak terdapat pada mata "
                          f"anggaran, sedangkan total masih mencakup baris tersebut.")
        elif kode == "HARGA_SATUAN_MELEBIHI_PLAFON":
            bagian.append(f"Harga satuan rincian '{de.get('uraian_baris') or de['lokasi']}' sebesar "
                          f"{fmt(b_)} melebihi batas kewajaran; perlu disesuaikan dengan harga pasar.")
        elif kode == "KODE_AKUN_TIDAK_VALID":
            bagian.append(f"Kode akun {b_} pada rincian '{de.get('uraian_baris') or de['lokasi']}' "
                          f"tidak dikenal dalam register akun belanja; gunakan kode yang sesuai.")
        elif kode == "GANTI_SATUAN":
            bagian.append(f"Satuan rincian '{de.get('uraian_baris') or de['lokasi']}' tertulis '{b_}' "
                          f"sementara rincian mengacu pada '{a}'.")
        elif kode == "INKONSISTENSI_VOLUME":
            bagian.append(f"Volume pada narasi ({b_}) tidak konsisten dengan volume pada RAB ({a}).")
        elif kode == "CACAT_TIPIS_DIGIT":
            bagian.append(f"Total RAB tercatat {fmt(b_)}, selisih kecil dari penjumlahan rincian "
                          f"{fmt(a)}.")
        elif kode == "INKONSISTENSI_KURUN_WAKTU":
            bagian.append("Kurun waktu pelaksanaan pada unsur 04 berbenturan dengan pernyataan "
                          "kurun waktu pada bagian lain dokumen.")
        elif kode in ("HAPUS_UNSUR", "HAPUS_DASAR_HUKUM", "HAPUS_KURUN_WAKTU", "ISI_PLACEHOLDER"):
            bagian.append(f"Bagian {de['lokasi']} {ket}; wajib dilengkapi sebelum diajukan.")
        elif kode == "URUTAN_UNSUR_TERTUKAR":
            bagian.append(f"Urutan bagian tidak sesuai template: {ket}.")
        else:
            bagian.append(f"{ket} ({de['lokasi']}).")
    return " ".join(bagian)


def rakit(basis_data: dict, defect_ops: list, nama_varian: str, mutasi=None) -> dict:
    unsur = json.loads(json.dumps(basis_data["unsur"]))   # deep copy: slot tidak boleh terbagi antar varian
    rab = {"total": basis_data["total"],
           "mata_anggaran": json.loads(json.dumps(basis_data["rab"]))}
    teks = basis_data["teks"]
    if mutasi:                      # mutasi kosmetik (varian LOLOS) — sebelum render
        teks = mutasi(unsur, teks)
    defects = []
    for op in defect_ops:
        hasil = op(basis_data, unsur, rab)
        if hasil:
            if hasil["kode"] == "RAB_TOTAL_BEDA_NARASI":
                hasil["total_rab"] = rab["total"]
            defects.append(hasil)
    if defect_ops and not defects:
        # Kegagalan senyap di sini = varian REVISI berubah jadi LOLOS tanpa jejak.
        raise RuntimeError(f"operator tidak menghasilkan defect untuk varian '{nama_varian}'")

    # render ulang teks dari slot unsur (satu sumber kebenaran: slot)
    for slot in sorted(unsur):
        s = unsur[slot]
        nomor = int(slot)
        pos = teks.find(f"{nomor}. {s['judul']}: ")
        if pos == -1:
            continue
        akhir = teks.find("\n", pos)
        if s["isi"]:
            teks = teks[:pos] + f"{nomor}. {s['judul']}: {s['isi']}" + teks[akhir:]
        else:  # slot dikosongkan -> isinya hilang, heading tetap ada
            teks = teks[:pos] + f"{nomor}. {s['judul']}:" + teks[akhir:]
    # slot yang DIHAPUS dari dict (bukan dikosongkan) -> barisnya ikut hilang
    for slot, judul in JUDUL_SLOT.items():
        if slot in unsur:
            continue
        nomor = int(slot)
        pos = teks.find(f"{nomor}. {judul}: ")
        if pos != -1:
            akhir = teks.find("\n", pos)
            teks = teks[:pos] + teks[akhir + 1:]

    label = "REVISI" if defects else "LOLOS"
    catatan = None
    if defects:
        # cacat tipis menyisipkan total_rab pada entri terkait
        for de in defects:
            de.setdefault("total_rab", rab["total"])
        catatan = catatan_revisi(defects)
        for de in defects:
            de.pop("total_rab", None)

    return {
        "id": f"{basis_data['id_basis']}-{nama_varian}",
        "label": label,
        "teks": teks.strip() + "\n",
        "tabel": [{"nama": "RAB", "format": "markdown",
                   "isi": "| kode_akun | uraian | volume | satuan | harga_satuan | jumlah |\n"
                          "|---|---|---|---|---|---|\n" +
                          "\n".join(f"| {r['kode_akun']} | {r['uraian']} | {r['volume']} | "
                                    f"{r['satuan']} | {r['harga_satuan']:,} | {r['jumlah']:,} |"
                                    .replace(",", ".") for r in rab["mata_anggaran"])}],
        "unsur": unsur,
        "rab": rab,
        "defect": defects,
        "catatan_revisi": catatan,
        "meta": {"basis_id": basis_data["id_basis"], "instansi": basis_data["instansi"],
                 "tahun": basis_data["tahun"], "generator": "generate_demo-v2.0.0",
                 "varian": nama_varian, "seed": SEED, "split": None,
                 "masked": True, "dibuat_pada": date.today().isoformat()},
    }


# ---------------------------------------------------------------------------
# 4. Rasio LOLOS:REVISI 1:1 — LOLOS dari mutasi kosmetik, bukan duplikat
# ---------------------------------------------------------------------------
# Setiap basis menghasilkan 15 varian REVISI (1 tipe defect masing-masing) dan
# 15 varian LOLOS (kombinasi berbeda dari aturan parafrase di bawah). Angka
# anggaran, volume, satuan, dan struktur slot TIDAK pernah disentuh oleh aturan
# LOLOS — kalau salah satu menyentuhnya, varian itu berubah jadi cacat.
RULES = [
    (("02",), "memerlukan dukungan pelaksanaan", "membutuhkan dukungan pelaksanaan"),
    (("02",), "sesuai prioritas kerja tahun", "sejalan dengan prioritas kerja tahun"),
    (("03",), "secara tepat waktu, tepat mutu, dan tepat biaya", "tepat waktu, tepat mutu, serta tepat biaya"),
    (("03",), "terlaksananya", "terselenggaranya"),
    (("05",), "melalui penyedia jasa dengan pemilihan sesuai ketentuan yang berlaku",
     "melalui penyedia jasa dengan pemilihan sesuai peraturan yang berlaku"),
    (("05",), "pelaksanaan kegiatan melalui", "kegiatan dilaksanakan melalui"),
    (("08",), "laporan pelaksanaan dan produk akhir", "laporan pelaksanaan serta produk akhir"),
    (("08",), "yang diserahkan kepada", "yang disampaikan kepada"),
    (("04",), "kegiatan dilaksanakan selama", "pelaksanaan berlangsung selama"),
    (("04",), "terhitung sejak kontrak ditandatangani", "sejak kontrak ditandatangani"),
    (("06",), "Sumber Dana: APBN", "Sumber Dana: dana APBN"),
    (("01",), "Surat Keputusan Kepala", "Keputusan Kepala"),
    (("01",), "Nomor 800/", "Nomor 801/"),
    (("01",), "tentang Pedoman Pelaksanaan Kegiatan", "tentang Pedoman Pelaksanaan Kegiatan Tahun Berjalan"),
    (("02",), "prioritas kerja tahun", "agenda kerja tahun"),
    (("08",), "produk akhir", "keluaran akhir"),
]


def buat_mutasi(indeks_aturan: tuple[int, ...]):
    """Bangun fungsi mutasi dari sekumpulan indeks aturan parafrase."""
    def mutasi(unsur: dict, teks: str) -> str:
        for i in indeks_aturan:
            slots, sumber, tujuan = RULES[i]
            for slot in slots:
                s = unsur.get(slot)
                if s and s["isi"] and sumber in s["isi"]:
                    s["isi"] = s["isi"].replace(sumber, tujuan)
        return teks
    return mutasi


def varian_lolos(rng_local: random.Random, jumlah: int) -> list[tuple[str, object]]:
    """Hasilkan `jumlah` kombinasi aturan parafrase yang berbeda."""
    hasil, dipakai = [], set()
    percobaan = 0
    while len(hasil) < jumlah and percobaan < 500:
        percobaan += 1
        k = rng_local.choice([1, 2, 3])
        idx = tuple(sorted(rng_local.sample(range(len(RULES)), k)))
        if idx in dipakai:
            continue
        dipakai.add(idx)
        nama = "lolos_" + "-".join(str(i) for i in idx)
        hasil.append((nama, buat_mutasi(idx)))
    return hasil


OPS = [
    ("hapus_unsur", [op_hapus_unsur]),
    ("hapus_dasar_hukum", [op_hapus_dasar_hukum]),
    ("hapus_kurun_waktu", [op_hapus_kurun_waktu]),
    ("isi_placeholder", [op_isi_placeholder]),
    ("urutan_tertukar", [op_urutan_tertukar]),
    ("mata_anggaran_hilang", [op_mata_anggaran_hilang]),
    ("rab_total_beda_narasi", [op_rab_total_beda_narasi]),
    ("rab_tidak_terjumlah", [op_rab_tidak_terjumlah]),
    ("harga_melebihi_plafon", [op_harga_melebihi_plafon]),
    ("kode_akun_tidak_valid", [op_kode_akun]),
    ("ganti_satuan", [op_ganti_satuan]),
    ("inkonsistensi_volume", [op_volume]),
    ("cacat_tipis", [op_cacat_tipis]),
    ("kurun_waktu_inkonsisten", [op_kurun_waktu_inkonsisten]),
    ("multi_defect", [op_rab_total_beda_narasi, op_isi_placeholder]),
]

# Split WAJIB per basis_id: semua varian satu basis masuk satu split.
def peta_split(bases: list[dict]) -> dict[str, str]:
    """Bagi basis ke train/dev/test. Semua varian satu basis ikut split basisnya."""
    n = len(bases)
    idb = [b["id_basis"] for b in bases]
    if n == 1:
        return {idb[0]: "train"}
    if n == 2:
        return {idb[0]: "train", idb[1]: "dev"}
    n_train = max(1, round(n * 0.8))
    n_dev = max(1, round(n * 0.1))
    n_test = max(1, n - n_train - n_dev)
    if n_train + n_dev + n_test > n:
        n_train = n - n_dev - n_test
    peta = {}
    for i, bid in enumerate(idb):
        if i < n_train:
            peta[bid] = "train"
        elif i < n_train + n_dev:
            peta[bid] = "dev"
        elif i < n_train + n_dev + n_test:
            peta[bid] = "test"
        else:                       # kelebihan -> train (jaga semua basis terpakai)
            peta[bid] = "train"
    return peta


def bangun(bases: list[dict], out_dir: Path, label_sumber: str) -> None:
    global rng
    rng = random.Random(SEED)   # tiap pemanggilan mulai dari seed yang sama
    split_map = peta_split(bases)
    records = []
    for b in bases:
        for nama, ops in OPS:
            rec = rakit(b, ops, nama)
            rec["meta"]["split"] = split_map[b["id_basis"]]
            records.append(rec)
        for nama, mutasi in varian_lolos(rng, len(OPS)):
            rec = rakit(b, [], nama, mutasi=mutasi)
            rec["meta"]["split"] = split_map[b["id_basis"]]
            records.append(rec)

    out_dir.mkdir(parents=True, exist_ok=True)
    for split in ("train", "dev", "test"):
        (out_dir / f"{split}.jsonl").write_text("", encoding="utf-8")
    handles = {s: (out_dir / f"{s}.jsonl").open("a", encoding="utf-8")
               for s in ("train", "dev", "test")}
    try:
        for rec in records:
            handles[rec["meta"]["split"]].write(json.dumps(rec, ensure_ascii=False) + "\n")
    finally:
        for h in handles.values():
            h.close()

    n_lolos = sum(1 for r in records if r["label"] == "LOLOS")
    n_revisi = sum(1 for r in records if r["label"] == "REVISI")
    print(f"{label_sumber}: {len(bases)} basis -> {len(records)} record | "
          f"LOLOS={n_lolos} REVISI={n_revisi} "
          f"(rasio {n_lolos / len(records):.0%}:{n_revisi / len(records):.0%})")
    for s in ("train", "dev", "test"):
        n = sum(1 for r in records if r["meta"]["split"] == s)
        basis_s = sorted({r["meta"]["basis_id"] for r in records if r["meta"]["split"] == s})
        print(f"  {out_dir.name}/{s}.jsonl: {n} record | basis: {', '.join(basis_s) or '-'}")


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Generate dataset sintetis TOR berlabel (LOLOS | REVISI)")
    ap.add_argument("--basis-file", type=Path, default=None,
                    help="JSON daftar basis (keluaran ingest_masked.py). "
                         "Tanpa ini, dipakai 3 basis sintetis bawaan.")
    ap.add_argument("--out-dir", type=Path, default=None,
                    help="direktori keluaran train/dev/test.jsonl (default: direktori skrip)")
    args = ap.parse_args()

    if args.basis_file:
        bases = json.loads(args.basis_file.read_text(encoding="utf-8"))
        if not isinstance(bases, list) or not bases:
            print("basis-file harus berisi daftar basis (list) yang tidak kosong.", file=sys.stderr)
            return 2
        for b in bases:
            for wajib in ("id_basis", "teks", "rab", "total", "unsur", "bulan"):
                if wajib not in b:
                    print(f"basis '{b.get('id_basis', '?')}' tidak punya field '{wajib}'.",
                          file=sys.stderr)
                    return 2
        bangun(bases, args.out_dir or DIR, f"basis-file {args.basis_file.name}")
    else:
        for _b in BASES:
            _b["unsur"] = unsur_slots(_b)
        bangun(BASES, args.out_dir or DIR, "basis sintetis bawaan")
    return 0


if __name__ == "__main__":
    sys.exit(main())
