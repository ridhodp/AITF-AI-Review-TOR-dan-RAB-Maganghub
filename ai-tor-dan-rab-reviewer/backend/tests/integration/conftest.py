"""Fixture test integrasi: PostgreSQL sungguhan di database terpisah.

Test di folder ini memakai database ``<nama_db>_test`` di server yang sama dengan
``settings.DATABASE_URL``. Database kerja tidak pernah disentuh, karena test database
dibuat ulang dari nol lewat ``alembic upgrade head`` lalu di-drop setelah selesai.

Kalau PostgreSQL tidak bisa dihubungi, semua test integrasi di-skip, bukan gagal.
Jalankan hanya test cepat dengan ``pytest -m "not integration"``.
"""
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.config import settings

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"


def pytest_configure(config):
    config.addinivalue_line("markers", "integration: butuh PostgreSQL sungguhan (di-skip jika tidak tersedia)")


def _alembic_config() -> Config:
    # Tanpa alembic.ini, sehingga env.py tidak memanggil fileConfig(), yang akan
    # mematikan logger aplikasi untuk test lain di sesi yang sama.
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    return cfg


@pytest.fixture(scope="session")
def pg_engine():
    """Engine ke database test yang skemanya dibangun oleh migration (bukan create_all)."""
    work_url = make_url(settings.DATABASE_URL)
    test_db = f"{work_url.database}_test"
    test_url = work_url.set(database=test_db)
    admin = create_engine(work_url.set(database="postgres"), isolation_level="AUTOCOMMIT")

    try:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{test_db}" WITH (FORCE)'))
            conn.execute(text(f'CREATE DATABASE "{test_db}"'))
    except OperationalError as exc:
        admin.dispose()
        pytest.skip(f"PostgreSQL tidak tersedia: {exc.orig.__class__.__name__}")

    # env.py membaca settings.DATABASE_URL, jadi arahkan sementara ke database test.
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(settings, "DATABASE_URL", test_url.render_as_string(hide_password=False))
        command.upgrade(_alembic_config(), "head")

    engine = create_engine(test_url)
    try:
        yield engine
    finally:
        engine.dispose()
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{test_db}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture
def db_session(pg_engine):
    """Session yang semua perubahannya dibatalkan di akhir test.

    ``commit()`` di kode aplikasi hanya melepas SAVEPOINT; transaksi luar tetap
    di-rollback, sehingga setiap test mulai dari database yang bersih.
    """
    connection = pg_engine.connect()
    outer = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outer.rollback()
        connection.close()
