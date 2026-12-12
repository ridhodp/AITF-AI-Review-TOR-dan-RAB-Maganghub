#!/usr/bin/env python3
"""
check_masking.py — gerbang penerimaan hasil masking (prasyarat tahap 3).

Menjalankan ambang di masking-policy.yaml atas dokumen TOR yang sudah
ter-masking. Dipakai SEBELUM varian defect digenerate: hasil masking yang
ditolak gate ini tidak boleh masuk pipeline.

Pakai:
    .venv/bin/python check_masking.py --file tor-masked.txt
    .venv/bin/python check_masking.py --dir masked/ --mask-map peta.json
    .venv/bin/python check_masking.py --selftest        # uji gate itu sendiri

Exit 0 = diterima, 1 = ditolak, 2 = selftest gagal.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

import yaml

# Windows: konsol cp1252 bisa menggagalkan cetakan karakter non-ASCII (—, ≥, •).
# Reconfigure ke UTF-8; kalau tidak didukung, turunkan ke errors="replace" agar
# tidak crash — lebih baik karakter terganti daripada pipeline berhenti.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

DURASI_RX = re.compile(r"\b\d+\s*(bulan|tahun|hari|minggu)\b", re.IGNORECASE)
RUPIAH_RX = re.compile(r"Rp\s?[\d.]{5,}")


def muat_policy(path: Path) -> dict:
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def cek_dokumen(teks: str, policy: dict, peta: dict | None, nama: str,
                errors: list[str], warns: list[str]) -> None:
    gate = policy["gate"]

    # 1. sisa PII
    if gate.get("wajib_nol_pii_sisa"):
        for ent in policy["wajib_masking"]:
            pola = ent.get("pola")
            if not pola:
                continue
            rx = re.compile(pola)
            hits = rx.findall(teks)
            if hits:
                errors.append(f"[{nama}] sisa PII '{ent['nama']}' ({len(hits)}x) — "
                              f"contoh: {hits[0][:12]}...")

    # 2. skema placeholder
    token = re.findall(r"\[([A-Za-z0-9_]+)\]", teks)
    pola_ph = re.compile(policy["skema_placeholder"]["pola"])
    valid, invalid = [], []
    for t in sorted(set(token)):
        (valid if pola_ph.match(f"[{t}]") else invalid).append(t)
    if gate.get("wajib_skema_placeholder_sesuai") and invalid:
        errors.append(f"[{nama}] placeholder tidak sesuai skema: {invalid}")
    if not token:
        errors.append(f"[{nama}] tidak ada placeholder sama sekali — "
                      f"diduga dokumen tidak di-masking")
    if valid:
        warns.append(f"[{nama}] placeholder terpakai: {', '.join(valid)}")

    # 3. angka anggaran masih ada
    if gate.get("wajib_angka_masih_ada") and not RUPIAH_RX.search(teks):
        errors.append(f"[{nama}] tidak ada angka rupiah — defect numerik akan mati; "
                      f"cek strategi_angka di masking-policy.yaml")

    # 4. durasi masih ada
    if gate.get("wajib_durasi_masih_ada") and not DURASI_RX.search(teks):
        errors.append(f"[{nama}] tidak ada durasi (bulan/tahun/hari) — "
                      f"INKONSISTENSI_KURUN_WAKTU akan mati")

    # 5. satuan masih ada
    if gate.get("wajib_satuan_masih_ada"):
        satuan_umum = ["bulan", "orang", "kali", "paket", "hari", "tahun"]
        if not any(s in teks.lower() for s in satuan_umum):
            errors.append(f"[{nama}] tidak ada satuan — GANTI_SATUAN / "
                          f"INKONSISTENSI_VOLUME akan mati")

    # 6./7. peta padanan
    if peta is not None:
        if gate.get("periksa_konsistensi_peta"):
            # satu nilai sumber hanya boleh punya satu placeholder
            nilai = {}
            for asal, ph in peta.items():
                if asal in nilai and nilai[asal] != ph:
                    errors.append(f"[{nama}] peta tidak konsisten: '{asal}' -> "
                                  f"{nilai[asal]} dan {ph}")
                nilai[asal] = ph
            for asal, ph in peta.items():
                if not pola_ph.match(str(ph)):
                    errors.append(f"[{nama}] peta: placeholder '{ph}' untuk '{asal}' "
                                  f"tidak sesuai skema")
            # placeholder di dokumen harus ada di peta
            tak_dipetakan = [v for v in valid if v not in {str(x).strip('[]') for x in peta.values()}]
            if tak_dipetakan:
                warns.append(f"[{nama}] placeholder tidak ada di peta: {tak_dipetakan}")
        if gate.get("periksa_kebocoran_peta"):
            bocor = [asal for asal in peta if len(asal) >= 4 and asal in teks]
            if bocor:
                errors.append(f"[{nama}] KEBOCORAN: {len(bocor)} nilai asli masih ada "
                              f"di teks padahal ada di peta masking: "
                              f"{[b[:14] + '...' for b in bocor[:5]]}")


def proses(targets: list[Path], policy_path: Path, peta_path: Path | None) -> int:
    policy = muat_policy(policy_path)
    peta = None
    if peta_path:
        peta = json.loads(peta_path.read_text(encoding="utf-8"))

    errors: list[str] = []
    warns: list[str] = []
    n = 0
    for t in targets:
        if t.is_dir():
            files = sorted(t.glob("*.txt")) + sorted(t.glob("*.md"))
        else:
            files = [t]
        for f in files:
            n += 1
            cek_dokumen(f.read_text(encoding="utf-8-sig"), policy, peta, f.name, errors, warns)

    if n == 0:
        print("Tidak ada dokumen diperiksa.")
        return 2

    print(f"Dokumen diperiksa: {n}")
    print(f"ERROR ({len(errors)})")
    for e in errors:
        print(f"  - {e}")
    if not errors:
        print("  - tidak ada")
    if warns:
        print(f"INFO ({len(warns)})")
        for w in warns:
            print(f"  - {w}")
    print()
    print("PUTUSAN:", "DITERIMA — boleh masuk tahap injeksi defect" if not errors
          else "DITOLAK — perbaiki masking sebelum lanjut")
    return 0 if not errors else 1


def selftest(policy_path: Path) -> int:
    """Buktikan gate bekerja: dokumen baik DITERIMA, 3 dokumen rusak DITOLAK."""
    policy = muat_policy(policy_path)

    baik = ("TERMS OF REFERENCE Pelaksanaan Kegiatan Tahun 2026\n"
            "1. Dasar Hukum: Keputusan Kepala [INSTANSI] Nomor [NOMOR_SURAT].\n"
            "2. Penanggung jawab: [NAMA] ([NIP]), kontak [EMAIL] / [TELEPON].\n"
            "4. Kurun Waktu: kegiatan dilaksanakan selama 6 bulan.\n"
            "7. Anggaran: total kegiatan adalah Rp243.000.000 (sesuai RAB terlampir).\n"
            "RAB: honorarium 4 orang, rapat 2 kali, konsultansi 6 bulan.\n")
    rusak_pii = baik.replace("[TELEPON]", "081234567890")
    rusak_angka = baik.replace("Rp243.000.000", "[ANGGARAN]")
    rusak_leak = baik.replace("[INSTANSI]", "[INSTANSI]")
    peta = {"Dinas Pendidikan Provinsi Nusantara": "[INSTANSI]",
            "Dr. Budi Santoso, M.T.": "[NAMA]",
            "199001012024121001": "[NIP]"}
    rusak_leak = rusak_leak + "\nDinas Pendidikan Provinsi Nusantara menyatakan bersedia.\n"

    hasil = {}
    with tempfile.TemporaryDirectory() as tmp:
        tmpd = Path(tmp)
        kasus = {"baik": (baik, None), "pii_sisa": (rusak_pii, None),
                 "angka_dimasking": (rusak_angka, None), "bocor_peta": (rusak_leak, peta)}
        for nama, (teks, p) in kasus.items():
            f = tmpd / f"{nama}.txt"
            f.write_text(teks, encoding="utf-8")
            errs: list[str] = []
            wrn: list[str] = []
            cek_dokumen(teks, policy, p, nama, errs, wrn)
            hasil[nama] = (len(errs) == 0, errs)

    gagal = False
    for nama, (lolos, errs) in hasil.items():
        harapan = "DITERIMA" if nama == "baik" else "DITOLAK"
        status = "benar" if (nama == "baik") == lolos else "SALAH"
        if status == "SALAH":
            gagal = True
        print(f"selftest {nama}: {harapan} -> {'DITERIMA' if lolos else 'DITOLAK'} ({status})")
        for e in errs:
            print(f"      {e}")
    print()
    print("selftest:", "LULUS — gate bekerja" if not gagal else "GAGAL — gate tidak andal")
    return 2 if gagal else 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Gerbang penerimaan hasil masking TOR")
    ap.add_argument("--file", type=Path, nargs="*", default=None)
    ap.add_argument("--dir", type=Path, default=None)
    ap.add_argument("--policy", type=Path, default=Path(__file__).with_name("masking-policy.yaml"))
    ap.add_argument("--mask-map", type=Path, default=None,
                    help="JSON peta padanan asli->placeholder (opsional, untuk cek kebocoran)")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        return selftest(args.policy)

    targets = []
    if args.file:
        targets.extend(args.file)
    if args.dir:
        targets.append(args.dir)
    if not targets:
        ap.error("berikan --file atau --dir, atau pakai --selftest")
    return proses(targets, args.policy, args.mask_map)


if __name__ == "__main__":
    sys.exit(main())
