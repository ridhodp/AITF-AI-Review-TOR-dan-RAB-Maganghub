"""Daftar unit kerja (Eselon I) dan satuan kerja (Eselon II); akun tanpa nama dan email.

Keputusan 20 Nov 2026:

- Unit dikelola ROCAN di tabel ``unit_eselon1`` dan ``unit_eselon2``. Akun Satker
  dan baris Master RO memilih unit dari daftar ini dan menyimpan salinan kode dan
  namanya. Tabel diisi dari pasangan unit yang sudah ada di Master RO dan di akun,
  dan nama salinan diseragamkan dengan nama di daftar.
- Form akun hanya berisi username, kata sandi, peran, dan unit; kolom ``users.nama``
  dan ``users.email`` dihapus. Data keduanya tidak bisa dikembalikan oleh downgrade:
  ``nama`` diisi ulang dengan username, ``email`` kosong.

Revision ID: 0008_unit_kerja
Revises: 0007_categories
Create Date: 2026-11-20
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0008_unit_kerja"
down_revision: Union[str, Sequence[str], None] = "0007_categories"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Pasangan unit yang sudah dipakai: baris Master RO dan akun (akun non-Satker tidak punya unit).
_PAIRS = """
    SELECT unit_eselon1_code AS e1, unit_eselon1_name AS e1_name, unit_eselon2_code AS e2, unit_eselon2_name AS e2_name
    FROM master_ro_rows
    UNION ALL
    SELECT unit_eselon1_code, unit_eselon1_name, unit_eselon2_code, unit_eselon2_name
    FROM users WHERE unit_eselon1_code IS NOT NULL AND unit_eselon2_code IS NOT NULL
"""


def upgrade() -> None:
    op.create_table(
        "unit_eselon1",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )
    op.create_table(
        "unit_eselon2",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("eselon1_id", sa.UUID(), nullable=False),
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.ForeignKeyConstraint(["eselon1_id"], ["unit_eselon1.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("eselon1_id", "code", name="uq_unit_eselon2_eselon1_code"),
    )

    # Satu kode satu unit; bila namanya berbeda antarbaris, dipakai nama terkecil secara
    # alfabet (sama dengan dropdown lama). Nama kosong diganti kodenya.
    op.execute(f"""
        INSERT INTO unit_eselon1 (id, code, name)
        SELECT gen_random_uuid(), e1, COALESCE(MIN(e1_name), e1) FROM ({_PAIRS}) AS pairs GROUP BY e1
    """)
    op.execute(f"""
        INSERT INTO unit_eselon2 (id, eselon1_id, code, name)
        SELECT gen_random_uuid(), u1.id, pairs.e2, COALESCE(MIN(pairs.e2_name), pairs.e2)
        FROM ({_PAIRS}) AS pairs JOIN unit_eselon1 AS u1 ON u1.code = pairs.e1
        GROUP BY u1.id, pairs.e2
    """)
    for table in ("master_ro_rows", "users"):
        op.execute(f"""
            UPDATE {table} AS t SET unit_eselon1_name = u1.name, unit_eselon2_name = u2.name
            FROM unit_eselon1 AS u1 JOIN unit_eselon2 AS u2 ON u2.eselon1_id = u1.id
            WHERE t.unit_eselon1_code = u1.code AND t.unit_eselon2_code = u2.code
        """)

    op.drop_column("users", "nama")
    op.drop_column("users", "email")


def downgrade() -> None:
    op.add_column("users", sa.Column("email", sa.String(length=255), nullable=True))
    op.add_column("users", sa.Column("nama", sa.String(length=255), nullable=True))
    op.execute("UPDATE users SET nama = username")
    op.alter_column("users", "nama", nullable=False)
    op.drop_table("unit_eselon2")
    op.drop_table("unit_eselon1")
