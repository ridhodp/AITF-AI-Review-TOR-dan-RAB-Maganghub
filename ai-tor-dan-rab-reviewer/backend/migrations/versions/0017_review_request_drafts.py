"""Draf pengajuan Satker (pengajuan baru dan revisi) di tabel terpisah.

Semua isian boleh kosong. ``parent_request_id`` terisi untuk draf revisi, paling banyak satu per versi.

Revision ID: 0017_review_request_drafts
Revises: 0016_category_screening2_fields
Create Date: 2026-11-27
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision: str = "0017_review_request_drafts"
down_revision: Union[str, Sequence[str], None] = "0016_category_screening2_fields"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "review_request_drafts",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("satker_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("parent_request_id", UUID(as_uuid=True), sa.ForeignKey("review_requests.id", ondelete="CASCADE"), nullable=True),
        sa.Column("master_ro_row_id", UUID(as_uuid=True), sa.ForeignKey("master_ro_rows.id", ondelete="SET NULL"), nullable=True),
        sa.Column("fiscal_year", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(500), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("proposal_category", sa.String(10),
                  sa.ForeignKey("categories.code", name="fk_review_request_drafts_proposal_category"), nullable=True),
        sa.Column("tor_storage_key", sa.String(1000), nullable=True),
        sa.Column("tor_sha256", sa.String(64), nullable=True),
        sa.Column("tor_filename", sa.String(500), nullable=True),
        sa.Column("tor_size_bytes", sa.Integer(), nullable=True),
        sa.Column("rab_storage_key", sa.String(1000), nullable=True),
        sa.Column("rab_sha256", sa.String(64), nullable=True),
        sa.Column("rab_filename", sa.String(500), nullable=True),
        sa.Column("rab_size_bytes", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("parent_request_id"),
    )
    op.create_index("ix_review_request_drafts_satker_id", "review_request_drafts", ["satker_id"])


def downgrade() -> None:
    op.drop_index("ix_review_request_drafts_satker_id", table_name="review_request_drafts")
    op.drop_table("review_request_drafts")
