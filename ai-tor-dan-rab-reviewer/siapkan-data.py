"""Isi data awal Jeli: akun superadmin, rocan1, dan satker1, Master RO contoh, serta checklist bawaan.

Dijalankan di dalam container api lewat siapkan-data.ps1 / siapkan-data.sh (bukan langsung di laptop).
Aman dijalankan ulang: data yang sudah ada dilewati, password akun yang sudah ada tidak diubah.
Hanya memakai skrip dan model bawaan backend; tidak ada dokumen TOR/RAB atau data pribadi.
"""
import os
import secrets
import subprocess
import sys

sys.path.insert(0, "/app")

from sqlalchemy import func  # noqa: E402

from app.core.database import SessionLocal  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.models.user import User, UserRole  # noqa: E402
from app.schemas.user import UserCreate  # noqa: E402

# Unit Satker contoh = unit yang dibuat seed_master_ro_dummy.py (Sekretariat Jenderal / Sekretariat Dewan Pers).
SATKER_UNIT = {
    "unit_eselon1_code": "01", "unit_eselon1_name": "Sekretariat Jenderal (contoh)",
    "unit_eselon2_code": "12", "unit_eselon2_name": "Sekretariat Dewan Pers (contoh)",
}
ACCOUNTS = [
    ("superadmin", UserRole.SUPER_ADMIN, {}),
    ("rocan1", UserRole.ROCAN, {}),
    ("satker1", UserRole.SATKER, SATKER_UNIT),
]


def run(*args: str) -> None:
    print(f"\n$ python {' '.join(args)}", flush=True)
    result = subprocess.run([sys.executable, *args], cwd="/app")
    if result.returncode != 0:
        sys.exit(f"Gagal menjalankan {args[0]}")


def create_accounts() -> list[tuple[str, str, str]]:
    """Buat akun yang belum ada; kembalikan (username, peran, password) akun yang baru dibuat."""
    created = []
    db = SessionLocal()
    try:
        for username, role, units in ACCOUNTS:
            if db.query(User).filter(func.lower(User.username) == username).first() is not None:
                print(f"Akun {username} sudah ada; dilewati.")
                continue
            password = secrets.token_urlsafe(12)
            UserCreate(username=username, password=password, role=role, **units)  # validasi seperti API
            db.add(User(username=username, hashed_password=hash_password(password), role=role, is_active=True, **units))
            db.commit()
            created.append((username, role.value, password))
            print(f"Akun {username} ({role.value}) dibuat.")
    finally:
        db.close()
    return created


def main() -> None:
    run("scripts/seed_master_ro_dummy.py")      # unit eselon + 3 Master RO contoh (dilewati bila sudah ada)
    created = create_accounts()
    run("scripts/import_checklist.py", "--username", "rocan1")  # checklist bawaan + isi kategori RO

    print("\n=== AKUN_AWAL ===")
    if created:
        for username, role, password in created:
            print(f"{username:<12} {role:<12} {password}")
        print("Simpan password ini; tidak ditampilkan lagi. Ganti di http://localhost:5173/kata-sandi.")
    else:
        print("Tidak ada akun baru (semua sudah ada).")


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUNBUFFERED", "1")
    main()
