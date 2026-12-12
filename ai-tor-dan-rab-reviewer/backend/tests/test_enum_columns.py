"""Setiap kolom enum harus menyimpan VALUE member Python, sama dengan label di migration.

Tanpa ``values_callable``, SQLAlchemy mengirim NAME (``'SUPER_ADMIN'``) sehingga
PostgreSQL menolak: ``invalid input value for enum user_role_enum``. Test unit lain
memakai DB palsu, jadi kesalahan ini hanya terlihat lewat metadata seperti di sini.
"""
import enum

import pytest
from sqlalchemy import Enum

import app.models  # noqa: F401  (mendaftarkan semua model ke metadata)
from app.core.database import Base

ENUM_COLUMNS = [
    (f"{table.name}.{column.name}", column.type)
    for table in Base.metadata.sorted_tables
    for column in table.columns
    if isinstance(column.type, Enum) and column.type.enum_class is not None
]


def test_models_have_enum_columns():
    # 10 sejak migration 0010 menghapus enum kurasi dan 0011 mengganti enum kategori dengan FK ke categories.
    assert len(ENUM_COLUMNS) >= 10


@pytest.mark.parametrize("label, enum_type", ENUM_COLUMNS, ids=[label for label, _ in ENUM_COLUMNS])
def test_enum_column_stores_member_values(label, enum_type):
    enum_cls: type[enum.Enum] = enum_type.enum_class
    assert enum_type.enums == [member.value for member in enum_cls], (
        f"{label}: tambahkan values_callable=enum_values pada Enum({enum_cls.__name__}, ...)"
    )
