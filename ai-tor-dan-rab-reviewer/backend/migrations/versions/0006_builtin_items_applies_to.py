"""Pemeriksaan bawaan mencatat dokumen yang diperiksanya (TOR, RAB, atau keduanya).

Halaman checklist berbentuk tabel menampilkan kolom "Berlaku Untuk" untuk semua item.
Untuk item bawaan nilainya tidak bisa diturunkan dari jenisnya (format TOR dan format
RAB sama-sama ``format_completeness``), jadi disimpan di tabel dan diisi skrip impor.

Revision ID: 0006_builtin_items_applies_to
Revises: 0005_checklist_builtin_items
Create Date: 2026-11-20
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0006_builtin_items_applies_to"
down_revision: Union[str, Sequence[str], None] = "0005_checklist_builtin_items"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "checklist_builtin_items",
        sa.Column("applies_to", sa.String(10), server_default="tor_rab", nullable=False),
    )
    op.create_check_constraint(
        "ck_checklist_builtin_items_applies_to", "checklist_builtin_items", "applies_to IN ('tor', 'rab', 'tor_rab')"
    )


def downgrade() -> None:
    op.drop_constraint("ck_checklist_builtin_items_applies_to", "checklist_builtin_items", type_="check")
    op.drop_column("checklist_builtin_items", "applies_to")
