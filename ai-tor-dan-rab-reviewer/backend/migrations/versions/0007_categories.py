"""Kategori RO K1–K4 dikelola ROCAN (halaman Kategori).

Kodenya tetap K1–K4 (enum ``proposal_category_enum`` tidak berubah, PRD K-20). Nama awal
diambil dari PRD §13.3; deskripsi dan kriteria Screening 2 diisi skrip ``scripts/import_checklist.py``
(isi checklist klien) atau lewat halaman Kategori, bukan oleh migration.
K4 adalah kategori cadangan sehingga selalu aktif.

Revision ID: 0007_categories
Revises: 0006_builtin_items_applies_to
Create Date: 2026-11-20
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0007_categories"
down_revision: Union[str, Sequence[str], None] = "0006_builtin_items_applies_to"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NAMES = {
    "K1": "RO Wajib",
    "K2": "RO Prioritas Strategis",
    "K3": "RO Strategis/Diskresioner",
    "K4": "RO Non-Strategis",
}


def upgrade() -> None:
    table = op.create_table(
        "categories",
        sa.Column("code", sa.String(2), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("criteria", postgresql.JSONB(), server_default="[]", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("code"),
        sa.CheckConstraint("code IN ('K1', 'K2', 'K3', 'K4')", name="ck_categories_code"),
        sa.CheckConstraint("code <> 'K4' OR is_active", name="ck_categories_k4_active"),
    )
    op.bulk_insert(table, [{"code": code, "name": name} for code, name in NAMES.items()])


def downgrade() -> None:
    op.drop_table("categories")
