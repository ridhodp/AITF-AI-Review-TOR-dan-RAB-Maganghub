"""Hapus kolom prioritas dari Master RO (tidak dipakai).

Snapshot hierarki di pengajuan lama masih memuat kunci ``priority``; kunci itu tidak dibaca lagi.

Revision ID: 0015_drop_master_ro_priority
Revises: 0014_reference_needs_reingest
Create Date: 2026-11-25
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0015_drop_master_ro_priority"
down_revision: Union[str, Sequence[str], None] = "0014_reference_needs_reingest"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_column("master_ro_rows", "priority")


def downgrade() -> None:
    op.add_column("master_ro_rows", sa.Column(
        "priority", sa.String(length=100), nullable=False, server_default="Bukan Prioritas Nasional",
    ))
    op.alter_column("master_ro_rows", "priority", server_default=None)
