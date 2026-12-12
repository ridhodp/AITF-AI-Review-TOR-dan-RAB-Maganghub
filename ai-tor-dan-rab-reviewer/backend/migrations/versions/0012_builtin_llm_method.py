"""Izinkan method ``llm`` pada pemeriksaan bawaan (butir TOR I.M-I.R dinilai LLM Tim A).

Revision ID: 0012_builtin_llm_method
Revises: 0011_dynamic_categories
Create Date: 2026-11-23
"""
from alembic import op

revision = "0012_builtin_llm_method"
down_revision = "0011_dynamic_categories"
branch_labels = None
depends_on = None

TABLE = "checklist_builtin_items"
NAME = "ck_checklist_builtin_items_method"


def upgrade() -> None:
    op.drop_constraint(NAME, TABLE, type_="check")
    op.create_check_constraint(NAME, TABLE, "method IN ('rule', 'lookup', 'llm')")


def downgrade() -> None:
    # Baris ber-method llm harus dihapus lebih dulu agar batasan lama bisa dipasang kembali.
    op.execute(f"DELETE FROM {TABLE} WHERE method = 'llm'")
    op.drop_constraint(NAME, TABLE, type_="check")
    op.create_check_constraint(NAME, TABLE, "method IN ('rule', 'lookup')")
