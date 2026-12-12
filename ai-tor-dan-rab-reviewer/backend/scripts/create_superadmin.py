"""
Buat akun super admin pertama (bootstrap) langsung ke database.

Akun berikutnya sebaiknya dibuat lewat API ``POST /api/v1/users`` oleh super admin
yang sudah ada. Skrip ini menolak berjalan bila sudah ada super admin, kecuali
diberi ``--allow-additional``.

Password TIDAK diberikan sebagai argumen (akan tersimpan di riwayat shell):
- interaktif: diminta lewat prompt tersembunyi;
- non-interaktif (deploy/CI): isi env ``SUPERADMIN_PASSWORD``.

Usage (dari root repo, memakai kode lokal):
    docker compose run --rm --no-deps -v "$PWD/backend:/app" api \\
        python scripts/create_superadmin.py --username superadmin
"""
from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path

# Tambahkan backend/ ke sys.path agar import app.* bisa berjalan
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pydantic import ValidationError  # noqa: E402
from sqlalchemy import func  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.database import SessionLocal  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.models.user import User, UserRole  # noqa: E402
from app.schemas.user import UserCreate  # noqa: E402

PASSWORD_ENV = "SUPERADMIN_PASSWORD"


class SuperAdminError(Exception):
    """Kegagalan yang aman ditampilkan ke operator (tanpa data sensitif)."""


def read_password() -> str:
    """Ambil password dari env, atau minta lewat prompt tersembunyi (dua kali)."""
    from_env = os.environ.get(PASSWORD_ENV)
    if from_env:
        return from_env
    if not sys.stdin.isatty():
        raise SuperAdminError(
            f"Tidak ada terminal untuk mengetik password. Jalankan tanpa -T, atau isi env {PASSWORD_ENV}."
        )
    first = getpass.getpass("Password (min. 8 karakter): ")
    second = getpass.getpass("Ulangi password: ")
    if first != second:
        raise SuperAdminError("Password tidak sama.")
    return first


def create_superadmin(
    db: Session,
    *,
    username: str,
    password: str,
    allow_additional: bool = False,
) -> User:
    """Validasi seperti API (UserCreate), lalu simpan super admin baru."""
    payload = UserCreate(username=username, password=password, role=UserRole.SUPER_ADMIN)

    if not allow_additional and db.query(User).filter(User.role == UserRole.SUPER_ADMIN).first() is not None:
        raise SuperAdminError(
            "Sudah ada super admin. Buat akun lewat API, atau pakai --allow-additional bila memang perlu."
        )
    if db.query(User).filter(func.lower(User.username) == payload.username.lower()).first() is not None:
        raise SuperAdminError(f"Username {payload.username} sudah dipakai.")

    user = User(
        username=payload.username,
        hashed_password=hash_password(payload.password),
        role=UserRole.SUPER_ADMIN,
        is_active=True,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise SuperAdminError(f"Username {payload.username} sudah dipakai.") from exc
    db.refresh(user)
    return user


def _format_validation_error(exc: ValidationError) -> str:
    # Jangan pakai str(exc): pesan bawaan Pydantic ikut mencetak input_value (termasuk password).
    return "\n".join(f"- {'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Buat akun super admin pertama.")
    parser.add_argument("--username", required=True, help="Username login: huruf dan angka, 3–30 karakter")
    parser.add_argument(
        "--allow-additional",
        action="store_true",
        help="Izinkan membuat super admin walaupun sudah ada super admin lain",
    )
    args = parser.parse_args(argv)

    try:
        password = read_password()
    except SuperAdminError as exc:
        print(f"Gagal: {exc}", file=sys.stderr)
        return 1

    db = SessionLocal()
    try:
        user = create_superadmin(
            db,
            username=args.username,
            password=password,
            allow_additional=args.allow_additional,
        )
    except ValidationError as exc:
        print(f"Gagal: input tidak valid\n{_format_validation_error(exc)}", file=sys.stderr)
        return 1
    except SuperAdminError as exc:
        print(f"Gagal: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()

    print(f"Super admin dibuat: username={user.username} id={user.id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
