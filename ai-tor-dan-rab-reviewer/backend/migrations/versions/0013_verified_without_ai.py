"""Penanda pengajuan yang diverifikasi ROCAN tanpa AI karena review AI gagal.

Revision ID: 0013_verified_without_ai
Revises: 0012_builtin_llm_method
Create Date: 2026-11-24
"""
import sqlalchemy as sa
from alembic import op

revision = "0013_verified_without_ai"
down_revision = "0012_builtin_llm_method"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "review_requests",
        sa.Column("verified_without_ai", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    # Pengajuan yang sudah diverifikasi tanpa AI sebelum kolom ini ada: riwayatnya punya baris "without_ai".
    op.execute(
        "UPDATE review_requests SET verified_without_ai = true WHERE id IN ("
        "SELECT h.review_request_id FROM hasil_reviews h "
        "JOIN hasil_final_edits e ON e.hasil_review_id = h.id WHERE e.field = 'without_ai')"
    )


def downgrade() -> None:
    op.drop_column("review_requests", "verified_without_ai")
