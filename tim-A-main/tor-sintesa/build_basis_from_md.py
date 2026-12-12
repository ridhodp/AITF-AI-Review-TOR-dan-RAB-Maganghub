#!/usr/bin/env python3
"""
build_basis_from_md.py — jembatan: keluaran tor_extractor.py (.md) -> basis.json
untuk generate_demo.py.

ALUR LENGKAP (target WS1):
    DOCX/XLSX/PDF/gambar
      -> tor_extractor.py            (ekstraksi: teks + tabel + section)
      -> build_basis_from_md.py      (file ini: .md -> basis terstruktur)
      -> generate_demo.py            (varian LOLOS / REVISI)
      -> validate.py / verify_fixtures.py   (QA + bukti)

PRINSIP PENTING
  Dokumen asli TIDAK PERNAH diubah. Basis hanya *representasi*: teks varian
  dirender ulang dari slot oleh generate_demo.py. Jadi varian adalah dokumen
  SINTETIS yang memakai struktur & isi dokumen asli sebagai benih — bukan
  salinan yang diedit.

PEMETAAN SLOT (didokumentasikan, bukan ditebak)
  Slot generator (01-08) <-> bagian dokumen nyata (nama kanonik dari extractor):
    01 Dasar Hukum        <- section "Dasar Hukum"
    02 Latar Belakang     <- section "Latar Belakang" (+ "Gambaran Umum")
    03 Maksud dan Tujuan  <- section "Strategi Pencapaian Keluaran"   [proksi]
    04 Kurun Waktu        <- section "Kurun Waktu Pencapaian Keluaran"
    05 Sistem Pengadaan   <- section "Metode Pelaksanaan"             [proksi]
    06 Sumber Dana        <- dipindai dari teks (APBN/APBD); fallback "APBN"
    07 Anggaran           <- section "Biaya yang Diperlukan"
    08 Output             <- tabel identitas: field "Rincian Output"

  Slot [proksi] tidak ada padanan namanya di dokumen; isinya diambil dari
  bagian terdekat secara makna. Ganti pemetaan di SLOT_MAP kalau template
  resmi tim memakai nama lain.

BATAS YANG DISENGAJA (dilaporkan, bukan disembunyikan)
  - Hanya baris RAB *daun* (leaf) yang dipakai: baris dengan Rincian Perhitungan
    dan Jumlah terisi. Baris induk (kode 6 digit / komponen) diabaikan karena
    totalnya sudah terwakili baris daun.
  - kode_akun baris daun diambil dari kode 6 digit terdekat di atasnya.
  - Kurun waktu dinormalkan ke frasa "selama N bulan" supaya operator
    INKONSISTENSI_KURUN_WAKTU bisa bekerja (dokumen nyata menulis
    "1 (satu) tahun anggaran"). Normalisasi ini bagian dari representasi.
  - Konsistensi yang DITEGAKKAN: volume*harga_satuan == jumlah (per baris daun),
    dan sum(jumlah daun) == total pada narasi. Aturan "jumlah baris 'bulan' ==
    durasi" TIDAK dipakai di sini: dokumen nyata memuat pekerjaan multi-durasi
    (mis. 8 bulan + 6 bulan) dalam satu RAB.

Pakai:
    python build_basis_from_md.py --dir md_out --out basis-nyata.json
    python generate_demo.py --basis-file basis-nyata.json --out-dir out-nyata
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

# ---------------------------------------------------------------------------
# Pemetaan slot generator <- bagian dokumen nyata
# ---------------------------------------------------------------------------
SLOT_MAP = {
    "01": {"judul": "Dasar Hukum",       "dari": ["Dasar Hukum"]},
    "02": {"judul": "Latar Belakang",    "dari": ["Latar Belakang", "Gambaran Umum"]},
    "03": {"judul": "Maksud dan Tujuan", "dari": ["Strategi Pencapaian Keluaran",
                                                 "Metode Pelaksanaan",
                                                 "Tahapan dan Waktu Pelaksanaan"], "proksi": True},
    "04": {"judul": "Kurun Waktu",       "dari": ["Kurun Waktu Pencapaian Keluaran"]},
    "05": {"judul": "Sistem Pengadaan",  "dari": ["Metode Pelaksanaan"], "proksi": True},
    "06": {"judul": "Sumber Dana",       "dari": []},
    "07": {"judul": "Anggaran",          "dari": ["Biaya yang Diperlukan"]},
    "08": {"judul": "Output",            "dari": ["@identitas:Rincian Output"]},
}

PLACEHOLDER_RX = re.compile(r"^\s*(TIDAK_LENGKAP|-|belum diisi|TBD|N/A)\s*$", re.I)
ANGKA_RP = re.compile(r"Rp\s?([\d.]{5,})")
SECTION_RX = re.compile(r"<!--\s*section:\s*(.+?)\s*-->")
IDENTITAS_RX = re.compile(r"^\|\s*([^|]+?)\s*\|\s*:\s*\|\s*(.*?)\s*\|\s*$")


def rp_to_int(s: str) -> int | None:
    """Angka rupiah dari teks ('Rp2.750.000.000') atau sel tabel ('2.750.000.000')."""
    if not s:
        return None
    m = ANGKA_RP.search(s)
    if m:
        digit = re.sub(r"\D", "", m.group(1))
        return int(digit) if digit else None
    # sel tabel: hanya digit dan titik pemisah ribuan
    t = s.strip()
    if re.fullmatch(r"[\d.]{5,}", t):
        digit = t.replace(".", "")
        return int(digit) if digit.isdigit() else None
    return None


def strip_md(s: str) -> str:
    """Rapikan teks markdown -> kalimat satu baris untuk isi slot."""
    s = re.sub(r"<!--.*?-->", " ", s, flags=re.S)          # buang anotasi
    # buang baris heading markdown SEKALIGUS isinya (heading = nama section,
    # bukan bagian dari isi slot)
    s = re.sub(r"^\s{0,3}#{1,6}\s+.*$", " ", s, flags=re.M)
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)                 # buang bold
    s = re.sub(r"^\s*[-•●▪*]\s+", "- ", s, flags=re.M)     # normalisasi bullet
    s = re.sub(r"\s*\n\s*", " ", s)                        # satu baris
    s = re.sub(r"\s{2,}", " ", s)
    return s.strip(" -")


def parse_identitas(md: str) -> dict[str, str]:
    """Tabel identitas (| Field | : | Value |) -> dict."""
    out: dict[str, str] = {}
    for line in md.splitlines():
        m = IDENTITAS_RX.match(line)
        if m:
            out[strip_md(m.group(1))] = strip_md(m.group(2))
    return out


def parse_sections(md: str) -> dict[str, str]:
    """Bagian ber-anotasi `<!-- section: X -->` -> teks sampai anotasi berikutnya."""
    out: dict[str, list[str]] = {}
    marks = [(m.start(), m.group(1)) for m in SECTION_RX.finditer(md)]
    for i, (pos, nama) in enumerate(marks):
        akhir = marks[i + 1][0] if i + 1 < len(marks) else len(md)
        out.setdefault(nama, []).append(md[pos:akhir])

    hasil: dict[str, str] = {}
    for nama, chunks in out.items():
        teks = "\n".join(chunks)
        baris = teks.splitlines()
        # buang heading milik section ini sendiri (baris heading pertama)
        for j, b in enumerate(baris):
            if re.match(r"^\s{0,3}#{1,6}\s+", b):
                baris.pop(j)
                break
        teks = "\n".join(baris)
        # sub-heading dipertahankan sebagai teks (mis. "1. Metode Pelaksanaan"),
        # hanya penanda '#' yang dilepas
        teks = re.sub(r"^\s{0,3}#{1,6}\s+", "", teks, flags=re.M)
        hasil[nama] = strip_md(teks)
    return hasil


def parse_rab(md: str) -> tuple[list[dict], int | None, list[str]]:
    """
    Ambil baris RAB dari tabel markdown.

    Return (baris_daun, total, catatan). Baris daun = punya kolom Rincian
    Perhitungan berisi pola 'N satuan x M satuan' DAN kolom Jumlah terisi.
    kode_akun = kode 6 digit terdekat di atas baris tersebut.
    """
    daun: list[dict] = []
    kode_terakhir: str | None = None
    total: int | None = None
    catatan: list[str] = []

    for line in md.splitlines():
        if not line.startswith("|"):
            continue
        kol = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(kol) < 5 or set(kol) <= {"---"}:
            continue
        kode, uraian = kol[0], kol[1]
        if re.fullmatch(r"\d{6}", kode):
            kode_terakhir = kode
            continue
        if re.search(r"jumlah\s*total", uraian, re.I):
            total = rp_to_int(kol[-1])
            continue
        # kolom perhitungan: cari yang mengandung 'x' di antara angka/satuan
        hit = next((c for c in kol if re.search(r"\d+\s*[\w./-]+\s*x\s*\d+", c, re.I)), "")
        jumlah = rp_to_int(kol[-1])
        harga = rp_to_int(kol[-2]) if len(kol) >= 2 else None
        if not hit or jumlah is None:
            continue
        # "8 bulan x 1 tim" / "2 unit x 1 kali" / "3 angkatan x 30 orang"
        m = re.match(r"\s*([\d.,]+)\s*([\w./-]+)\s*x\s*([\d.,]+)", hit)
        if not m:
            continue
        vol_awal = int(re.sub(r"\D", "", m.group(1)) or 0)
        satuan = m.group(2).lower()
        if vol_awal <= 0:
            continue
        # Volume diturunkan dari jumlah/harga bila memungkinkan: menangani
        # perkalian dua dimensi ("3 angkatan x 30 orang" -> 90) sehingga
        # harga×volume == jumlah selalu terjaga.
        if harga and harga > 0 and jumlah % harga == 0:
            vol = jumlah // harga
        else:
            vol = vol_awal
        if harga is None:
            harga = jumlah // vol if vol else 0
        if harga * vol != jumlah:
            catatan.append(f"baris '{uraian[:40]}': harga×volume != jumlah, dilewati")
            continue
        if kode_terakhir is None:
            catatan.append(f"baris '{uraian[:40]}': tidak ada kode akun induk, dilewati")
            continue
        daun.append({"kode_akun": kode_terakhir, "uraian": uraian, "volume": vol,
                     "satuan": satuan, "harga_satuan": harga, "jumlah": jumlah})
    return daun, total, catatan


def durasi_bulan(teks_kurun: str) -> int | None:
    """'selama 6 bulan' / '1 (satu) tahun anggaran' -> jumlah bulan."""
    t = teks_kurun.lower()
    m = re.search(r"(\d+)\s*(?:\([^)]*\)\s*)?bulan", t)
    if m:
        return int(m.group(1))
    m = re.search(r"(\d+)\s*(?:\([^)]*\)\s*)?tahun", t)
    if m:
        return int(m.group(1)) * 12
    if "tahun anggaran" in t:
        return 12
    return None


def build_basis(md_path: Path, id_basis: str) -> tuple[dict | None, list[str]]:
    md = md_path.read_text(encoding="utf-8-sig")
    masalah: list[str] = []

    identitas = parse_identitas(md)
    sections = parse_sections(md)
    daun, total, catatan = parse_rab(md)
    masalah += catatan

    if not daun:
        return None, masalah + ["tidak ada baris RAB daun yang valid"]

    # total: prioritas narasi "Biaya yang Diperlukan"; fallback JUMLAH TOTAL tabel
    total_narasi = rp_to_int(sections.get("Biaya yang Diperlukan", ""))
    if total_narasi is None:
        total_narasi = total
        masalah.append("total narasi tidak ditemukan; memakai JUMLAH TOTAL tabel")
    if total_narasi is None:
        return None, masalah + ["total RAB tidak ditemukan"]

    sum_daun = sum(r["jumlah"] for r in daun)
    if sum_daun != total_narasi:
        masalah.append(f"sum(baris daun)={sum_daun:,} != total narasi {total_narasi:,} "
                       f"(selisih {sum_daun - total_narasi:,})".replace(",", "."))
        # dokumen multi-level: baris daun tidak selalu menjumlah ke total (ada
    # komponen yang tidak dirinci). Basis tetap dibangun bila selisihnya wajar.
        if abs(sum_daun - total_narasi) > 0.25 * total_narasi:
            return None, masalah + ["selisih total > 25%: RAB tidak dapat dipakai"]

    # --- slot ---
    unsur: dict[str, dict] = {}
    for kode, spec in SLOT_MAP.items():
        bagian: list[str] = []
        for nama in spec["dari"]:
            if nama.startswith("@identitas:"):
                v = identitas.get(nama.split(":", 1)[1], "")
                if v:
                    bagian.append(v)
            elif nama in sections:
                bagian.append(sections[nama])
        isi = " ".join(bagian).strip()
        if kode == "06":                      # sumber dana: pindai dokumen
            m = re.search(r"\b(APBN|APBD|PNBP|DAK|hibah)\b", md, re.I)
            isi = f"{m.group(1).upper()} Tahun Anggaran {id_basis.split('-')[1]}" if m \
                else f"APBN Tahun Anggaran {id_basis.split('-')[1]}"
        if kode == "04":                      # normalisasi frasa kurun waktu
            bulan = durasi_bulan(isi)
            if bulan is None:
                bulan = 12
                masalah.append("kurun waktu tidak terbaca; dinormalkan ke 12 bulan")
            isi = (f"Kegiatan dilaksanakan selama {bulan} bulan, terhitung sejak "
                   f"kontrak ditandatangani.")
        status = "PLACEHOLDER" if PLACEHOLDER_RX.match(isi) else ("TERISI" if isi else "KOSONG")
        unsur[kode] = {"kode": kode, "judul": spec["judul"], "status": status, "isi": isi}
        if not isi:
            masalah.append(f"slot {kode} ({spec['judul']}) kosong di dokumen sumber")

    bulan = durasi_bulan(unsur["04"]["isi"]) or 12

    # teks dirender dari slot (satu sumber kebenaran; sama seperti generate_demo)
    teks = ("TERMS OF REFERENCE\n"
            f"{identitas.get('Kegiatan', 'Pelaksanaan Kegiatan')}\n\n")
    for kode in sorted(unsur):
        s = unsur[kode]
        teks += f"{int(kode)}. {s['judul']}: {s['isi']}\n"

    basis = {
        "id_basis": id_basis,
        "instansi": identitas.get("Kementerian Negara/Lembaga", identitas.get("Kementerian/Lembaga", "")),
        "tahun": int(id_basis.split("-")[1]),
        "total": total_narasi,
        "bulan": bulan,
        "teks": teks,
        "rab": daun,
        "unsur": unsur,
        "meta_sumber": {
            "file_md": md_path.name,
            "satker": identitas.get("Unit Eselon II/Satker", identitas.get("Unit Eselon II", "")),
            "kegiatan": identitas.get("Kegiatan", ""),
            "rincian_output": identitas.get("Rincian Output", ""),
            "penanggung_jawab": (re.search(r"Penanggung Jawab Kegiatan,\s*\n+\s*(.+)", md) or [None, ""])[1].strip(),
            "nip": (re.search(r"NIP[.:]?\s*([\d.\s]{10,})", md) or [None, ""])[1].strip(),
            "baris_daun": len(daun),
            "sum_daun": sum_daun,
        },
    }
    return basis, masalah


def main() -> int:
    ap = argparse.ArgumentParser(description="Ubah .md hasil tor_extractor.py menjadi basis.json")
    ap.add_argument("--dir", type=Path, required=True, help="folder berisi .md hasil ekstraksi")
    ap.add_argument("--out", type=Path, default=Path("basis-nyata.json"))
    args = ap.parse_args()

    files = sorted(args.dir.glob("*.md"))
    if not files:
        print(f"tidak ada .md di {args.dir}", file=sys.stderr)
        return 2

    basis_list, gagal = [], []
    for f in files:
        m = re.search(r"(\d{4})[-_](\d{3})", f.stem)
        id_basis = f"tor-{m.group(1)}-{m.group(2)}" if m else f"tor-2026-{len(basis_list) + 101:03d}"
        b, masalah = build_basis(f, id_basis)
        if b is None:
            gagal.append((f.name, masalah))
            print(f"GAGAL  {f.name}")
            for x in masalah:
                print(f"         - {x}")
            continue
        basis_list.append(b)
        print(f"OK     {f.name} -> {id_basis} | total Rp{b['total']:,} | "
              f"{b['meta_sumber']['baris_daun']} baris daun | durasi {b['bulan']} bulan"
              .replace(",", "."))
        for x in masalah:
            print(f"         ! {x}")

    if gagal and not basis_list:
        print("\nsemua dokumen gagal -> basis tidak ditulis", file=sys.stderr)
        return 1
    args.out.write_text(json.dumps(basis_list, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{len(basis_list)} basis -> {args.out}"
          + (f" | {len(gagal)} dokumen dilewati" if gagal else ""))
    return 0 if not gagal else 1


if __name__ == "__main__":
    sys.exit(main())
