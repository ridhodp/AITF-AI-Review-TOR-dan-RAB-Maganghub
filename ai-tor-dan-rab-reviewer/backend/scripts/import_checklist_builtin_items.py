"""Impor daftar item checklist bawaan Tim 1 (Lapis A dan tabel acuan) ke database.

Item bawaan adalah pemeriksaan yang aturannya tertanam di modul Tim 1, jadi ROCAN
tidak bisa membuatnya sendiri; di setiap versi checklist ROCAN hanya bisa
mengaktifkan atau menonaktifkannya. Versi checklist yang dibuat **setelah** impor
memuat daftar ini; versi lama tidak berubah.

Berkas masukan berupa array JSON, satu objek per item, dalam urutan tampil:

    [
      {
        "display_code": "I.F.1",              // wajib, unik; dicocokkan dengan item_code hasil Lapis A
        "section": "I. Format TOR",           // wajib
        "inspection_type": "format_completeness",   // format_completeness | reference_table
        "method": "rule",                     // rule (Lapis A) | lookup (tabel acuan)
        "applies_to": "tor",                  // tor | rab | tor_rab (dokumen yang diperiksa)
        "criterion": "TOR memuat latar belakang",   // wajib
        "instructions": null, "pass_criteria": null, "source": null,   // opsional
        "evidence_requirements": {}           // opsional
      }
    ]

Aturan impor (aman dijalankan berulang):
- Item dicocokkan lewat ``display_code``. Item yang sudah ada diperbarui dan ``id``-nya
  tetap, sehingga ``item_id`` di versi checklist stabil.
- Item di database yang tidak ada di berkas dinonaktifkan (tidak dihapus), agar versi
  lama yang menyalinnya tetap utuh. Item itu aktif lagi bila muncul kembali di berkas.
- Berkas yang tidak valid ditolak seluruhnya; tidak ada yang tersimpan.

Contoh:
    docker compose exec api python scripts/import_checklist_builtin_items.py /data/checklist-tim1.json
    docker compose exec api python scripts/import_checklist_builtin_items.py berkas.json --dry-run
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.database import SessionLocal  # noqa: E402
from app.services.checklist_builtin_service import InvalidFile, import_items, parse  # noqa: E402,F401


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Impor item checklist bawaan Tim 1 dari berkas JSON.")
    parser.add_argument("path", type=Path, help="Berkas JSON berisi array item")
    parser.add_argument("--dry-run", action="store_true", help="Tampilkan ringkasan tanpa menyimpan")
    args = parser.parse_args(argv)

    try:
        items = parse(json.loads(args.path.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError, InvalidFile) as exc:
        print(f"Gagal: {exc}", file=sys.stderr)
        return 1

    db = SessionLocal()
    try:
        summary = import_items(db, items, dry_run=args.dry_run)
    finally:
        db.close()
    prefix = "Uji coba (tidak disimpan)" if args.dry_run else "Selesai"
    print(f"{prefix}: {len(items)} item bawaan Tim 1 — {summary}.")
    if not args.dry_run:
        print("Berlaku untuk versi checklist yang dibuat setelah ini; versi yang sudah ada tidak berubah.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
