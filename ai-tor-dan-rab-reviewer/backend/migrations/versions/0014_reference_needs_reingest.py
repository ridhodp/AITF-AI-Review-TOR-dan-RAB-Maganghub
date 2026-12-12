"""Tandai dokumen acuan yang judul atau tahunnya diubah setelah di-embed.

Judul dan tahun ikut tertulis di teks yang di-embed, jadi vektornya baru benar lagi setelah
ingest ulang. Tombol Proses ulang untuk dokumen aktif hanya muncul bila tanda ini menyala.

Revision ID: 0014_reference_needs_reingest
Revises: 0013_verified_without_ai
Create Date: 2026-11-24
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0014_reference_needs_reingest"
down_revision: Union[str, Sequence[str], None] = "0013_verified_without_ai"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("reference_documents", sa.Column(
        "needs_reingest", sa.Boolean(), server_default=sa.false(), nullable=False,
        comment="Judul/tahun diubah sejak di-embed; ingest ulang memperbarui vektornya",
    ))


def downgrade() -> None:
    op.drop_column("reference_documents", "needs_reingest")
