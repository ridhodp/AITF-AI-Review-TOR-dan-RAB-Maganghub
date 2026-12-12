"""Item checklist bawaan Tim 1 yang hanya bisa diaktifkan/dinonaktifkan ROCAN.

Keputusan 20 Nov 2026: pemeriksaan berbasis aturan (Lapis A) dan tabel acuan
(BAS/SBM) tertanam di modul Tim 1, jadi ROCAN tidak bisa membuatnya sendiri.
Daftarnya disimpan di tabel ini (diisi lewat skrip impor) dan disalin ke setiap
versi checklist baru; item buatan ROCAN hanya boleh diperiksa AI.

Revision ID: 0005_checklist_builtin_items
Revises: 0004_username_login
Create Date: 2026-11-20
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0005_checklist_builtin_items"
down_revision: Union[str, Sequence[str], None] = "0004_username_login"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "checklist_builtin_items",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("display_code", sa.String(100), nullable=False),
        sa.Column("section", sa.String(255), nullable=False),
        sa.Column("inspection_type", sa.String(30), nullable=False),
        sa.Column("method", sa.String(20), nullable=False),
        sa.Column("criterion", sa.Text(), nullable=False),
        sa.Column("instructions", sa.Text(), nullable=True),
        sa.Column("pass_criteria", sa.Text(), nullable=True),
        sa.Column("source", sa.Text(), nullable=True),
        sa.Column("evidence_requirements", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("display_code", name="uq_checklist_builtin_items_display_code"),
        sa.CheckConstraint(
            "inspection_type IN ('format_completeness', 'reference_table')",
            name="ck_checklist_builtin_items_inspection_type",
        ),
        sa.CheckConstraint("method IN ('rule', 'lookup')", name="ck_checklist_builtin_items_method"),
    )


def downgrade() -> None:
    op.drop_table("checklist_builtin_items")
