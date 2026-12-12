#!/usr/bin/env python3
"""
ingest_masked.py — jembatan: dokumen TOR dummy ter-masking -> basis untuk
generate_demo.py.

Alur yang diuji:
    check_masking.py  ->  ingest_masked.py  ->  generate_demo.py --basis-file
                      ->  validate.py  ->  verify_fixtures.py

Bentuk dokumen yang diterima (hasil ekstraksi PDF ke teks, SATU bagian per baris):

    TERMS OF REFERENCE
    Pelaksanaan <tema> Tahun <tahun>
    1. Dasar Hukum: <isi bebas, placeholder [INSTANSI] dst. boleh>
    2. Latar Belakang: ...
    3. Maksud dan Tujuan: ...
    4. Kurun Waktu: kegiatan dilaksanakan selama <N> bulan ...
    5. Sistem Pengadaan: ...
    6. Sumber Dana: ...
    7. Anggaran: total kegiatan adalah Rp<total> (sesuai rincian RAB terlampir).
    8. Output: ...
    RAB
    <kode_akun>|<uraian>|<volume>|<satuan>|<harga_satuan>|<jumlah>

Catatan: parser ini SENGAJA ketat — tujuannya membuktikan format dan menemukan
dokumen yang belum siap, bukan menebak-nebak. Kalau dokumen Anda tidak lolos,
yang perlu diperbaiki adalah format dokumen/masking-nya.

Pakai:
    .venv/bin/python ingest_masked.py --dir contoh-masked --out basis.json
    .venv/bin/python ingest_masked.py --file tor-masked.txt --id-basis tor-2026-101
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# Windows: konsol cp1252 bisa menggagalkan cetakan karakter non-ASCII.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

JUDUL_SLOT = {
    "01": "Dasar Hukum", "02": "Latar Belakang", "03": "Maksud dan Tujuan",
    "04": "Kurun Waktu", "05": "Sistem Pengadaan", "06": "Sumber Dana",
    "07": "Anggaran", "08": "Output",
}
DURASI_RX = re.compile(r"selama\s+(\d+)\s+bulan", re.IGNORECASE)
TOTAL_RX = re.compile(r"Rp\s?([\d.]{5,})")
SLOT_RX = {k: re.compile(rf"^{int(k)}\.\s*{v}:\s*(.*)$") for k, v in JUDUL_SLOT.items()}


def angka_rupiah(s: str) -> int:
    return int(s.replace(".", "").replace(",", ""))


def parse_dokumen(teks: str, id_basis: str) -> tuple[dict, list[str]]:
    err: list[str] = []
    teks = teks.replace("\r\n", "\n")

    # --- slot 01-08 ---
    unsur: dict[str, dict] = {}
    for baris in teks.split("\n"):
        for kode, rx in SLOT_RX.items():
            m = rx.match(baris.strip())
            if not m:
                continue
            isi = m.group(1).strip()
            unsur[kode] = {"kode": kode, "judul": JUDUL_SLOT[kode],
                           "isi": isi,
                           "status": "TERISI" if isi else "KOSONG"}
    hilang = [k for k in JUDUL_SLOT if k not in unsur]
    if hilang:
        err.append(f"slot tidak ditemukan: {hilang} — periksa penomoran "
                   f"(harus '1. Dasar Hukum: ...' dst, satu baris per bagian)")
    for kode, s in unsur.items():
        if s["status"] == "KOSONG" and kode != "01":
            err.append(f"slot {kode} ({s['judul']}) kosong — hanya slot 01 yang "
                       f"boleh kosong (defect HAPUS_DASAR_HUKUM)")

    # --- durasi & total dari narasi ---
    m_dur = DURASI_RX.search(unsur.get("04", {}).get("isi", ""))
    if not m_dur:
        err.append("durasi tidak terbaca di slot 04 — butuh frasa "
                   "'... dilaksanakan selama <N> bulan ...'")
        bulan = 0
    else:
        bulan = int(m_dur.group(1))

    isi_07 = unsur.get("07", {}).get("isi", "")
    m_tot = TOTAL_RX.search(isi_07)
    if not m_tot:
        err.append("total anggaran tidak terbaca di slot 07 — butuh 'Rp<angka>'")
        total = 0
    else:
        total = angka_rupiah(m_tot.group(1))

    # --- tabel RAB ---
    rab: list[dict] = []
    mulai = False
    for baris in teks.split("\n"):
        b = baris.strip()
        if re.fullmatch(r"RAB\s*", b, re.IGNORECASE):
            mulai = True
            continue
        if not mulai or not b:
            continue
        bagian = [x.strip() for x in b.split("|")]
        if len(bagian) != 6:
            err.append(f"baris RAB bukan 6 kolom: '{b[:60]}' "
                       f"(format: kode|uraian|volume|satuan|harga|jumlah)")
            continue
        kode, uraian, vol, satuan, harga, jumlah = bagian
        try:
            rab.append({"kode_akun": kode, "uraian": uraian,
                        "volume": float(vol) if "." in vol else int(vol),
                        "satuan": satuan,
                        "harga_satuan": angka_rupiah(harga),
                        "jumlah": angka_rupiah(jumlah)})
        except ValueError:
            err.append(f"angka tidak terbaca pada baris RAB: '{b[:60]}'")
    if not rab:
        err.append("tidak ada baris RAB — butuh blok 'RAB' lalu baris "
                   "'kode|uraian|volume|satuan|harga|jumlah'")
    else:
        for i, r in enumerate(rab):
            if r["volume"] * r["harga_satuan"] != r["jumlah"]:
                err.append(f"baris RAB #{i} ('{r['uraian']}'): volume*harga != jumlah "
                           f"({r['volume']}*{r['harga_satuan']} != {r['jumlah']}) — "
                           f"basis harus konsisten sebelum dipakai")
        if sum(r["jumlah"] for r in rab) != total:
            err.append(f"sum(baris RAB)={sum(r['jumlah'] for r in rab):,} != total narasi "
                       f"{total:,} — basis harus konsisten sebelum dipakai".replace(",", "."))
        if bulan and sum(1 for r in rab if r["satuan"] == "bulan") != bulan:
            err.append(f"jumlah baris bersatuan 'bulan' ({sum(1 for r in rab if r['satuan'] == 'bulan')}) "
                       f"!= durasi pada slot 04 ({bulan} bulan) — "
                       f"INKONSISTENSI_KURUN_WAKTU butuh acuan yang konsisten")

    basis = {
        "id_basis": id_basis,
        "instansi": "[INSTANSI]",
        "tahun": None,
        "total": total,
        "bulan": bulan,
        "teks": teks,
        "rab": rab,
        "unsur": unsur,
    }
    m_tahun = re.search(r"Tahun\s+(\d{4})", teks)
    if m_tahun:
        basis["tahun"] = int(m_tahun.group(1))
    return basis, err


def main() -> int:
    ap = argparse.ArgumentParser(description="Ingest dokumen TOR dummy ter-masking -> basis.json")
    ap.add_argument("--file", type=Path, nargs="*", default=None)
    ap.add_argument("--dir", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=Path("basis.json"))
    ap.add_argument("--id-basis", type=str, default=None,
                    help="dipakai bila hanya satu --file")
    args = ap.parse_args()

    files: list[Path] = []
    if args.file:
        files.extend(args.file)
    if args.dir:
        files.extend(sorted(args.dir.glob("*.txt")) + sorted(args.dir.glob("*.md")))
    if not files:
        ap.error("berikan --file atau --dir")

    daftar, gagal = [], []
    for f in files:
        if args.id_basis and len(files) == 1:
            id_basis = args.id_basis
        else:
            m = re.search(r"(\d{4})[-_](\d{3})", f.stem)
            id_basis = f"tor-{m.group(1)}-{m.group(2)}" if m else f"tor-0000-{abs(hash(f.stem)) % 1000:03d}"
        basis, err = parse_dokumen(f.read_text(encoding="utf-8-sig"), id_basis)
        if err:
            gagal.append((f.name, err))
        else:
            daftar.append(basis)
            print(f"OK   {f.name} -> {id_basis} (total Rp{basis['total']:,} | "
                  f"{len(basis['rab'])} baris RAB | {basis['bulan']} bulan)".replace(",", "."))

    for nama, err in gagal:
        print(f"GAGAL {nama}:")
        for e in err:
            print(f"      - {e}")

    if not daftar:
        print("\nTidak ada basis yang lolos parse. Perbaiki dokumen lalu ulangi.")
        return 1

    args.out.write_text(json.dumps(daftar, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n{len(daftar)} basis ditulis ke {args.out}"
          + (f" ({len(gagal)} dokumen gagal)" if gagal else ""))
    return 0 if not gagal else 1


if __name__ == "__main__":
    sys.exit(main())
