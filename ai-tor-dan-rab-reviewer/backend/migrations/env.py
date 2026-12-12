"""
Alembic environment configuration.

Mengimpor semua ORM models agar autogenerate dapat mendeteksi skema lengkap,
dan menggunakan DATABASE_URL dari app.core.config.settings.
"""

import sys
import os
from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool

from alembic import context

# ---------------------------------------------------------------------------
# Tambahkan root direktori backend ke sys.path agar import app.* berfungsi
# tanpa perlu menginstal paket secara lokal.
# ---------------------------------------------------------------------------
# Direktori migrations/ berada satu level di bawah backend/
# Jadi parent-nya (backend/) adalah yang perlu ditambahkan.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ---------------------------------------------------------------------------
# Import konfigurasi aplikasi dan Base
# ---------------------------------------------------------------------------
from app.core.config import settings  # noqa: E402
from app.core.database import Base  # noqa: E402

# ---------------------------------------------------------------------------
# Import semua models agar metadata Base mengetahui semua tabel.
# app/models/__init__.py sudah mengimpor seluruh model dengan urutan dependency FK
# yang benar; cukup impor package-nya agar daftar model hanya dijaga di satu tempat.
# ---------------------------------------------------------------------------
import app.models  # noqa: F401, E402

# ---------------------------------------------------------------------------
# Alembic Config object — memberikan akses ke nilai di alembic.ini
# ---------------------------------------------------------------------------
config = context.config

# Interpretasi file konfigurasi logging jika ada
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Target metadata untuk autogenerate — Base dari semua models
target_metadata = Base.metadata

# ---------------------------------------------------------------------------
# Override sqlalchemy.url dengan DATABASE_URL dari settings aplikasi.
# Ini memastikan Alembic selalu menggunakan koneksi yang sama dengan aplikasi,
# terlepas dari nilai default di alembic.ini.
# ---------------------------------------------------------------------------
config.set_main_option("sqlalchemy.url", settings.DATABASE_URL)


def run_migrations_offline() -> None:
    """
    Jalankan migrations dalam mode 'offline'.

    Mode ini menghasilkan SQL script tanpa memerlukan koneksi database aktif.
    Berguna untuk review perubahan DDL atau deployment ke lingkungan terisolasi.
    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        # Render enum sebagai CREATE TYPE terpisah di PostgreSQL
        render_as_batch=False,
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """
    Jalankan migrations dalam mode 'online'.

    Membuat koneksi database nyata dan menjalankan DDL secara langsung.
    Mode default saat menjalankan `alembic upgrade head`.
    """
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,  # Gunakan NullPool agar koneksi tidak di-pool saat migration
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,  # Deteksi perubahan tipe kolom
            compare_server_default=True,  # Deteksi perubahan server_default
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
