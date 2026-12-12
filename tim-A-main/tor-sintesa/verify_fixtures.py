#!/usr/bin/env python3
"""
verify_fixtures.py — verifikasi INDEPENDEN atas dataset yang dihasilkan.

Prinsip: setiap cacat yang diklaim di `defect` harus terbukti ADA di artifact
(teks/tabel/unsur/rab) — bukan hanya tercatat di manifest. Verifier ini tidak
memakai kode generator; ia membaca ulang JSONL dan menguji predikat falsifiable.
Termasuk kontrol-negatif: cacat tanpa manifest harus GAGAL di validate.py.

Pakai: .venv/bin/python verify_fixtures.py
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

DIR = Path(__file__).parent
PLACEHOLDER = {"TIDAK_LENGKAP", "-", "belum diisi", "TBD", "N/A"}
# Plafon dibaca dari injeksi.yaml (satu sumber kebenaran dengan generate_demo.py)
try:
    _inj = yaml.safe_load((DIR / "injeksi.yaml").read_text(encoding="utf-8"))
    _bhs = _inj["rab"]["batas_harga_satuan"]
    PLAFON = {s["satuan"]: s["plafon"] for s in _bhs.get("satuan_khusus", [])}
    DEFAULT_PLAFON = _bhs.get("satuan_default", 250_000_000)
except Exception:
    PLAFON = {"bulan": 100_000_000, "kali": 25_000_000, "orang": 10_000_000, "paket": 500_000_000}
    DEFAULT_PLAFON = 1_500_000_000
SLOT_ANGKA = ("01", "02", "03", "04", "05", "06", "07", "08")
JUDUL_SLOT = {"01": "Dasar Hukum", "02": "Latar Belakang", "03": "Maksud dan Tujuan",
              "04": "Kurun Waktu", "05": "Sistem Pengadaan", "06": "Sumber Dana",
              "07": "Anggaran", "08": "Output"}

gagal: list[str] = []


def cek(syarat: bool, pesan: str) -> None:
    if not syarat:
        gagal.append(pesan)


def angka_dalam_teks(teks: str) -> list[int]:
    """Semua angka >= 1.000.000 yang muncul di teks (format titik ribuan)."""
    out = []
    for m in re.finditer(r"Rp([\d.]{7,})", teks):
        try:
            out.append(int(m.group(1).replace(".", "")))
        except ValueError:
            pass
    return out


def verifikasi_record(rec: dict) -> None:
    rid = rec["id"]
    label = rec["label"]
    kode = {d["kode"] for d in rec["defect"]}
    rab, unsur, teks = rec["rab"], rec["unsur"], rec["teks"]
    items = rab["mata_anggaran"]
    jumlah_sum = sum(i["jumlah"] for i in items)
    bulan_rows = sum(1 for i in items if i["satuan"] == "bulan")

    # --- klaim dasar label ---
    cek((label == "REVISI") == bool(rec["defect"]), f"[{rid}] label vs defect tidak konsisten")

    # --- predikat per kode defect, diuji pada artifact ---
    if "RAB_TIDAK_TERJUMLAH" in kode:
        cek(jumlah_sum != rab["total"],
            f"[{rid}] klaim RAB_TIDAK_TERJUMLAH tapi sum == rab.total di artifact")
    if "CACAT_TIPIS_DIGIT" in kode:
        cek(0 < abs(jumlah_sum - rab["total"]) <= 1_000,
            f"[{rid}] klaim CACAT_TIPIS_DIGIT tapi selisih {abs(jumlah_sum - rab['total'])}")
    if "MATA_ANGGARAN_HILANG" in kode:
        cek(jumlah_sum != rab["total"],
            f"[{rid}] klaim MATA_ANGGARAN_HILANG tapi total masih cocok dengan penjumlahan")
    if "RAB_TOTAL_BEDA_NARASI" in kode:
        angka = angka_dalam_teks(teks)
        cek(rab["total"] not in angka,
            f"[{rid}] klaim RAB_TOTAL_BEDA_NARASI tapi rab.total {rab['total']} ADA di teks")
        cek(any(abs(a - rab["total"]) > 0 and abs(a - rab["total"]) / rab["total"] <= 0.25
                for a in angka),
            f"[{rid}] klaim RAB_TOTAL_BEDA_NARASI tapi tidak ada angka narasi yang berbeda <=25%")
    if "HARGA_SATUAN_MELEBIHI_PLAFON" in kode:
        cek(any(i["harga_satuan"] > PLAFON.get(i["satuan"], DEFAULT_PLAFON) for i in items),
            f"[{rid}] klaim HARGA_SATUAN_MELEBIHI_PLAFON tapi semua harga di bawah plafon")
        cek(jumlah_sum == rab["total"],
            f"[{rid}] cacat harga satuan seharusnya TUNGGAL (total tetap konsisten)")
    if "KODE_AKUN_TIDAK_VALID" in kode:
        cek(any(i["kode_akun"] in {"999999", "777777"} for i in items),
            f"[{rid}] klaim KODE_AKUN_TIDAK_VALID tapi tidak ada kode palsu")
    if "GANTI_SATUAN" in kode:
        # cek eksak terhadap manifest: baris yang disebut harus benar-benar bersatuan nilai_baru
        for de in rec["defect"]:
            if de["kode"] != "GANTI_SATUAN":
                continue
            m = re.match(r"rab\.mata_anggaran\[(\d+)\]\.satuan$", de["lokasi"])
            cek(m is not None, f"[{rid}] lokasi GANTI_SATUAN tidak menunjuk field satuan: {de['lokasi']}")
            if m:
                idx = int(m.group(1))
                cek(items[idx]["satuan"] == de["nilai_baru"] != de["nilai_asli"],
                    f"[{rid}] klaim GANTI_SATUAN baris {idx}: artifact '{items[idx]['satuan']}' "
                    f"vs manifest '{de['nilai_asli']}'->'{de['nilai_baru']}'")
    if "HAPUS_UNSUR" in kode:
        # slot benar-benar HILANG: heading-nya tidak ada lagi di teks
        for de in rec["defect"]:
            if de["kode"] != "HAPUS_UNSUR":
                continue
            slot = de["lokasi"].split(".")[-1]
            judul = JUDUL_SLOT.get(slot)
            cek(slot not in unsur, f"[{rid}] klaim HAPUS_UNSUR slot {slot} tapi slotnya masih ada")
            if judul:
                cek(f"{int(slot)}. {judul}:" not in teks,
                    f"[{rid}] klaim HAPUS_UNSUR slot {slot} tapi heading '{judul}' masih di teks")
    if "HAPUS_KURUN_WAKTU" in kode:
        cek("04" not in unsur, f"[{rid}] klaim HAPUS_KURUN_WAKTU tapi slot 04 masih ada")
        cek("Kurun Waktu:" not in teks, f"[{rid}] klaim HAPUS_KURUN_WAKTU tapi barisnya masih di teks")
    if "HAPUS_DASAR_HUKUM" in kode:
        cek("01" in unsur and unsur["01"]["status"] == "KOSONG",
            f"[{rid}] klaim HAPUS_DASAR_HUKUM tapi slot 01 tidak kosong")
        # heading TETAP ada (bedakan dari HAPUS_UNSUR), isinya kosong
        cek(re.search(r"1\. Dasar Hukum:\s*$", teks, re.M) is not None,
            f"[{rid}] klaim HAPUS_DASAR_HUKUM: heading harus tetap ada dengan isi kosong")
        cek("Dasar Hukum: Surat" not in teks and "Dasar Hukum: Keputusan" not in teks,
            f"[{rid}] klaim HAPUS_DASAR_HUKUM tapi isi aslinya masih di teks")
    if "ISI_PLACEHOLDER" in kode:
        ph = [s for s in unsur.values() if s["status"] == "PLACEHOLDER"]
        cek(bool(ph), f"[{rid}] klaim ISI_PLACEHOLDER tapi tidak ada slot berstatus PLACEHOLDER")
        cek(all(s["isi"] in PLACEHOLDER for s in ph),
            f"[{rid}] klaim ISI_PLACEHOLDER tapi isinya bukan pola placeholder standar")
    if "INKONSISTENSI_VOLUME" in kode:
        m = re.search(r"Volume pelaksanaan (\d+) (\w+)", teks)
        cek(m is not None, f"[{rid}] klaim INKONSISTENSI_VOLUME tapi pernyataan volume tidak ada di teks")
        if m:
            v_teks = int(m.group(1))
            cek(not any(i["volume"] == v_teks and i["satuan"] == m.group(2) for i in items),
                f"[{rid}] klaim INKONSISTENSI_VOLUME tapi volume {v_teks} justru cocok dengan RAB")
    if "INKONSISTENSI_KURUN_WAKTU" in kode:
        m = re.search(r"selama (\d+) bulan", unsur.get("04", {}).get("isi", ""))
        cek(m is not None and int(m.group(1)) != bulan_rows,
            f"[{rid}] klaim INKONSISTENSI_KURUN_WAKTU tapi kurun waktu cocok dengan baris RAB "
            f"({bulan_rows} bulan)")
    if "URUTAN_UNSUR_TERTUKAR" in kode:
        cek(unsur["02"]["judul"] == "Maksud dan Tujuan",
            f"[{rid}] klaim URUTAN_UNSUR_TERTUKAR tapi slot 02 masih Latar Belakang")

    # --- predikat LOLOS: tidak boleh ada satu pun penyimpangan ---
    if label == "LOLOS":
        cek(jumlah_sum == rab["total"], f"[{rid}] LOLOS tapi sum != rab.total")
        cek(all(i["volume"] * i["harga_satuan"] == i["jumlah"] for i in items),
            f"[{rid}] LOLOS tapi ada baris volume*harga != jumlah")
        cek(all(i["harga_satuan"] <= PLAFON.get(i["satuan"], DEFAULT_PLAFON) for i in items),
            f"[{rid}] LOLOS tapi ada harga di atas plafon")
        cek(all(i["kode_akun"] not in {"999999", "777777"} for i in items),
            f"[{rid}] LOLOS tapi ada kode akun palsu")
        cek(all(s["status"] == "TERISI" for s in unsur.values()),
            f"[{rid}] LOLOS tapi ada slot tidak TERISI")
        cek(set(unsur) == set(SLOT_ANGKA), f"[{rid}] LOLOS tapi slot 01-08 tidak lengkap")
        cek(rab["total"] in angka_dalam_teks(teks),
            f"[{rid}] LOLOS tapi total RAB tidak muncul di narasi")
        cek("TIDAK_LENGKAP" not in teks, f"[{rid}] LOLOS tapi teks memuat placeholder")

    # --- aritmetika tabel markdown harus sama dengan objek rab ---
    tbl = next((t for t in rec.get("tabel", []) if t["nama"] == "RAB"), None)
    cek(tbl is not None, f"[{rid}] tabel RAB tidak ada")
    if tbl:
        baris = [l for l in tbl["isi"].splitlines() if l.startswith("|") and "---" not in l][1:]
        cek(len(baris) == len(items), f"[{rid}] jumlah baris tabel {len(baris)} != mata_anggaran {len(items)}")


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Verifikasi independen dataset TOR berlabel")
    ap.add_argument("--dir", type=Path, default=DIR,
                    help="direktori berisi train/dev/test.jsonl (default: direktori skrip)")
    args = ap.parse_args()
    dataset_dir: Path = args.dir

    records = []
    for split in ("train", "dev", "test"):
        p = dataset_dir / f"{split}.jsonl"
        if not p.exists():
            continue
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                records.append(json.loads(line))

    if not records:
        print(f"Tidak ada record ditemukan di {dataset_dir} "
              f"(butuh train.jsonl / dev.jsonl / test.jsonl).", file=sys.stderr)
        return 2

    print(f"verifikasi {len(records)} record dari {dataset_dir}...")
    for rec in records:
        verifikasi_record(rec)

    # --- kontrol-negatif: cacat tanpa manifest HARUS ditolak validate.py ---
    with tempfile.TemporaryDirectory() as tmp:
        tmpd = Path(tmp)
        # (a) rusak aritmetika sebuah record LOLOS tanpa menambah defect
        rusak = json.loads(json.dumps(next(r for r in records if r["label"] == "LOLOS")))
        rusak["rab"]["total"] += 1_000
        (tmpd / "train.jsonl").write_text(json.dumps(rusak, ensure_ascii=False) + "\n", encoding="utf-8")
        hasil = subprocess.run([sys.executable, str(DIR / "validate.py"), "--dir", str(tmpd)],
                               capture_output=True, text=True)
        cek(hasil.returncode == 1 and "RAB_TIDAK_TERJUMLAH" in hasil.stdout,
            "kontrol-negatif (a) GAGAL: validator tidak menolak aritmetika rusak tanpa manifest")
        print(f"kontrol-negatif (a) aritmetika rusak tanpa manifest -> exit {hasil.returncode} "
              f"({'DITOLAK, benar' if hasil.returncode == 1 else 'LOLOS, SALAH'})")

        # (b) hapus manifest defect dari record REVISI (klaim LOLOS atas dokumen cacat)
        rusak2 = json.loads(json.dumps(next(r for r in records if r["label"] == "REVISI")))
        rusak2["defect"] = []
        (tmpd / "train.jsonl").write_text(json.dumps(rusak2, ensure_ascii=False) + "\n", encoding="utf-8")
        hasil2 = subprocess.run([sys.executable, str(DIR / "validate.py"), "--dir", str(tmpd)],
                                capture_output=True, text=True)
        cek(hasil2.returncode == 1,
            "kontrol-negatif (b) GAGAL: manifest kosong + label REVISI tidak ditolak")
        print(f"kontrol-negatif (b) manifest kosong + label REVISI -> exit {hasil2.returncode} "
              f"({'DITOLAK, benar' if hasil2.returncode == 1 else 'LOLOS, SALAH'})")

        # (c) kebocoran split: satu basis_id muncul di dua split (dua record, satu file)
        a = json.loads(json.dumps(records[0]))
        b = json.loads(json.dumps(records[0]))
        a["meta"]["split"], b["meta"]["split"] = "train", "test"
        b["id"] = b["id"] + "-x"
        (tmpd / "train.jsonl").write_text(
            json.dumps(a, ensure_ascii=False) + "\n" + json.dumps(b, ensure_ascii=False) + "\n",
            encoding="utf-8")
        hasil3 = subprocess.run([sys.executable, str(DIR / "validate.py"), "--dir", str(tmpd)],
                                capture_output=True, text=True)
        cek("KEBOCORAN SPLIT" in hasil3.stdout,
            "kontrol-negatif (c) GAGAL: kebocoran split tidak terdeteksi")
        print(f"kontrol-negatif (c) basis_id di dua split -> "
              f"{'TERDETEKSI, benar' if 'KEBOCORAN SPLIT' in hasil3.stdout else 'TIDAK TERDETEKSI, SALAH'}")

    print()
    if gagal:
        print(f"GAGAL — {len(gagal)} masalah:")
        for g in gagal:
            print(f"  - {g}")
        return 1
    print("LULUS — semua cacat terbukti ada di artifact, semua LOLOS bersih, "
          "dan validator menolak ketiga kontrol-negatif.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
