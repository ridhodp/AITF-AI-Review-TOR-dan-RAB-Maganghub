"""Skema hasil migration harus sama dengan model SQLAlchemy.

Test berbasis fake tidak bisa menangkap selisih ini. Contohnya bug enum NAME vs
VALUE yang lolos sampai skrip create_superadmin dijalankan ke database sungguhan.
"""
import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Enum, text

import app.models  # noqa: F401  (mendaftarkan semua tabel ke Base.metadata)
from app.core.database import Base

pytestmark = pytest.mark.integration


def _flatten(diff):
    # compare_metadata mengelompokkan perubahan kolom dalam list; ratakan dulu.
    for item in diff:
        yield from (item if isinstance(item, list) else [item])


def test_migrated_schema_has_no_diff_against_models(pg_engine):
    with pg_engine.connect() as conn:
        context = MigrationContext.configure(conn, opts={"compare_type": True})
        diff = compare_metadata(context, Base.metadata)

    # Komentar kolom hanya dokumentasi di model (migration 0001 tidak menulisnya)
    # dan tidak memengaruhi perilaku database.
    relevant = [d for d in _flatten(diff) if d[0] != "modify_comment"]
    assert relevant == [], "Model dan migration tidak sinkron:\n" + "\n".join(map(str, relevant))


def _enum_columns():
    for table in Base.metadata.sorted_tables:
        for column in table.columns:
            if isinstance(column.type, Enum):
                yield pytest.param(column, id=f"{table.name}.{column.name}")


@pytest.mark.parametrize("column", _enum_columns())
def test_enum_labels_in_database_match_model(pg_engine, column):
    # compare_metadata tidak membandingkan isi label enum, jadi dicek terpisah.
    with pg_engine.connect() as conn:
        labels = conn.execute(
            text(
                "SELECT e.enumlabel FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid "
                "WHERE t.typname = :name ORDER BY e.enumsortorder"
            ),
            {"name": column.type.name},
        ).scalars().all()

    assert labels, f"Tipe enum {column.type.name} tidak ada di database"
    assert set(labels) == set(column.type.enums)
