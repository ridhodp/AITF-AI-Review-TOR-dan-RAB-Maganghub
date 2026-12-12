"""Isi 3 baris Master RO contoh untuk development dan demo.

Bukan data RENJA asli: setiap nama diberi penanda "(contoh)". Dua unit sengaja
memakai kode Eselon II yang sama (``12``) di bawah Eselon I yang berbeda, seperti
di RENJA 2026, agar penyaringan per pasangan unit bisa dicoba.

Unit kerja dan satuan kerja contoh ikut ditambahkan ke daftar unit bila belum ada.
Aman dijalankan berulang: baris yang sudah ada (kombinasi sama) dilewati.

Contoh:
    docker compose exec api python scripts/seed_master_ro_dummy.py
    docker compose exec api python scripts/seed_master_ro_dummy.py --fiscal-year 2027 --hidden

Setelah itu Super Admin bisa membuat akun Satker dengan unit:
    Eselon I 01 / Eselon II 12  (Sekretariat Dewan Pers)        — 2 RO
    Eselon I 11 / Eselon II 12  (Direktorat Pos dan Penyiaran)  — 1 RO
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.database import SessionLocal  # noqa: E402
from app.models.master_ro import MasterRORow  # noqa: E402
from app.models.unit import UnitEselon1, UnitEselon2  # noqa: E402

PROGRAM = ("059.GH", "Program Komunikasi Publik dan Media (contoh)")
DEWAN_PERS = ("01", "Sekretariat Jenderal (contoh)", "12", "Sekretariat Dewan Pers (contoh)")
POS_PENYIARAN = ("11", "Ditjen Ekosistem Digital (contoh)", "12", "Direktorat Pos dan Penyiaran (contoh)")

# (unit, kegiatan, KRO, RO)
ROWS = [
    (DEWAN_PERS, ("4511", "Pengelolaan Komunikasi Publik (contoh)"), ("PBM", "Publikasi dan Media (contoh)"),
     ("001", "Konferensi Pers Bulanan (contoh)")),
    (DEWAN_PERS, ("4511", "Pengelolaan Komunikasi Publik (contoh)"), ("PBM", "Publikasi dan Media (contoh)"),
     ("002", "Siaran Pers Digital (contoh)")),
    (POS_PENYIARAN, ("4520", "Penyelenggaraan Pos dan Penyiaran (contoh)"), ("QDC", "Layanan Penyiaran (contoh)"),
     ("001", "Pengawasan Isi Siaran (contoh)")),
]


def current_fiscal_year() -> int:
    return datetime.now(ZoneInfo("Asia/Jakarta")).year


def seed_units(db: Session) -> None:
    """Baris Master RO hanya boleh memakai unit yang ada di daftar satuan kerja."""
    for e1, e1_name, e2, e2_name in (DEWAN_PERS, POS_PENYIARAN):
        parent = db.scalar(select(UnitEselon1).where(UnitEselon1.code == e1))
        if parent is None:
            parent = UnitEselon1(code=e1, name=e1_name)
            db.add(parent)
            db.flush()
        if db.scalar(select(UnitEselon2.id).where(UnitEselon2.eselon1_id == parent.id, UnitEselon2.code == e2)) is None:
            db.add(UnitEselon2(eselon1_id=parent.id, code=e2, name=e2_name))
    db.flush()


def seed(db: Session, fiscal_year: int, active: bool) -> tuple[int, int]:
    """Masukkan baris contoh yang belum ada. Kembalikan (dimasukkan, dilewati)."""
    seed_units(db)
    inserted = skipped = 0
    for (e1, e1_name, e2, e2_name), activity, kro, ro in ROWS:
        exists = db.scalar(select(MasterRORow.id).where(
            MasterRORow.fiscal_year == fiscal_year,
            MasterRORow.program_code == PROGRAM[0], MasterRORow.activity_code == activity[0],
            MasterRORow.kro_code == kro[0], MasterRORow.ro_code == ro[0],
            MasterRORow.unit_eselon1_code == e1, MasterRORow.unit_eselon2_code == e2,
        ))
        if exists is not None:
            skipped += 1
            continue
        db.add(MasterRORow(
            fiscal_year=fiscal_year, is_active=active,
            program_code=PROGRAM[0], program_name=PROGRAM[1],
            activity_code=activity[0], activity_name=activity[1],
            kro_code=kro[0], kro_name=kro[1], ro_code=ro[0], ro_name=ro[1],
            unit_eselon1_code=e1, unit_eselon1_name=e1_name, unit_eselon2_code=e2, unit_eselon2_name=e2_name,
        ))
        inserted += 1
    db.commit()
    return inserted, skipped


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Isi 3 baris Master RO contoh (development/demo).")
    parser.add_argument("--fiscal-year", type=int, default=current_fiscal_year(), help="Tahun anggaran (bawaan: tahun ini)")
    parser.add_argument("--hidden", action="store_true", help="Simpan tersembunyi, untuk mencoba alur 'terbitkan tahun'")
    args = parser.parse_args(argv)

    db = SessionLocal()
    try:
        inserted, skipped = seed(db, args.fiscal_year, active=not args.hidden)
    finally:
        db.close()
    status = "tersembunyi" if args.hidden else "aktif"
    print(f"Master RO contoh {args.fiscal_year}: {inserted} baris dimasukkan ({status}), {skipped} sudah ada.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
